"""Key moments as image strips: video frames with every player boxed in his team's colour and
the ball ringed, and under each frame the same instant on a pitch map.

    python3 club/render.py --run out/m1 --video m1.mp4 --ours-team 0 --out out/m1/moments \
        (--times 1234.5,2345 | --moments report/m1/moments.json) [--offsets -6,-4,-2,0,2]

One JPG per moment, named by its video time.
"""

from __future__ import annotations

import argparse
import json
import os

import cv2
import numpy as np
import pandas as pd
import supervision as sv
from sports.annotators.soccer import draw_pitch, draw_points_on_pitch
from sports.configs.soccer import SoccerPitchConfiguration

GOALKEEPER, REFEREE = 1, 3
OURS, OPP, OTHER, BALL = (61, 38, 215), (224, 152, 27), (0, 215, 255), (255, 255, 255)  # BGR
CONFIG = SoccerPitchConfiguration()
FRAME_W = 480


def colour(row, ours: int):
    if row.track_cls == REFEREE or row.team < 0:
        return OTHER
    return OURS if row.team == ours else OPP


def video_panel(cap, frame_no: int, dets: pd.DataFrame, ball: pd.Series, ours: int, label: str) -> np.ndarray:
    cap.set(cv2.CAP_PROP_POS_FRAMES, frame_no)
    ok, img = cap.read()
    if not ok:
        raise RuntimeError(f"cannot read frame {frame_no}")
    for r in dets.itertuples():
        cv2.rectangle(img, (int(r.x1), int(r.y1)), (int(r.x2), int(r.y2)), colour(r, ours), 3)
    if not np.isnan(ball.ball_x):
        cv2.circle(img, (int(ball.ball_x), int(ball.ball_y)), 22, BALL, 3)
    img = cv2.resize(img, (FRAME_W, int(img.shape[0] * FRAME_W / img.shape[1])))
    cv2.rectangle(img, (0, 0), (10 + 10 * len(label), 24), (0, 0, 0), -1)
    cv2.putText(img, label, (5, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)
    return img


def pitch_panel(dets: pd.DataFrame, ball: pd.Series, ours: int) -> np.ndarray:
    pitch = draw_pitch(CONFIG, scale=0.1, padding=40, line_thickness=2)
    on = dets.dropna(subset=["px", "py"])
    for team_colour, rows in ((OURS, on[(on.team == ours) & (on.track_cls != REFEREE)]),
                              (OPP, on[(on.team == 1 - ours) & (on.track_cls != REFEREE)]),
                              (OTHER, on[(on.team < 0) | (on.track_cls == REFEREE)])):
        if len(rows):
            pitch = draw_points_on_pitch(CONFIG, rows[["px", "py"]].to_numpy() * 100, face_color=sv.Color(*team_colour[::-1]),
                                         edge_color=sv.Color.BLACK, radius=10, scale=0.1, padding=40, pitch=pitch)
    if not np.isnan(ball.ball_px):
        pitch = draw_points_on_pitch(CONFIG, np.array([[ball.ball_px, ball.ball_py]]) * 100, face_color=sv.Color.WHITE,
                                     edge_color=sv.Color.BLACK, radius=7, scale=0.1, padding=40, pitch=pitch)
    return cv2.resize(pitch, (FRAME_W, int(pitch.shape[0] * FRAME_W / pitch.shape[1])))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--video", required=True)
    p.add_argument("--ours-team", type=int, required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--times", default="")
    p.add_argument("--moments", default="")
    p.add_argument("--offsets", default="-6,-4,-2,0,2")
    a = p.parse_args()
    if bool(a.times) == bool(a.moments):
        raise SystemExit("give exactly one of --times / --moments")
    times = [float(t) for t in a.times.split(",")] if a.times else [m["t"] for m in json.load(open(a.moments))]
    offsets = [float(o) for o in a.offsets.split(",")]
    os.makedirs(a.out, exist_ok=True)
    det = pd.read_parquet(os.path.join(a.run, "detections.parquet"))
    frames = pd.read_parquet(os.path.join(a.run, "frames.parquet")).sort_values("t").reset_index(drop=True)
    by_frame = dict(tuple(det.groupby("frame")))
    cap = cv2.VideoCapture(a.video)
    for t0 in times:
        cols = []
        for o in offsets:
            i = int(np.abs(frames.t.values - (t0 + o)).argmin())
            f = frames.iloc[i]
            d = by_frame.get(int(f.frame), det.iloc[:0])
            label = f"{int(f.t // 60)}:{f.t % 60:04.1f} ({o:+g}s)"
            cols.append(np.vstack([video_panel(cap, int(f.frame), d, f, a.ours_team, label), pitch_panel(d, f, a.ours_team)]))
        path = os.path.join(a.out, f"{int(t0 // 60):03d}m{int(t0 % 60):02d}s.jpg")
        cv2.imwrite(path, np.hstack(cols), [cv2.IMWRITE_JPEG_QUALITY, 85])
        print(path)


if __name__ == "__main__":
    main()
