"""Evidence for two suspected artefacts in analyze.py output (no fixes here).

    python3 club/diag.py --run /kaggle/temp/out/m1 --ours-team 0 --halves 0-2130,2915-5130

1. Possession flicker: lengths of possession spells (team_on_ball runs). Many sub-second spells
   mean the nearest-player rule flips between the two sides in duels, inflating turnovers.
2. Camera-side bias: where (raw pitch x, before orientation) the frames with a homography are,
   per half. If one side dominates in both halves, positional metrics describe that side only.
"""

from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

from analyze import PLAYER, orient, periods, possession, play_mask, L, W  # noqa: F401


def spells(poss: pd.DataFrame) -> pd.DataFrame:
    s = poss.dropna(subset=["team_on_ball"])
    run = (s.team_on_ball != s.team_on_ball.shift()).cumsum()
    g = s.groupby(run)
    return pd.DataFrame({"team": g.team_on_ball.first(), "dur": g.t.max() - g.t.min() + 0.2})


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--run", required=True)
    a.add_argument("--ours-team", type=int, required=True)
    a.add_argument("--halves", required=True)
    args = a.parse_args()
    halves = [tuple(float(x) for x in h.split("-")) for h in args.halves.split(",")]
    det = pd.read_parquet(os.path.join(args.run, "detections.parquet"))
    fr = pd.read_parquet(os.path.join(args.run, "frames.parquet"))
    players = det[(det.cls == PLAYER) & (det.team >= 0)].dropna(subset=["px"])
    spans = periods(players, args.ours_team, halves)
    fr = fr[play_mask(fr)]
    raw = fr.copy()
    fr = orient(fr, "ball_px", "ball_py", spans)
    pl = orient(players, "px", "py", spans)
    poss = possession(fr, pl, args.ours_team)
    sp = spells(poss)
    d = sp.dur
    print("spells", len(sp), "median_s", round(d.median(), 2),
          "share<1s", round((d < 1).mean(), 3), "share<2s", round((d < 2).mean(), 3))
    for k in (0, 1, 2, 3):
        kept = sp[sp.dur >= k].team
        changes = int((kept != kept.shift()).sum() - 1)
        print(f"  ignoring spells shorter than {k} s: {changes} changes of possession (both teams)")
    for i, (t0, t1) in enumerate(halves, 1):
        h = raw[(raw.t >= t0) & (raw.t <= t1)]
        cx = h.ball_px.dropna()
        print(f"half {i}: frames with homography {h.h00.notna().sum()}, ball raw x thirds (left/mid/right) %:",
              [round(100 * v, 1) for v in np.histogram(cx.clip(0, L), bins=[0, 40, 80, 120])[0] / max(len(cx), 1)])


if __name__ == "__main__":
    main()
