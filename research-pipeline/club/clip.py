"""Short broadcast clip with the tracking drawn on it: every player ringed in his team's colour,
the ball marked, and a pitch map in the corner. For showing what the models see.

    python3 club/clip.py --run out/m2 --video m2.mp4 --ours-team 1 --start 3170 --end 3190 --out goal1.mp4

Positions are sampled 5 times a second; each video frame shows the nearest sample.
Writes H.264 at 1280 px wide, 25 fps.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import tempfile

import cv2
import numpy as np
import pandas as pd

from render import BALL, OPP, OTHER, OURS, REFEREE, pitch_panel

OUT_W, OUT_FPS = 1280, 25
MAP_W = 360


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--video", required=True)
    p.add_argument("--ours-team", type=int, required=True)
    p.add_argument("--start", type=float, required=True)
    p.add_argument("--end", type=float, required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    det = pd.read_parquet(os.path.join(a.run, "detections.parquet"))
    frames = pd.read_parquet(os.path.join(a.run, "frames.parquet")).sort_values("t").reset_index(drop=True)
    frames = frames[(frames.t >= a.start - 1) & (frames.t <= a.end + 1)]
    if frames.empty:
        raise SystemExit("no tracked frames in that time range")
    by_frame = dict(tuple(det[det.frame.isin(frames.frame)].groupby("frame")))

    cap = cv2.VideoCapture(a.video)
    fps = cap.get(cv2.CAP_PROP_FPS)
    cap.set(cv2.CAP_PROP_POS_MSEC, a.start * 1000)
    step = fps / OUT_FPS
    raw = tempfile.NamedTemporaryFile(suffix=".avi", delete=False).name
    writer = None
    k, src = 0, 0.0
    while True:
        t = a.start + k / OUT_FPS
        if t > a.end:
            break
        while src <= k * step:
            ok, img = cap.read()
            if not ok:
                raise RuntimeError(f"video ended at {t:.1f} s")
            src += 1
        f = frames.iloc[int(np.abs(frames.t.values - t).argmin())]
        d = by_frame.get(int(f.frame), det.iloc[:0])
        for r in d.itertuples():
            colour = OTHER if (r.track_cls == REFEREE or r.team < 0) else (OURS if r.team == a.ours_team else OPP)
            cx, w = int((r.x1 + r.x2) / 2), int(r.x2 - r.x1)
            cv2.ellipse(img, (cx, int(r.y2)), (max(w // 2, 8), max(w // 6, 3)), 0, -45, 235, colour, 3)
        if not np.isnan(f.ball_x):
            cv2.circle(img, (int(f.ball_x), int(f.ball_y)), 14, BALL, 2)
        img = cv2.resize(img, (OUT_W, int(img.shape[0] * OUT_W / img.shape[1])))
        mini = pitch_panel(d, f, a.ours_team)
        mini = cv2.resize(mini, (MAP_W, int(mini.shape[0] * MAP_W / mini.shape[1])))
        h = mini.shape[0]
        img[-h - 10:-10, -MAP_W - 10:-10] = cv2.addWeighted(img[-h - 10:-10, -MAP_W - 10:-10], 0.15, mini, 0.85, 0)
        if writer is None:
            writer = cv2.VideoWriter(raw, cv2.VideoWriter_fourcc(*"MJPG"), OUT_FPS, (img.shape[1], img.shape[0]))
        writer.write(img)
        k += 1
    writer.release()
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", raw, "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "26", "-pix_fmt", "yuv420p", "-movflags", "+faststart", a.out], check=True)
    os.remove(raw)
    print(f"{a.out}: {k} frames, {os.path.getsize(a.out) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
