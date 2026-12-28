"""Does football-ball-detection.pt find the ball on these matches at all?

    python3 diagnose_ball_rate.py match017 match020 match022 match001

FRAMES frames spread over the segment (cut as process.py cuts it), ball search exactly as
TeamAssigner does it (InferenceSlicer + NMS). Prints the share of frames with a ball and the
confidences, and writes two annotated frames per match to gs://<bucket>/diagnostics/ballrate/.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

import cv2
import numpy as np
import supervision as sv
from ultralytics import YOLO

import db
from config import BALL_IMGSZ, BALL_NMS_THRESHOLD, BALL_SLICE_WH, CLIP_PAD_S, env
from download import raw_uri
from process import cut_clip

FRAMES = 30


def main() -> None:
    match_ids = sys.argv[1:]
    if not match_ids:
        raise SystemExit("usage: diagnose_ball_rate.py match017 [match020 ...]")
    client = db.client()
    bucket = env("RESEARCH_BUCKET").rstrip("/")
    ball_model = YOLO(os.path.join(env("WEIGHTS_DIR"), "football-ball-detection.pt"))

    def ball_slice(image_slice: np.ndarray) -> sv.Detections:
        return sv.Detections.from_ultralytics(ball_model(image_slice, imgsz=BALL_IMGSZ, verbose=False)[0])

    slicer = sv.InferenceSlicer(callback=ball_slice, overlap_filter=sv.OverlapFilter.NONE, slice_wh=BALL_SLICE_WH)

    for match_id in match_ids:
        seg = (
            client.table("research_segments").select("start_s, end_s").eq("match_id", match_id).single().execute().data
        )
        confs: list[float] = []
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
                ball = slicer(frame).with_nms(threshold=BALL_NMS_THRESHOLD)
                if len(ball):
                    confs.append(float(ball.confidence.max()))
                if k in (FRAMES // 3, 2 * FRAMES // 3):
                    img = sv.BoxAnnotator(thickness=4).annotate(frame.copy(), ball)
                    local = os.path.join(tmp, f"{match_id}_{k}.jpg")
                    cv2.imwrite(local, img)
                    subprocess.run(
                        ["gcloud", "storage", "cp", "-q", local, f"{bucket}/diagnostics/ballrate/{match_id}_{k}.jpg"],
                        check=True,
                    )
            video.release()
        median = f"{np.median(confs):.2f}" if confs else "-"
        print(f"{match_id} ball found in {len(confs)}/{FRAMES} frames, median conf {median}", flush=True)
        print(f"  confs: {[round(c, 2) for c in confs]}", flush=True)


if __name__ == "__main__":
    main()
