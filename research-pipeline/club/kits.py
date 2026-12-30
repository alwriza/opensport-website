"""Teams from kit colour.

Each player detection gets a colour histogram of its shirt (torso of the box, grass left out):
12 hue bins for coloured pixels plus 2 bins for pixels with little colour: dark (black kits,
shadow) and light (white or grey; one bin, so that a white shirt in shade stays a white shirt). KMeans(2) on the square roots of those histograms (Hellinger distance) over all
outfield-player detections gives the two kits; a detection far from both (goalkeepers, referees,
subs in bibs) or about as close to one kit as to the other (two players overlapping) gets team -1.
Per detection, not per track: ByteTrack ids switch when players cross, and a switched track
would drag the wrong kit into a whole track.

Why a histogram and not one colour: on Okzhetpes - Kyzylzhar the sky-blue-and-white shirts
average out to a colour close to a white shirt in shade, and a split on the median colour put
about a quarter of the white players into the sky-blue team. Before that, SigLIP + UMAP +
KMeans per track put 8 of 40 sampled tracks of red players into the teal team (Kyzylzhar -
Zhaiyk).

    python3 club/kits.py --run out/m1 [--kits red,teal]   # (re)assign teams in detections.parquet

--kits names the two outfield kits (team 0 first) from KIT_SEEDS. Then the two centres start from
those colours and are refined on the detections near them, so goalkeepers, referees and subs in bibs
cannot pull a centre away: unseeded KMeans(2) on 40 s of Okzhetpes - Kyzylzhar split "goalkeeper in
red + subs in yellow bibs" from "everyone else".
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
COLOURED_S = 70                       # saturation from which a pixel counts as coloured
HUE_BINS = 12
DARK_V = 80                           # brightness below which an uncoloured pixel is dark
N_BINS = HUE_BINS + 2
KIT_COLS = [f"kit{i}" for i in range(N_BINS)]
MIN_PIXELS = 15
FAR = 0.6                             # Hellinger distance to the nearer kit beyond which: no team
AMBIGUOUS = 0.8                       # nearer / farther distance above which: no team (between kits)
FIT_SAMPLE = 30000
SEED_ROUNDS = 5


def _hist(**bins: float) -> np.ndarray:
    h = np.zeros(HUE_BINS + 2, np.float32)
    for name, v in bins.items():
        h[bin_names().index(name.replace("_", "-"))] = v
    return h / h.sum()


def kit_histogram(frame: np.ndarray, x1: float, y1: float, x2: float, y2: float) -> np.ndarray:
    """Share of shirt pixels per colour bin (sums to 1); NaNs if too little shirt shows."""
    h, w = y2 - y1, x2 - x1
    ya, yb = int(y1 + SHIRT_Y[0] * h), int(y1 + SHIRT_Y[1] * h)
    xa, xb = int(x1 + SHIRT_X[0] * w), int(x1 + SHIRT_X[1] * w)
    shirt = frame[max(ya, 0):max(yb, 0), max(xa, 0):max(xb, 0)]
    if shirt.size == 0:
        return np.full(N_BINS, np.nan, np.float32)
    hsv = cv2.cvtColor(shirt, cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(np.int32)
    hue, sat, val = hsv[:, 0], hsv[:, 1], hsv[:, 2]
    keep = ~((hue >= GRASS_H[0]) & (hue <= GRASS_H[1]) & (sat > GRASS_S))
    if keep.sum() < MIN_PIXELS:
        return np.full(N_BINS, np.nan, np.float32)
    hue, sat, val = hue[keep], sat[keep], val[keep]
    coloured = sat >= COLOURED_S
    out = np.zeros(N_BINS, np.float32)
    np.add.at(out, np.minimum(hue[coloured] * HUE_BINS // 180, HUE_BINS - 1), 1)
    np.add.at(out, HUE_BINS + (val[~coloured] >= DARK_V), 1)
    return out / len(hue)


def bin_names() -> list[str]:
    step = 360 // HUE_BINS
    return [f"hue{i * step}-{(i + 1) * step}" for i in range(HUE_BINS)] + ["dark", "light"]


def nearest(x: np.ndarray, centres: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Nearer kit of each row and whether the row clearly belongs to it."""
    d = np.linalg.norm(x[:, None, :] - centres[None], axis=2)
    lab = d.argmin(axis=1)
    near, far = d.min(axis=1), d.max(axis=1)
    return lab, (near <= FAR) & (near <= AMBIGUOUS * far)


def kit_seeds() -> dict[str, np.ndarray]:
    return {
        "white": _hist(light=1.0),
        "sky": _hist(hue180_210=0.25, hue210_240=0.25, light=0.5),
        "red": _hist(hue330_360=0.5, hue0_30=0.3, dark=0.2),
        "teal": _hist(hue150_180=0.4, hue180_210=0.4, dark=0.2),
        # Not yet checked on a match (the four above were): starting points only, KMeans refines them.
        # No green: grass-coloured pixels are dropped before the histogram.
        "yellow": _hist(hue30_60=0.4, hue60_90=0.4, dark=0.2),
        "orange": _hist(hue0_30=0.4, hue30_60=0.4, dark=0.2),
        "blue": _hist(hue210_240=0.5, hue240_270=0.3, dark=0.2),
        "purple": _hist(hue270_300=0.5, hue300_330=0.3, dark=0.2),
        "black": _hist(dark=1.0),
    }


def assign_teams(det: pd.DataFrame, kits: list[str] | None = None) -> tuple[pd.DataFrame, dict]:
    """Adds 'team' (0/1, -1 = none) per detection; returns the kit centres for the record."""
    det = det.copy()
    det["team"] = -1
    ok = (det.cls == PLAYER) & det[KIT_COLS[0]].notna()
    fit = det[ok & det.px.between(-3, 123) & det.py.between(-3, 73)]  # on the pitch: no spectators in the fit
    if len(fit) > FIT_SAMPLE:
        fit = fit.sample(FIT_SAMPLE, random_state=0)
    fx = np.sqrt(fit[KIT_COLS].values)
    if kits:
        centres_ = np.sqrt(np.stack([kit_seeds()[k] for k in kits]))
        for _ in range(SEED_ROUNDS):
            lab, keep = nearest(fx, centres_)
            centres_ = np.stack([fx[keep & (lab == k)].mean(axis=0) for k in (0, 1)])
    else:
        centres_ = KMeans(n_clusters=2, n_init=10, random_state=0).fit(fx).cluster_centers_
    lab, keep = nearest(np.sqrt(det.loc[ok, KIT_COLS].values), centres_)
    det.loc[ok, "team"] = np.where(keep, lab, -1)
    centres = {int(k): {b: round(float(v) ** 2, 2) for b, v in zip(bin_names(), c) if v ** 2 >= 0.05}
               for k, c in enumerate(centres_)}
    return det, {"kits": centres, "kit_gap": round(float(np.linalg.norm(centres_[0] - centres_[1])), 3),
                 "player_detections_without_team_pct": round(float(100 * (det.loc[ok, "team"] < 0).mean()), 1)}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--kits", default="", help="two of: " + ", ".join(kit_seeds()) + " (team 0 first)")
    a = p.parse_args()
    path = os.path.join(a.run, "detections.parquet")
    det, info = assign_teams(pd.read_parquet(path), a.kits.split(",") if a.kits else None)
    det.to_parquet(path, index=False)
    print(info, det[det.cls == PLAYER].team.value_counts().to_dict())


if __name__ == "__main__":
    main()
