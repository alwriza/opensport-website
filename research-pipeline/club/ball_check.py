"""Ball on 640 px tiles (Roboflow demo) vs the whole frame at 1280 (how the model was trained):
how often each finds the ball, whether they agree, and what each costs on the GPU.

    python3 club/ball_check.py --video m001.mp4 --weights weights --start 600 --frames 160 --device cuda:1
"""

from __future__ import annotations

import argparse
import os
import time

import cv2
import numpy as np
import torch
from ultralytics import YOLO

from track import BALL_CONF, TILE, tile_origins


def best(boxes, conf, dx=0, dy=0):
    if len(conf) == 0:
        return None
    i = int(np.argmax(conf))
    x1, y1, x2, y2 = boxes[i]
    return ((x1 + x2) / 2 + dx, (y1 + y2) / 2 + dy, float(conf[i]))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--video", required=True)
    p.add_argument("--weights", required=True)
    p.add_argument("--start", type=float, default=600)
    p.add_argument("--frames", type=int, default=160)
    p.add_argument("--stride", type=int, default=6)
    p.add_argument("--device", default="cuda:0")
    a = p.parse_args()
    model = YOLO(os.path.join(a.weights, "football-ball-detection.pt"))
    cap = cv2.VideoCapture(a.video)
    cap.set(cv2.CAP_PROP_POS_MSEC, a.start * 1000)
    frames = []
    while len(frames) < a.frames:
        for _ in range(a.stride - 1):
            cap.grab()
        ok, f = cap.read()
        if not ok:
            break
        frames.append(f)
    h, w = frames[0].shape[:2]
    origins = tile_origins(w, h)
    model(frames[:8], imgsz=1280, half=True, verbose=False, device=a.device)  # warm-up

    spent = {"tiles": 0.0, "full1280": 0.0}
    found = {"tiles": [], "full1280": []}
    for i in range(0, len(frames), 8):
        chunk = frames[i:i + 8]
        torch.cuda.synchronize(a.device)
        s0 = time.time()
        tiles = [f[y:y + TILE, x:x + TILE] for f in chunk for x, y in origins]
        res = model(tiles, imgsz=TILE, conf=BALL_CONF, half=True, verbose=False, device=a.device)
        torch.cuda.synchronize(a.device)
        spent["tiles"] += time.time() - s0
        for j in range(len(chunk)):
            cands = []
            for k, (x, y) in enumerate(origins):
                r = res[j * len(origins) + k]
                b = best(r.boxes.xyxy.cpu().numpy(), r.boxes.conf.cpu().numpy(), x, y)
                if b:
                    cands.append(b)
            found["tiles"].append(max(cands, key=lambda c: c[2]) if cands else None)
        s0 = time.time()
        res = model(chunk, imgsz=1280, conf=BALL_CONF, half=True, verbose=False, device=a.device)
        torch.cuda.synchronize(a.device)
        spent["full1280"] += time.time() - s0
        for r in res:
            found["full1280"].append(best(r.boxes.xyxy.cpu().numpy(), r.boxes.conf.cpu().numpy()))

    n = len(frames)
    for k in found:
        hits = sum(b is not None for b in found[k])
        print(f"{k:9s}: ball on {hits}/{n} frames, {1000 * spent[k] / n:.0f} ms per frame")
    both = [(t, f) for t, f in zip(found["tiles"], found["full1280"]) if t and f]
    d = np.array([np.hypot(t[0] - f[0], t[1] - f[1]) for t, f in both])
    only_t = sum(1 for t, f in zip(found["tiles"], found["full1280"]) if t and not f)
    only_f = sum(1 for t, f in zip(found["tiles"], found["full1280"]) if f and not t)
    print(f"both {len(both)} (same spot within 15 px: {(d <= 15).sum()}), only tiles {only_t}, only full {only_f}")
    print("conf only-tiles:", sorted(round(t[2], 2) for t, f in zip(found["tiles"], found["full1280"]) if t and not f)[:20])
    print("conf only-full :", sorted(round(f[2], 2) for t, f in zip(found["tiles"], found["full1280"]) if f and not t)[:20])


if __name__ == "__main__":
    main()
