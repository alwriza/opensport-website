"""Random detections of each team, of players left without a team, goalkeepers and referees in one
image: to name the teams (which one is our club) and to see how clean the split is.

    python3 club/team_gallery.py --run out/m1 --video m1.mp4 --out out/m1/teams.jpg [--per-group 40]
"""

from __future__ import annotations

import argparse
import os

import cv2
import numpy as np
import pandas as pd

CELL_W, CELL_H = 64, 128
PER_ROW = 20
LABEL_H = 28


def cell(crop: np.ndarray) -> np.ndarray:
    h, w = crop.shape[:2]
    s = min(CELL_W / w, CELL_H / h)
    small = cv2.resize(crop, (max(1, int(w * s)), max(1, int(h * s))))
    out = np.full((CELL_H, CELL_W, 3), 40, np.uint8)
    y, x = (CELL_H - small.shape[0]) // 2, (CELL_W - small.shape[1]) // 2
    out[y:y + small.shape[0], x:x + small.shape[1]] = small
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--video", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--per-group", type=int, default=40)
    a = p.parse_args()
    det = pd.read_parquet(os.path.join(a.run, "detections.parquet"))
    det = det[(det.y2 - det.y1) >= 60]
    groups = [
        (f"team 0 ({(det.team == 0).sum()} detections)", det[det.team == 0]),
        (f"team 1 ({(det.team == 1).sum()} detections)", det[det.team == 1]),
        (f"players without a team ({((det.cls == 2) & (det.team < 0)).sum()})", det[(det.cls == 2) & (det.team < 0)]),
        ("goalkeepers", det[det.track_cls == 1]),
        ("referees", det[det.track_cls == 3]),
    ]
    cap = cv2.VideoCapture(a.video)
    bands = []
    for name, g in groups:
        pick = g.sample(min(a.per_group, len(g)), random_state=0).sort_values("frame")
        cells = []
        for _, r in pick.iterrows():
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(r.frame))
            ok, frame = cap.read()
            if not ok:
                raise RuntimeError(f"cannot read frame {r.frame}")
            cells.append(cell(frame[int(r.y1):int(r.y2), int(r.x1):int(r.x2)]))
        while len(cells) % PER_ROW or not cells:
            cells.append(np.full((CELL_H, CELL_W, 3), 40, np.uint8))
        rows = [np.hstack(cells[i:i + PER_ROW]) for i in range(0, len(cells), PER_ROW)]
        label = np.full((LABEL_H, CELL_W * PER_ROW, 3), 255, np.uint8)
        cv2.putText(label, name, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
        bands.append(np.vstack([label] + rows))
    cv2.imwrite(a.out, np.vstack(bands), [cv2.IMWRITE_JPEG_QUALITY, 88])
    print("wrote", a.out)


if __name__ == "__main__":
    main()
