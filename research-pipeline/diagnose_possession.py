"""Test: team from who was nearest the ball over the frames before the event, vs one frame.

    python3 diagnose_possession.py match001

Same clip, TeamAssigner and ball detection as process.py. Per gold label:
  one frame - the pipeline's rule (teams.py cluster_at)
  window    - majority cluster of the nearest-to-ball player on WINDOW_FRAMES frames from
              WINDOW_S before the event up to the event (frames without a ball are skipped)
Clusters map to teams by the better of the two mappings, per rule. Prints the accuracy of
both rules on the labels each one decides, and on the labels both decide.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from collections import Counter

import numpy as np
import supervision as sv

import db
from config import BALL_NMS_THRESHOLD, CLIP_PAD_S, TDEED_FPS, env
from download import raw_uri
from process import cut_clip
from teams import TeamAssigner

WINDOW_S = 0.5
WINDOW_FRAMES = 6


def nearest_cluster(assigner: TeamAssigner, index: int) -> int | None:
    """Cluster of the player nearest the ball on this one frame, None without a ball or players."""
    frame = assigner._read(index)  # diagnostic: reads the assigner's internals
    balls = assigner._slicer(frame).with_nms(threshold=BALL_NMS_THRESHOLD)
    if len(balls) == 0:
        return None
    players = assigner._detect_players(frame)
    if len(players) == 0:
        return None
    ball_xy = balls.get_anchors_coordinates(sv.Position.CENTER)[int(np.argmax(balls.confidence))]
    feet = players.get_anchors_coordinates(sv.Position.BOTTOM_CENTER)
    nearest = int(np.argmin(np.linalg.norm(feet - ball_xy, axis=1)))
    return int(assigner._classifier.predict([sv.crop_image(frame, players.xyxy[nearest])])[0])


def accuracy(pairs: list[tuple[int, str]]) -> tuple[float, int]:
    agree = sum((c == 0) == (t == "A") for c, t in pairs)
    return (max(agree, len(pairs) - agree) / len(pairs), len(pairs)) if pairs else (0.0, 0)


def main(match_id: str) -> None:
    client = db.client()
    seg = (
        client.table("research_segments").select("id, start_s, end_s")
        .eq("match_id", match_id).eq("mode", "gold").single().execute().data
    )
    labels = client.table("research_labels").select("t, team").eq("segment_id", seg["id"]).order("t").execute().data
    start_s, end_s = float(seg["start_s"]), float(seg["end_s"])
    clip_start = max(0.0, start_s - CLIP_PAD_S)

    assigner = TeamAssigner(env("WEIGHTS_DIR"), env("DEVICE"))
    with tempfile.TemporaryDirectory() as workdir:
        raw, clip = os.path.join(workdir, "raw.mp4"), os.path.join(workdir, "clip.mp4")
        subprocess.run(["gcloud", "storage", "cp", raw_uri(match_id), raw], check=True)
        cut_clip(raw, clip, clip_start, end_s + CLIP_PAD_S)
        os.remove(raw)
        assigner.fit(clip)

        one, window, both = [], [], []
        for label in labels:
            event = round((float(label["t"]) - clip_start) * TDEED_FPS)
            single = assigner.cluster_at(event)
            frames = np.linspace(event - WINDOW_S * TDEED_FPS, event, WINDOW_FRAMES).round().astype(int)
            votes = [c for c in (nearest_cluster(assigner, int(f)) for f in frames) if c is not None]
            voted = Counter(votes).most_common(1)[0][0] if votes else None
            if single is not None:
                one.append((single, label["team"]))
            if voted is not None:
                window.append((voted, label["team"]))
            if single is not None and voted is not None:
                both.append((single, voted, label["team"]))

    a1, n1 = accuracy(one)
    a2, n2 = accuracy(window)
    b1, _ = accuracy([(s, t) for s, _, t in both])
    b2, nb = accuracy([(v, t) for _, v, t in both])
    print(f"{match_id}: {len(labels)} labels")
    print(f"  one frame: accuracy {a1:.3f} on {n1} labels")
    print(f"  window {WINDOW_S}s/{WINDOW_FRAMES} frames: accuracy {a2:.3f} on {n2} labels")
    print(f"  on the {nb} labels both decide: one frame {b1:.3f}, window {b2:.3f}")


if __name__ == "__main__":
    main(sys.argv[1])
