"""Contact sheet: a frame (or a crop of it, e.g. the scoreboard) every N seconds in one image,
each labelled with its video time, to read a whole match at a glance.

    python3 club/sheet.py --video m2.mp4 --out sheet.jpg --every 60 [--start 0 --end 0]
        [--crop 0,0,0.35,0.12] [--width 320] [--cols 6]

--crop is x0,y0,x1,y1 as fractions of the frame.
"""

from __future__ import annotations

import argparse

import cv2
import numpy as np


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--video", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--every", type=float, default=60.0)
    p.add_argument("--start", type=float, default=0.0)
    p.add_argument("--end", type=float, default=0.0)
    p.add_argument("--crop", default="0,0,1,1")
    p.add_argument("--width", type=int, default=320)
    p.add_argument("--cols", type=int, default=6)
    a = p.parse_args()
    x0, y0, x1, y1 = (float(v) for v in a.crop.split(","))
    cap = cv2.VideoCapture(a.video)
    duration = cap.get(cv2.CAP_PROP_FRAME_COUNT) / cap.get(cv2.CAP_PROP_FPS)
    end = a.end or duration
    tiles = []
    t = a.start
    while t < end:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        if not ok:
            break
        h, w = frame.shape[:2]
        crop = frame[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
        small = cv2.resize(crop, (a.width, max(1, int(crop.shape[0] * a.width / crop.shape[1]))))
        label = f"{int(t // 60)}:{int(t % 60):02d}"
        cv2.rectangle(small, (0, 0), (8 + 11 * len(label), 20), (0, 0, 0), -1)
        cv2.putText(small, label, (4, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        tiles.append(small)
        t += a.every
    if not tiles:
        raise RuntimeError("no frames read")
    blank = np.zeros_like(tiles[0])
    while len(tiles) % a.cols:
        tiles.append(blank)
    grid = np.vstack([np.hstack(tiles[i:i + a.cols]) for i in range(0, len(tiles), a.cols)])
    cv2.imwrite(a.out, grid, [cv2.IMWRITE_JPEG_QUALITY, 88])
    print(f"{len(tiles)} tiles -> {a.out} ({grid.shape[1]}x{grid.shape[0]})")


if __name__ == "__main__":
    main()
