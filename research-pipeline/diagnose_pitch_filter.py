"""Person detectors + "standing on the playing surface" filter: does it leave just the players?

    python3 diagnose_pitch_filter.py match017 match020 match022 match001

Same frames as diagnose_detector.py. Detectors, class person:
  yolo11   ultralytics yolo11l.pt (COCO, AGPL), conf >= 0.30
  rtdetr   PekingU/rtdetr_r50vd via transformers (COCO, Apache-2.0), score >= 0.50
Playing surface: the colour of the bottom-middle of the frame (HSV median), every pixel near
that colour, closed over lines, the largest connected region, its convex hull (so lines and players inside count).
A person is on the pitch when the middle of the bottom edge of the box is inside the hull.
Prints all/on-pitch counts per frame and writes annotated frames (green = on pitch, red = off,
yellow = surface outline) to gs://<bucket>/diagnostics/pitch/.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

import cv2
import numpy as np
import torch
from transformers import AutoImageProcessor, RTDetrForObjectDetection
from ultralytics import YOLO

import db
from config import CLIP_PAD_S, PLAYER_IMGSZ, env
from download import raw_uri
from process import cut_clip

FRAMES = 15
HUE_TOL = 12
MIN_SAT = 40
MIN_VAL = 40
CLOSE_PX = 31


def surface_hull(frame: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    h, w = hsv.shape[:2]
    sample = hsv[int(h * 0.70):int(h * 0.95), int(w * 0.30):int(w * 0.70)].reshape(-1, 3)
    hue = int(np.median(sample[:, 0]))
    diff = np.abs(hsv[:, :, 0].astype(int) - hue)
    diff = np.minimum(diff, 180 - diff)
    mask = ((diff <= HUE_TOL) & (hsv[:, :, 1] >= MIN_SAT) & (hsv[:, :, 2] >= MIN_VAL)).astype(np.uint8)
    # Pitch lines and players cut the surface into pieces; close the gaps before taking the largest piece.
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (CLOSE_PX, CLOSE_PX)))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    if n < 2:
        raise RuntimeError("no playing surface colour found")
    biggest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    points = np.column_stack(np.nonzero(labels == biggest))[:, ::-1]
    return cv2.convexHull(points.astype(np.int32))


def on_pitch(boxes: np.ndarray, hull: np.ndarray) -> np.ndarray:
    feet = [((x1 + x2) / 2, y2) for x1, _, x2, y2 in boxes]
    return np.array([cv2.pointPolygonTest(hull, (float(x), float(y)), False) >= 0 for x, y in feet], dtype=bool)


def main() -> None:
    match_ids = sys.argv[1:]
    if not match_ids:
        raise SystemExit("usage: diagnose_pitch_filter.py match017 [match020 ...]")
    client = db.client()
    bucket = env("RESEARCH_BUCKET").rstrip("/")
    yolo = YOLO("yolo11l.pt")
    processor = AutoImageProcessor.from_pretrained("PekingU/rtdetr_r50vd")
    rtdetr = RTDetrForObjectDetection.from_pretrained("PekingU/rtdetr_r50vd").eval()
    rtdetr_person = next(i for i, name in rtdetr.config.id2label.items() if name == "person")

    def detect_yolo(frame):
        r = yolo(frame, imgsz=PLAYER_IMGSZ, conf=0.30, classes=[0], verbose=False)[0]
        return r.boxes.xyxy.cpu().numpy()

    def detect_rtdetr(frame):
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        inputs = processor(images=rgb, return_tensors="pt")
        with torch.no_grad():
            out = rtdetr(**inputs)
        res = processor.post_process_object_detection(out, target_sizes=[rgb.shape[:2]], threshold=0.50)[0]
        keep = res["labels"] == rtdetr_person
        return res["boxes"][keep].numpy()

    detectors = {"yolo11": detect_yolo, "rtdetr": detect_rtdetr}
    for match_id in match_ids:
        seg = (
            client.table("research_segments").select("start_s, end_s").eq("match_id", match_id).single().execute().data
        )
        counts = {name: {"all": [], "pitch": []} for name in detectors}
        with tempfile.TemporaryDirectory() as tmp:
            raw = os.path.join(tmp, "raw.mp4")
            clip = os.path.join(tmp, "clip.mp4")
            subprocess.run(["gcloud", "storage", "cp", "-q", raw_uri(match_id), raw], check=True)
            cut_clip(raw, clip, max(0.0, float(seg["start_s"]) - CLIP_PAD_S), float(seg["end_s"]) + CLIP_PAD_S)
            video = cv2.VideoCapture(clip)
            total = int(video.get(cv2.CAP_PROP_FRAME_COUNT))
            for k, index in enumerate(np.linspace(0, total - 1, FRAMES).astype(int)):
                video.set(cv2.CAP_PROP_POS_FRAMES, int(index))
                ok, frame = video.read()
                if not ok:
                    raise RuntimeError(f"{match_id}: cannot read frame {index}")
                hull = surface_hull(frame)
                for name, detect in detectors.items():
                    boxes = detect(frame)
                    inside = on_pitch(boxes, hull) if len(boxes) else np.zeros(0, dtype=bool)
                    counts[name]["all"].append(len(boxes))
                    counts[name]["pitch"].append(int(inside.sum()))
                    if k in (FRAMES // 3, 2 * FRAMES // 3):
                        img = frame.copy()
                        cv2.polylines(img, [hull], True, (0, 255, 255), 3)
                        for (x1, y1, x2, y2), ins in zip(boxes.astype(int), inside):
                            cv2.rectangle(img, (x1, y1), (x2, y2), (0, 200, 0) if ins else (0, 0, 255), 2)
                        local = os.path.join(tmp, f"{match_id}_{name}_{k}.jpg")
                        cv2.imwrite(local, img)
                        subprocess.run(
                            ["gcloud", "storage", "cp", "-q", local, f"{bucket}/diagnostics/pitch/{match_id}_{name}_{k}.jpg"],
                            check=True,
                        )
            video.release()
        summary = " ".join(
            f"{name} all={np.mean(c['all']):.1f} pitch={np.mean(c['pitch']):.1f}" for name, c in counts.items()
        )
        print(f"{match_id} per frame: {summary}", flush=True)
        for name, c in counts.items():
            print(f"  {name} pitch: {c['pitch']}", flush=True)


if __name__ == "__main__":
    main()
