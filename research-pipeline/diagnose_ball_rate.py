"""Which ball detector finds the ball on these matches at all?

    python3 diagnose_ball_rate.py match017 match020 match001

FRAMES frames spread over the segment (cut as process.py cuts it), two detectors, both run on
BALL_SLICE_WH tiles (InferenceSlicer + NMS) as TeamAssigner does:
  football  football-ball-detection.pt, the pipeline's ball model
  rtdetr    PLAYER_DETR_MODEL (COCO, Apache-2.0), class "sports ball", score >= RTDETR_BALL_SCORE
Prints per detector the share of frames with a ball and the confidences, and writes two annotated
frames per match and detector to gs://<bucket>/diagnostics/ballrate/.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

import cv2
import numpy as np
import supervision as sv
import torch
from transformers import AutoImageProcessor, RTDetrForObjectDetection
from ultralytics import YOLO

import db
from config import BALL_IMGSZ, BALL_NMS_THRESHOLD, BALL_SLICE_WH, CLIP_PAD_S, PLAYER_DETR_MODEL, env
from download import raw_uri
from process import cut_clip

FRAMES = 30
RTDETR_BALL_SCORE = 0.3


def main() -> None:
    match_ids = sys.argv[1:]
    if not match_ids:
        raise SystemExit("usage: diagnose_ball_rate.py match017 [match020 ...]")
    client = db.client()
    bucket = env("RESEARCH_BUCKET").rstrip("/")
    ball_model = YOLO(os.path.join(env("WEIGHTS_DIR"), "football-ball-detection.pt"))

    def ball_slice(image_slice: np.ndarray) -> sv.Detections:
        return sv.Detections.from_ultralytics(ball_model(image_slice, imgsz=BALL_IMGSZ, verbose=False)[0])

    processor = AutoImageProcessor.from_pretrained(PLAYER_DETR_MODEL)
    rtdetr = RTDetrForObjectDetection.from_pretrained(PLAYER_DETR_MODEL).eval()
    sports_ball = next(i for i, name in rtdetr.config.id2label.items() if name == "sports ball")

    def rtdetr_slice(image_slice: np.ndarray) -> sv.Detections:
        rgb = cv2.cvtColor(image_slice, cv2.COLOR_BGR2RGB)
        with torch.no_grad():
            out = rtdetr(**processor(images=rgb, return_tensors="pt"))
        res = processor.post_process_object_detection(out, target_sizes=[rgb.shape[:2]], threshold=RTDETR_BALL_SCORE)[0]
        keep = res["labels"] == sports_ball
        return sv.Detections(xyxy=res["boxes"][keep].numpy().reshape(-1, 4), confidence=res["scores"][keep].numpy(),
                             class_id=np.zeros(int(keep.sum()), dtype=int))

    slicers = {
        name: sv.InferenceSlicer(callback=cb, overlap_filter=sv.OverlapFilter.NONE, slice_wh=BALL_SLICE_WH)
        for name, cb in (("football", ball_slice), ("rtdetr", rtdetr_slice))
    }

    for match_id in match_ids:
        seg = (
            client.table("research_segments").select("start_s, end_s").eq("match_id", match_id).single().execute().data
        )
        confs: dict[str, list[float]] = {name: [] for name in slicers}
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
                for name, slicer in slicers.items():
                    ball = slicer(frame).with_nms(threshold=BALL_NMS_THRESHOLD)
                    if len(ball):
                        confs[name].append(float(ball.confidence.max()))
                    if k in (FRAMES // 3, 2 * FRAMES // 3):
                        img = sv.BoxAnnotator(thickness=4).annotate(frame.copy(), ball)
                        local = os.path.join(tmp, f"{match_id}_{name}_{k}.jpg")
                        cv2.imwrite(local, img)
                        subprocess.run(
                            ["gcloud", "storage", "cp", "-q", local,
                             f"{bucket}/diagnostics/ballrate/{match_id}_{name}_{k}.jpg"],
                            check=True,
                        )
            video.release()
        for name, c in confs.items():
            median = f"{np.median(c):.2f}" if c else "-"
            print(f"{match_id} {name}: ball in {len(c)}/{FRAMES} frames, median conf {median}", flush=True)


if __name__ == "__main__":
    main()
