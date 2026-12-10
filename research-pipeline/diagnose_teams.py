"""Why team accuracy is low: which player is picked at each gold event, and what the clusters hold.

    python3 diagnose_teams.py

Per done gold segment, the same clip and TeamAssigner as process.py, then for every gold
label: the crop of the player nearest the ball and its cluster. Writes contact sheets to
gs://<bucket>/diagnostics/teams/ and prints counts:
  <match>_gold-A_c0.jpg ... _gold-B_c1.jpg  label team x cluster of the picked player
  <match>_cluster0.jpg, _cluster1.jpg       every player in 12 frames across the clip
If one gold team's sheets mix both jerseys, the wrong player is picked; if each holds one
jersey but splits over both clusters, the clustering is wrong.
Also prints team accuracy on the picked players for the model's clusters and for a plain
2-means on shirt colour (median Lab of the torso without grass), fitted on the sample players.
"""

from __future__ import annotations

import glob
import os
import subprocess
import tempfile
from collections import Counter

import cv2
import numpy as np
from sklearn.cluster import KMeans

import db
from config import CLIP_PAD_S, TDEED_FPS, env
from download import raw_uri
from process import cut_clip
from teams import TeamAssigner

TILE_WH = (64, 128)
TILES_PER_ROW = 12
MAX_TILES = 48
SAMPLE_FRAMES = 30


def torso_color(crop: np.ndarray) -> np.ndarray:
    """Median Lab colour of the shirt area (rows 15-50 %, columns 25-75 %), grass pixels left out."""
    h, w = crop.shape[:2]
    torso = crop[int(h * 0.15) : int(h * 0.5), int(w * 0.25) : int(w * 0.75)]
    hsv = cv2.cvtColor(torso, cv2.COLOR_BGR2HSV).reshape(-1, 3)
    lab = cv2.cvtColor(torso, cv2.COLOR_BGR2LAB).reshape(-1, 3)
    grass = (hsv[:, 0] >= 35) & (hsv[:, 0] <= 85) & (hsv[:, 1] >= 60)
    keep = lab[~grass] if (~grass).sum() >= 10 else lab
    return np.median(keep, axis=0)


def team_accuracy(clusters: list[int], teams: list[str]) -> float:
    """Share right under the better of the two cluster->team mappings."""
    agree = sum((c == 0) == (t == "A") for c, t in zip(clusters, teams))
    return max(agree, len(teams) - agree) / len(teams)


def sheet(crops: list[np.ndarray], title: str) -> np.ndarray:
    tiles = [cv2.resize(c, TILE_WH) for c in crops[:MAX_TILES]] or [np.zeros((TILE_WH[1], TILE_WH[0], 3), np.uint8)]
    rows = [tiles[i : i + TILES_PER_ROW] for i in range(0, len(tiles), TILES_PER_ROW)]
    rows[-1] += [np.zeros_like(tiles[0])] * (TILES_PER_ROW - len(rows[-1]))
    grid = np.vstack([np.hstack(r) for r in rows])
    head = np.full((28, grid.shape[1], 3), 255, np.uint8)
    cv2.putText(head, f"{title}  (n={len(crops)})", (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 1)
    return np.vstack([head, grid])


def diagnose(client, assigner: TeamAssigner, seg: dict, match: dict, workdir: str, out_dir: str) -> None:
    raw = os.path.join(workdir, "raw.mp4")
    clip = os.path.join(workdir, "clip.mp4")
    subprocess.run(["gcloud", "storage", "cp", raw_uri(seg["match_id"]), raw], check=True)
    start_s, end_s = float(seg["start_s"]), float(seg["end_s"])
    clip_start = max(0.0, start_s - CLIP_PAD_S)
    cut_clip(raw, clip, clip_start, end_s + CLIP_PAD_S)
    os.remove(raw)
    assigner.fit(clip)

    labels = client.table("research_labels").select("t, class, team").eq("segment_id", seg["id"]).execute().data
    groups: dict[str, list[np.ndarray]] = {f"gold-{t}_c{c}": [] for t in "AB" for c in (0, 1)}
    no_ball = Counter()
    picked: list[tuple[np.ndarray, int, str]] = []
    for label in labels:
        found = assigner.player_at(round((float(label["t"]) - clip_start) * TDEED_FPS))
        if found is None:
            no_ball[label["team"]] += 1
            continue
        crop, cluster = found
        groups[f"gold-{label['team']}_c{cluster}"].append(crop)
        picked.append((crop, cluster, label["team"]))

    frames = np.linspace(0, (end_s - start_s) * TDEED_FPS, SAMPLE_FRAMES).astype(int)
    by_cluster: dict[int, list[np.ndarray]] = {0: [], 1: []}
    for f in frames:
        for crop, cluster in assigner.players_at(int(f + (start_s - clip_start) * TDEED_FPS)):
            by_cluster[cluster].append(crop)

    colors = KMeans(2, n_init=10, random_state=0).fit(
        np.array([torso_color(c) for c in by_cluster[0] + by_cluster[1]])
    )
    teams = [t for _, _, t in picked]
    acc_model = team_accuracy([c for _, c, _ in picked], teams)
    acc_color = team_accuracy([int(k) for k in colors.predict(np.array([torso_color(c) for c, _, _ in picked]))], teams)

    m = seg["match_id"]
    for name, crops in groups.items():
        cv2.imwrite(os.path.join(out_dir, f"{m}_{name}.jpg"), sheet(crops, f"{m} {name}"))
    for c, crops in by_cluster.items():
        cv2.imwrite(os.path.join(out_dir, f"{m}_cluster{c}.jpg"), sheet(crops, f"{m} cluster {c}"))
    print(
        f"{m} ({match['camera_type']}; A={match['team_a_color']}, B={match['team_b_color']}): "
        f"{len(labels)} labels, no ball A={no_ball['A']} B={no_ball['B']}; "
        + ", ".join(f"{k}={len(v)}" for k, v in groups.items())
        + f"; sample players c0={len(by_cluster[0])} c1={len(by_cluster[1])}"
        + f"; team accuracy on {len(picked)} picked: model clusters {acc_model:.3f}, shirt colour {acc_color:.3f}",
        flush=True,
    )


def main() -> None:
    client = db.client()
    segments = (
        client.table("research_segments")
        .select("id, match_id, start_s, end_s")
        .eq("mode", "gold")
        .eq("status", "done")
        .order("match_id")
        .execute()
        .data
    )
    assigner = TeamAssigner(env("WEIGHTS_DIR"), env("DEVICE"))
    out_dir = tempfile.mkdtemp()
    for seg in segments:
        match = (
            client.table("research_matches")
            .select("camera_type, team_a_color, team_b_color")
            .eq("id", seg["match_id"])
            .single()
            .execute()
            .data
        )
        with tempfile.TemporaryDirectory() as workdir:
            diagnose(client, assigner, seg, match, workdir, out_dir)
        dest = f"{env('RESEARCH_BUCKET').rstrip('/')}/diagnostics/teams/"
        subprocess.run(["gcloud", "storage", "cp", *glob.glob(f"{out_dir}/*.jpg"), dest], check=True)


if __name__ == "__main__":
    main()
