"""GPU pass over a whole match: players, goalkeepers, referees, ball, pitch keypoints, teams.

    python3 club/track.py --video m1.mp4 --out out/m1 --weights weights [--fps 5] [--start S --end S] [--device cuda:0]

Writes into --out:
  detections.parquet  one row per person on a sampled frame: tracker id, class, box,
                      position on the pitch in metres (120 x 70 frame), shirt colour histogram, team
  frames.parquet      one row per sampled frame: homography (pixels -> metres) and its
                      support, the ball in pixels and metres
  qa/<frame>.jpg      a raw frame every 2 minutes, to check the models by eye
  meta.json           fps, stride, timings

Models: Roboflow sports YOLOv8 player/goalkeeper/referee/ball detector, ball detector on
640 px tiles (6 per 1080p frame; on the whole frame at 1280 px it found the ball on 20 of 160
match frames against 129 on tiles, see ball_check.py), pitch keypoint detector (32 points) ->
homography, ByteTrack, teams from shirt colour histograms per detection (kits.py).

--detector coco (for zoomed TV broadcasts): the Roboflow player model, trained on wide tactical
shots, found 0 of ~10 clearly visible players on Okzhetpes - Kyzylzhar frames; a COCO YOLO11x person
detector is used there instead (person -> player, sports ball -> ball candidate; referees and
goalkeepers end up without a team by kit colour; people off the pitch are dropped by position).

Every detection is kept, with its tracker id when ByteTrack confirmed it (-1 otherwise): at 5 samples
a second with camera pans ByteTrack confirms new tracks late, and dropping unconfirmed boxes threw
away about half the players.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import threading
import time
from collections import defaultdict

import cv2
import numpy as np
import pandas as pd
import supervision as sv
import torch
from sports.configs.soccer import SoccerPitchConfiguration
from ultralytics import YOLO

from kits import KIT_COLS, N_BINS, assign_teams, kit_histogram

BALL, GOALKEEPER, PLAYER, REFEREE = 0, 1, 2, 3
COCO_PERSON, COCO_BALL = 0, 32
PITCH_VERTICES_M = np.array(SoccerPitchConfiguration().vertices, dtype=np.float32) / 100.0  # 120 x 70 m
KEYPOINT_CONF = 0.5
MIN_KEYPOINTS = 4
MIN_KEYPOINT_AREA_M2 = 150.0  # keypoints on one line or in one corner give a wild homography
PERSON_CONF = 0.3
BALL_CONF = 0.15
TILE = 640
BATCH = 8
MIN_CROP_H = 20
QA_EVERY_S = 120


def tile_origins(w: int, h: int) -> list[tuple[int, int]]:
    step = TILE  # side by side across (3 x 640 = 1920), overlapping only down (0 and 440)

    def axis(n: int) -> list[int]:
        starts = list(range(0, max(n - TILE, 0) + 1, step))
        if starts[-1] + TILE < n:
            starts.append(n - TILE)
        return starts

    return [(x, y) for y in axis(h) for x in axis(w)]


def homography(result) -> tuple[np.ndarray | None, int, float]:
    if result.keypoints is None or result.keypoints.conf is None or len(result.keypoints.conf) == 0:
        return None, 0, 0.0
    xy = result.keypoints.xy[0].cpu().numpy()
    conf = result.keypoints.conf[0].cpu().numpy()
    ok = conf > KEYPOINT_CONF
    n = int(ok.sum())
    if n < MIN_KEYPOINTS:
        return None, n, 0.0
    dst = PITCH_VERTICES_M[ok]
    area = float(cv2.contourArea(cv2.convexHull(dst.reshape(-1, 1, 2))))
    if area < MIN_KEYPOINT_AREA_M2:
        return None, n, area
    h, _ = cv2.findHomography(xy[ok].astype(np.float32), dst, cv2.RANSAC, 1.0)
    return h, n, area


def to_pitch(h: np.ndarray | None, points: np.ndarray) -> np.ndarray:
    if h is None or len(points) == 0:
        return np.full((len(points), 2), np.nan, np.float32)
    return cv2.perspectiveTransform(points.reshape(-1, 1, 2).astype(np.float32), h).reshape(-1, 2)


def tracker_ids(dets: sv.Detections, tracked: sv.Detections) -> np.ndarray:
    """Tracker id of each detection (-1 where ByteTrack did not confirm it), matched by box."""
    ids = np.full(len(dets), -1, int)
    if len(tracked) and len(dets):
        iou = sv.box_iou_batch(dets.xyxy, tracked.xyxy)
        best = iou.argmax(axis=1)
        ok = iou[np.arange(len(dets)), best] > 0.9
        ids[ok] = tracked.tracker_id[best[ok]]
    return ids


def read_frames(cap, first: int, last: int, stride: int, out: queue.Queue) -> None:
    """Decode in a thread (OpenCV releases the GIL) so the GPU never waits for the decoder."""
    idx = first
    while idx < last:
        if (idx - first) % stride:
            if not cap.grab():
                break
            idx += 1
            continue
        ok, frame = cap.read()
        if not ok:
            break
        out.put((idx, frame))
        idx += 1
    out.put(None)


def run(args: argparse.Namespace) -> None:
    os.makedirs(os.path.join(args.out, "qa"), exist_ok=True)
    players = YOLO("yolo11x.pt" if args.detector == "coco" else os.path.join(args.weights, "football-player-detection.pt"))
    ball_model = YOLO(os.path.join(args.weights, "football-ball-detection.pt"))
    pitch_model = YOLO(os.path.join(args.weights, "football-pitch-detection.pt"))
    tracker = sv.ByteTrack(frame_rate=args.fps, minimum_consecutive_frames=1)

    cap = cv2.VideoCapture(args.video)
    fps = cap.get(cv2.CAP_PROP_FPS)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    stride = max(1, round(fps / args.fps))
    first = int(args.start * fps)
    last = int(args.end * fps) if args.end else total
    if first:
        cap.set(cv2.CAP_PROP_POS_FRAMES, first)
    print(f"{args.video}: {fps:.2f} fps, {total} frames, stride {stride}, frames {first}..{last}", flush=True)

    det_rows: list[dict] = []
    frame_rows: list[dict] = []
    qa_every = max(1, int(QA_EVERY_S * fps))
    t0 = time.time()
    batch: list[tuple[int, np.ndarray]] = []
    spent: dict[str, float] = defaultdict(float)

    def timed(name: str, fn, *a, **k):
        s0 = time.time()
        r = fn(*a, **k)
        spent[name] += time.time() - s0
        return r

    def flush() -> None:
        frames = [f for _, f in batch]
        h_img, w_img = frames[0].shape[:2]
        origins = tile_origins(w_img, h_img)
        p_res = timed("players", players, frames, imgsz=1280, conf=PERSON_CONF, half=True, verbose=False, device=args.device,
                      **({"classes": [COCO_PERSON, COCO_BALL]} if args.detector == "coco" else {}))
        k_res = timed("pitch", pitch_model, frames, half=True, verbose=False, device=args.device)
        tiles = [f[y:y + TILE, x:x + TILE] for f in frames for x, y in origins]
        b_res = timed("ball", ball_model, tiles, imgsz=TILE, conf=BALL_CONF, half=True, verbose=False, device=args.device)
        s0 = time.time()
        for i, (idx, frame) in enumerate(batch):
            t = idx / fps
            dets = sv.Detections.from_ultralytics(p_res[i])
            if args.detector == "coco":
                dets.class_id = np.where(dets.class_id == COCO_BALL, BALL, PLAYER)
            people = dets[dets.class_id != BALL]
            people.tracker_id = tracker_ids(people, tracker.update_with_detections(people))
            h, n_kp, kp_area = homography(k_res[i])
            feet = people.get_anchors_coordinates(sv.Position.BOTTOM_CENTER)
            on_pitch = to_pitch(h, feet)
            inside = np.isfinite(on_pitch[:, 0]) & (on_pitch[:, 0] > -3) & (on_pitch[:, 0] < 123) & \
                (on_pitch[:, 1] > -3) & (on_pitch[:, 1] < 73)
            if h is not None:  # spectators, staff and ball boys off the pitch
                people, on_pitch = people[inside], on_pitch[inside]
            for j in range(len(people)):
                x1, y1, x2, y2 = people.xyxy[j]
                tid = int(people.tracker_id[j])
                cls = int(people.class_id[j])
                kit = kit_histogram(frame, x1, y1, x2, y2) if cls in (PLAYER, GOALKEEPER) and y2 - y1 >= MIN_CROP_H else np.full(N_BINS, np.nan)
                det_rows.append({
                    "frame": idx, "t": round(t, 3), "track": tid, "cls": cls,
                    "conf": round(float(people.confidence[j]), 3),
                    "x1": float(x1), "y1": float(y1), "x2": float(x2), "y2": float(y2),
                    "px": float(on_pitch[j, 0]), "py": float(on_pitch[j, 1]),
                    **dict(zip(KIT_COLS, kit.tolist())),
                })
            # Ball: best of the tile detector and the player model's ball class.
            cand_xy, cand_conf = [], []
            for k, (x, y) in enumerate(origins):
                r = b_res[i * len(origins) + k]
                for (bx1, by1, bx2, by2), c in zip(r.boxes.xyxy.cpu().numpy(), r.boxes.conf.cpu().numpy()):
                    cand_xy.append(((bx1 + bx2) / 2 + x, (by1 + by2) / 2 + y))
                    cand_conf.append(float(c))
            balls = dets[dets.class_id == BALL]
            for (bx1, by1, bx2, by2), c in zip(balls.xyxy, balls.confidence):
                cand_xy.append(((bx1 + bx2) / 2, (by1 + by2) / 2))
                cand_conf.append(float(c))
            row = {"frame": idx, "t": round(t, 3), "n_kp": n_kp, "kp_area": round(kp_area, 1),
                   "n_people": len(people), "ball_x": np.nan, "ball_y": np.nan, "ball_conf": np.nan,
                   "ball_px": np.nan, "ball_py": np.nan}
            if h is not None:
                row.update({f"h{a}{b}": float(h[a, b]) for a in range(3) for b in range(3)})
            if cand_conf:
                best = int(np.argmax(cand_conf))
                bx, by = cand_xy[best]
                bp = to_pitch(h, np.array([[bx, by]], np.float32))[0]
                row.update({"ball_x": float(bx), "ball_y": float(by), "ball_conf": round(cand_conf[best], 3),
                            "ball_px": float(bp[0]), "ball_py": float(bp[1])})
            frame_rows.append(row)
            if (idx - first) % qa_every < stride:
                cv2.imwrite(os.path.join(args.out, "qa", f"{idx:07d}.jpg"), frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        spent["per-frame python"] += time.time() - s0
        batch.clear()

    frames_q: queue.Queue = queue.Queue(maxsize=64)
    threading.Thread(target=read_frames, args=(cap, first, last, stride, frames_q), daemon=True).start()
    idx = first
    done = 0
    while True:
        s0 = time.time()
        item = frames_q.get()
        spent["waiting for decoder"] += time.time() - s0
        if item is None:
            break
        idx = item[0]
        batch.append(item)
        if len(batch) == BATCH:
            flush()
            done += BATCH
            if done % (BATCH * 25) == 0:
                rate = done / (time.time() - t0)
                left = (last - idx) / stride / rate / 60
                busy = ", ".join(f"{k} {v:.0f}s" for k, v in sorted(spent.items(), key=lambda kv: -kv[1]))
                print(f"  t={idx / fps / 60:.1f} min, {rate:.1f} sampled frames/s, ~{left:.0f} min left | {busy}", flush=True)
    if batch:
        flush()
    cap.release()
    idx += 1

    det = pd.DataFrame(det_rows)
    frames_df = pd.DataFrame(frame_rows)
    if det.empty:
        raise RuntimeError("no detections at all")

    # One class per track (the detector flickers between player and goalkeeper), teams per detection.
    det["track_cls"] = det.groupby("track")["cls"].transform(lambda s: s.mode().iat[0]).where(det.track >= 0, det.cls)
    det, kits = assign_teams(det, args.kits.split(",") if args.kits else None)

    det.to_parquet(os.path.join(args.out, "detections.parquet"), index=False)
    frames_df.to_parquet(os.path.join(args.out, "frames.parquet"), index=False)
    meta = {"video": os.path.basename(args.video), "fps": fps, "stride": stride, "sample_fps": fps / stride,
            "first": first, "last": idx, "seconds": round(time.time() - t0, 1),
            "tracks": int(det.track.nunique()), **kits,
            "frames_with_homography": int(frames_df.get("h00", pd.Series(dtype=float)).notna().sum()),
            "frames": len(frames_df), "frames_with_ball": int(frames_df.ball_conf.notna().sum())}
    with open(os.path.join(args.out, "meta.json"), "w") as f:
        json.dump(meta, f, indent=1)
    print(json.dumps(meta), flush=True)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--video", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--weights", required=True)
    p.add_argument("--fps", type=float, default=5.0)
    p.add_argument("--start", type=float, default=0.0)
    p.add_argument("--end", type=float, default=0.0)
    p.add_argument("--device", default="cuda:0")
    p.add_argument("--detector", choices=["roboflow", "coco"], default="roboflow")
    p.add_argument("--kits", default="", help="the two outfield kits, ours first, e.g. red,teal (see kits.py)")
    run(p.parse_args())


if __name__ == "__main__":
    main()
