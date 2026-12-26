"""Why process.py finds almost no players on some matches: what the player detector sees.

    python3 diagnose_detector.py match016 match017 ... match023 match001

Per match: codec, size and fps of the raw video; then FRAMES frames spread over the segment
(cut exactly as process.py cuts it). On each frame: mean brightness, and every detection of
football-player-detection.pt at conf >= 0.05, counted per class at conf >= 0.25 (YOLO's
default, the one the pipeline uses) and >= 0.10. Prints one summary line per match and writes
two annotated frames per match to gs://<bucket>/diagnostics/detector/.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from collections import Counter

import cv2
import numpy as np
import supervision as sv
from ultralytics import YOLO

import db
from config import CLIP_PAD_S, PLAYER_IMGSZ, env
from download import raw_uri
from process import cut_clip

FRAMES = 30
SAVED_FRAMES = 2


def probe(path: str) -> str:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=codec_name,width,height,avg_frame_rate", "-of", "json", path],
        check=True, capture_output=True, text=True,
    ).stdout
    s = json.loads(out)["streams"][0]
    return f"{s['codec_name']} {s['width']}x{s['height']} {s['avg_frame_rate']}fps"


def main() -> None:
    match_ids = sys.argv[1:]
    if not match_ids:
        raise SystemExit("usage: diagnose_detector.py match016 [match017 ...]")
    client = db.client()
    model = YOLO(os.path.join(env("WEIGHTS_DIR"), "football-player-detection.pt"))
    names = model.names
    bucket = env("RESEARCH_BUCKET").rstrip("/")

    for match_id in match_ids:
        seg = (
            client.table("research_segments").select("start_s, end_s").eq("match_id", match_id).single().execute().data
        )
        with tempfile.TemporaryDirectory() as tmp:
            raw = os.path.join(tmp, "raw.mp4")
            clip = os.path.join(tmp, "clip.mp4")
            subprocess.run(["gcloud", "storage", "cp", "-q", raw_uri(match_id), raw], check=True)
            raw_info = probe(raw)
            cut_clip(raw, clip, max(0.0, float(seg["start_s"]) - CLIP_PAD_S), float(seg["end_s"]) + CLIP_PAD_S)
            clip_info = probe(clip)

            video = cv2.VideoCapture(clip)
            total = int(video.get(cv2.CAP_PROP_FRAME_COUNT))
            at25, at10 = Counter(), Counter()
            brightness, players25, unread = [], [], 0
            for k, index in enumerate(np.linspace(0, total - 1, FRAMES).astype(int)):
                video.set(cv2.CAP_PROP_POS_FRAMES, int(index))
                ok, frame = video.read()
                if not ok:
                    unread += 1
                    continue
                brightness.append(float(frame.mean()))
                det = sv.Detections.from_ultralytics(model(frame, imgsz=PLAYER_IMGSZ, conf=0.05, verbose=False)[0])
                for cid, conf in zip(det.class_id, det.confidence):
                    if conf >= 0.10:
                        at10[names[int(cid)]] += 1
                    if conf >= 0.25:
                        at25[names[int(cid)]] += 1
                players25.append(int(((det.class_id == 2) & (det.confidence >= 0.25)).sum()))
                if k in (FRAMES // 3, 2 * FRAMES // 3):
                    shown = det[det.confidence >= 0.10]
                    labels = [f"{names[int(c)]} {p:.2f}" for c, p in zip(shown.class_id, shown.confidence)]
                    img = sv.BoxAnnotator().annotate(frame.copy(), shown)
                    img = sv.LabelAnnotator(text_scale=0.5).annotate(img, shown, labels=labels)
                    local = os.path.join(tmp, f"{match_id}_{index}.jpg")
                    cv2.imwrite(local, img)
                    subprocess.run(
                        ["gcloud", "storage", "cp", "-q", local, f"{bucket}/diagnostics/detector/{match_id}_{index}.jpg"],
                        check=True,
                    )
            video.release()

        print(
            f"{match_id} raw={raw_info} clip={clip_info} frames={len(brightness)}/{FRAMES} unread={unread} "
            f"brightness={np.mean(brightness):.0f} players/frame(conf>=.25)={np.mean(players25):.1f}",
            flush=True,
        )
        print(f"  conf>=.25 {dict(at25)}", flush=True)
        print(f"  conf>=.10 {dict(at10)}", flush=True)


if __name__ == "__main__":
    main()
