"""Teams from kit colour.

Each player detection gets the median Lab colour of its shirt (torso of the box, grass pixels
left out). KMeans(2) over all outfield-player detections gives the two kits; a detection far from
both (subs in bibs, a referee the detector called a player, two players overlapping) gets team -1.
Per detection, not per track: ByteTrack ids switch when players cross, and a switched track would
drag the wrong kit into a whole track.

Replaced SigLIP + UMAP + KMeans per track: on 3 minutes of Kyzylzhar - Zhaiyk (red vs teal), 8 of
40 sampled tracks of its 'teal' team were red players.

    python3 club/kits.py --run out/m1      # (re)assign teams in detections.parquet
"""

from __future__ import annotations

import argparse
import os

import cv2
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans

GOALKEEPER, PLAYER, REFEREE = 1, 2, 3
SHIRT_Y, SHIRT_X = (0.18, 0.48), (0.2, 0.8)
GRASS_H, GRASS_S = (35, 80), 60       # OpenCV hue 0-180; teal shirts sit at ~88, just above
MIN_PIXELS = 15
FAR = 3.0                             # x the median distance to the own kit = not this kit
FIT_SAMPLE = 30000


def kit_colour(frame: np.ndarray, x1: float, y1: float, x2: float, y2: float) -> tuple[float, float, float]:
    """Median (L, a, b) of the shirt, L in 0-100 and a, b around 0; NaNs if too little shirt shows."""
    h, w = y2 - y1, x2 - x1
    ya, yb = int(y1 + SHIRT_Y[0] * h), int(y1 + SHIRT_Y[1] * h)
    xa, xb = int(x1 + SHIRT_X[0] * w), int(x1 + SHIRT_X[1] * w)
    shirt = frame[max(ya, 0):max(yb, 0), max(xa, 0):max(xb, 0)]
    if shirt.size == 0:
        return np.nan, np.nan, np.nan
    hsv = cv2.cvtColor(shirt, cv2.COLOR_BGR2HSV).reshape(-1, 3)
    grass = (hsv[:, 0] >= GRASS_H[0]) & (hsv[:, 0] <= GRASS_H[1]) & (hsv[:, 1] > GRASS_S)
    lab = cv2.cvtColor(shirt, cv2.COLOR_BGR2LAB).reshape(-1, 3)[~grass].astype(np.float32)
    if len(lab) < MIN_PIXELS:
        return np.nan, np.nan, np.nan
    med = np.median(lab, axis=0)
    return float(med[0] * 100 / 255), float(med[1] - 128), float(med[2] - 128)


def features(d: pd.DataFrame) -> np.ndarray:
    return np.stack([d.kit_l.values / 2, d.kit_a.values, d.kit_b.values], axis=1)


def assign_teams(det: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Adds 'team' (0/1, -1 = none) per detection; returns the kit centres for the record."""
    det = det.copy()
    det["team"] = -1
    ok = (det.cls == PLAYER) & det.kit_l.notna()
    fit = det[ok]
    if len(fit) > FIT_SAMPLE:
        fit = fit.sample(FIT_SAMPLE, random_state=0)
    km = KMeans(n_clusters=2, n_init=10, random_state=0).fit(features(fit))
    x = features(det[ok])
    dist = np.linalg.norm(x[:, None, :] - km.cluster_centers_[None], axis=2)
    label = dist.argmin(axis=1)
    own = dist[np.arange(len(x)), label]
    limit = FAR * np.median(own)
    det.loc[ok, "team"] = np.where(own <= limit, label, -1)
    centres = {int(k): [round(float(v), 1) for v in c] for k, c in enumerate(km.cluster_centers_)}
    return det, {"kit_centres_l2_a_b": centres, "far_limit": round(float(limit), 1),
                 "player_detections_without_team_pct": round(float(100 * (det.loc[ok, "team"] < 0).mean()), 1)}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    a = p.parse_args()
    path = os.path.join(a.run, "detections.parquet")
    det, info = assign_teams(pd.read_parquet(path))
    det.to_parquet(path, index=False)
    print(info, det[det.cls == PLAYER].team.value_counts().to_dict())


if __name__ == "__main__":
    main()
