"""Raw player-detector output vs what track.py kept, on the tracked frames nearest to given times
(seeking by frame index, as track.py and render.py do). Saves each frame with the raw boxes (green)
and the kept boxes (red) next to the run.

    python3 club/det_check.py --video m2.mp4 --run out/p2 --times 1654,1700
"""
import argparse
import os

import cv2
import numpy as np
import pandas as pd
from ultralytics import YOLO

p = argparse.ArgumentParser()
p.add_argument("--video", required=True)
p.add_argument("--run", required=True)
p.add_argument("--times", required=True)
p.add_argument("--weights", default="/kaggle/working/weights")
p.add_argument("--device", default="cuda:0")
a = p.parse_args()
m = YOLO(os.path.join(a.weights, "football-player-detection.pt"))
d = pd.read_parquet(os.path.join(a.run, "detections.parquet"))
fr = pd.read_parquet(os.path.join(a.run, "frames.parquet"))
cap = cv2.VideoCapture(a.video)
print("fps", cap.get(cv2.CAP_PROP_FPS), "kept per frame", d.groupby("frame").size().describe().round(1).to_dict())
tiles = []
for t in (float(x) for x in a.times.split(",")):
    row = fr.iloc[int(np.abs(fr.t.values - t).argmin())]
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(row.frame))
    ok, f = cap.read()
    r = m(f, imgsz=1280, conf=0.3, verbose=False, device=a.device)[0]
    raw = r.boxes.xyxy.cpu().numpy()
    kept = d[d.frame == row.frame]
    print(f"t={row.t} frame={int(row.frame)} raw>0.3={len(raw)} kept={len(kept)} n_people={row.n_people} homography={not np.isnan(row.get('h00', np.nan))}")
    for x1, y1, x2, y2 in raw:
        cv2.rectangle(f, (int(x1), int(y1)), (int(x2), int(y2)), (0, 255, 0), 2)
    for k in kept.itertuples():
        cv2.rectangle(f, (int(k.x1) - 3, int(k.y1) - 3), (int(k.x2) + 3, int(k.y2) + 3), (0, 0, 255), 2)
    tiles.append(cv2.resize(f, (640, 360)))
while len(tiles) % 2:
    tiles.append(np.zeros_like(tiles[0]))
grid = np.vstack([np.hstack(tiles[i:i + 2]) for i in range(0, len(tiles), 2)])
out = os.path.join(a.run, "det_check.jpg")
cv2.imwrite(out, grid)
print(out)
