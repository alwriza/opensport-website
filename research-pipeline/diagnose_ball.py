"""Why the picked player is often from the other team: the ball and the players at each gold event.

    python3 diagnose_ball.py match001

Same clip, TeamAssigner and ball search as process.py. At each gold label, on the first frame
with a ball: every player with his cluster and feet-to-ball distance. Clusters are mapped to
teams by majority over the picked players. Prints, for picks of the wrong team, how close the
nearest right-team player was, and ball confidence for right vs wrong picks; writes annotated
frames of wrong picks to gs://<bucket>/diagnostics/ball/.
"""

from __future__ import annotations

import glob
import os
import subprocess
import sys
import tempfile

import cv2
import numpy as np
import supervision as sv

import db
from config import BALL_NMS_THRESHOLD, BALL_SEARCH_FRAMES, CLIP_PAD_S, TDEED_FPS, env
from download import raw_uri
from process import cut_clip
from teams import TeamAssigner, _search_order

MAX_FRAMES_SAVED = 40


def event_view(assigner: TeamAssigner, frame_index: int) -> dict | None:
    """Ball and players on the first frame near the event that has a ball (the pipeline's search)."""
    for offset in _search_order(BALL_SEARCH_FRAMES):
        index = frame_index + offset
        if not 0 <= index < assigner._frame_count:  # diagnostic: reads the assigner's internals
            continue
        frame = assigner._read(index)
        balls = assigner._slicer(frame).with_nms(threshold=BALL_NMS_THRESHOLD)
        if len(balls) == 0:
            continue
        players = assigner._detect_players(frame)
        if len(players) == 0:
            return None
        best = int(np.argmax(balls.confidence))
        ball_xy = balls.get_anchors_coordinates(sv.Position.CENTER)[best]
        feet = players.get_anchors_coordinates(sv.Position.BOTTOM_CENTER)
        crops = [sv.crop_image(frame, xyxy) for xyxy in players.xyxy]
        return {
            "frame": frame,
            "ball_xy": ball_xy,
            "ball_conf": float(balls.confidence[best]),
            "n_balls": len(balls),
            "players": players.xyxy,
            "dist": np.linalg.norm(feet - ball_xy, axis=1),
            "clusters": np.array([int(c) for c in assigner._classifier.predict(crops)]),
        }
    return None


def draw(view: dict, picked: int, title: str) -> np.ndarray:
    img = view["frame"].copy()
    for i, (x0, y0, x1, y1) in enumerate(view["players"].astype(int)):
        color = (0, 0, 255) if view["clusters"][i] == 0 else (255, 0, 0)
        cv2.rectangle(img, (x0, y0), (x1, y1), color, 6 if i == picked else 2)
    bx, by = view["ball_xy"].astype(int)
    cv2.circle(img, (bx, by), 18, (0, 255, 255), 3)
    cv2.putText(img, title, (20, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (255, 255, 255), 3)
    scale = 1280 / img.shape[1]
    return cv2.resize(img, None, fx=scale, fy=scale)


def main(match_id: str) -> None:
    client = db.client()
    seg = (
        client.table("research_segments").select("id, start_s, end_s")
        .eq("match_id", match_id).eq("mode", "gold").single().execute().data
    )
    labels = client.table("research_labels").select("t, class, team").eq("segment_id", seg["id"]).order("t").execute().data
    start_s, end_s = float(seg["start_s"]), float(seg["end_s"])
    clip_start = max(0.0, start_s - CLIP_PAD_S)

    assigner = TeamAssigner(env("WEIGHTS_DIR"), env("DEVICE"))
    out_dir = tempfile.mkdtemp()
    with tempfile.TemporaryDirectory() as workdir:
        raw, clip = os.path.join(workdir, "raw.mp4"), os.path.join(workdir, "clip.mp4")
        subprocess.run(["gcloud", "storage", "cp", raw_uri(match_id), raw], check=True)
        cut_clip(raw, clip, clip_start, end_s + CLIP_PAD_S)
        os.remove(raw)
        assigner.fit(clip)

        events = []
        for label in labels:
            view = event_view(assigner, round((float(label["t"]) - clip_start) * TDEED_FPS))
            if view is not None:
                events.append((label, view))

        picked_cluster = [int(v["clusters"][int(np.argmin(v["dist"]))]) for _, v in events]
        agree = sum((c == 0) == (l["team"] == "A") for c, (l, _) in zip(picked_cluster, events))
        team_of = {0: "A", 1: "B"} if agree >= len(events) - agree else {0: "B", 1: "A"}

        right, wrong, ratios, second = [], [], [], 0
        saved = 0
        for (label, v), c in zip(events, picked_cluster):
            picked = int(np.argmin(v["dist"]))
            if team_of[c] == label["team"]:
                right.append(v["ball_conf"])
                continue
            wrong.append(v["ball_conf"])
            same = [i for i in range(len(v["dist"])) if team_of[int(v["clusters"][i])] == label["team"]]
            if same:
                nearest_same = min(v["dist"][i] for i in same)
                ratios.append(nearest_same / max(v["dist"][picked], 1.0))
                second += sorted(range(len(v["dist"])), key=lambda i: v["dist"][i])[1] in same
            if saved < MAX_FRAMES_SAVED:
                title = (f"{match_id} t={float(label['t']):.1f} {label['class']} gold={label['team']} "
                         f"picked={team_of[c]} ball={v['ball_conf']:.2f} d={v['dist'][picked]:.0f}px")
                cv2.imwrite(os.path.join(out_dir, f"{match_id}_{float(label['t']):07.1f}.jpg"), draw(v, picked, title))
                saved += 1

    r = np.array(ratios)
    print(f"{match_id}: {len(labels)} labels, ball found {len(events)}; picked right team {len(right)}, wrong {len(wrong)}")
    print(f"  ball confidence median: right picks {np.median(right):.2f}, wrong picks {np.median(wrong):.2f}")
    print(f"  wrong picks with a right-team player in the frame: {len(r)}; right-team player was 2nd nearest in {second}")
    if len(r):
        print(f"  right-team distance / picked distance: median {np.median(r):.2f}, <=1.5x in {(r <= 1.5).sum()}, >3x in {(r > 3).sum()}")
    subprocess.run(["gcloud", "storage", "cp", *glob.glob(f"{out_dir}/*.jpg"),
                    f"{env('RESEARCH_BUCKET').rstrip('/')}/diagnostics/ball/"], check=True)


if __name__ == "__main__":
    main(sys.argv[1])
