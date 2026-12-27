"""Does a general person detector (COCO) see the players that football-player-detection.pt misses?

    python3 diagnose_person_detector.py match017 match020 match022 match001

Same frames as diagnose_detector.py (FRAMES spread over the segment, cut as process.py cuts it).
On each frame, three detectors at PLAYER_IMGSZ:
  football   football-player-detection.pt, class "player", conf >= 0.25 (what the pipeline uses)
  yolo11     ultralytics yolo11l.pt (COCO), class "person", conf >= 0.30
  rtdetr     ultralytics rtdetr-l.pt (COCO), class "person", conf >= 0.50
Prints mean detections per frame for each, and writes one annotated frame per match and
detector to gs://<bucket>/diagnostics/person/.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

import cv2
import numpy as np
import supervision as sv
from ultralytics import RTDETR, YOLO

import db
from config import CLIP_PAD_S, PLAYER_IMGSZ, env
from download import raw_uri
from process import cut_clip

FRAMES = 15
FOOTBALL_PLAYER = 2
COCO_PERSON = 0


def main() -> None:
    match_ids = sys.argv[1:]
    if not match_ids:
        raise SystemExit("usage: diagnose_person_detector.py match017 [match020 ...]")
    client = db.client()
    bucket = env("RESEARCH_BUCKET").rstrip("/")
    detectors = {
        "football": (YOLO(os.path.join(env("WEIGHTS_DIR"), "football-player-detection.pt")), FOOTBALL_PLAYER, 0.25),
        "yolo11": (YOLO("yolo11l.pt"), COCO_PERSON, 0.30),
        "rtdetr": (RTDETR("rtdetr-l.pt"), COCO_PERSON, 0.50),
    }

    for match_id in match_ids:
        seg = (
            client.table("research_segments").select("start_s, end_s").eq("match_id", match_id).single().execute().data
        )
        counts = {name: [] for name in detectors}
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
                for name, (model, class_id, conf) in detectors.items():
                    det = sv.Detections.from_ultralytics(model(frame, imgsz=PLAYER_IMGSZ, conf=conf, verbose=False)[0])
                    det = det[det.class_id == class_id]
                    counts[name].append(len(det))
                    if k == FRAMES // 2:
                        img = sv.BoxAnnotator().annotate(frame.copy(), det)
                        local = os.path.join(tmp, f"{match_id}_{name}.jpg")
                        cv2.imwrite(local, img)
                        subprocess.run(
                            ["gcloud", "storage", "cp", "-q", local, f"{bucket}/diagnostics/person/{match_id}_{name}.jpg"],
                            check=True,
                        )
            video.release()
        summary = " ".join(f"{name}={np.mean(c):.1f}" for name, c in counts.items())
        print(f"{match_id} detections/frame: {summary}", flush=True)
        for name, c in counts.items():
            print(f"  {name}: {c}", flush=True)


if __name__ == "__main__":
    main()
