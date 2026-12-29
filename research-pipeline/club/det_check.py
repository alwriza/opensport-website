"""Raw player-detector output vs what track.py kept, on a few frames of a match.

    python3 club/det_check.py --video m2.mp4 --run out/p2 --times 1654,1700,2000,2500,3000
"""
import argparse
import os

import cv2
import numpy as np
import pandas as pd
from ultralytics import YOLO

p = argparse.ArgumentParser()
p.add_argument("--video", required=True)
p.add_argument("--run", default="")
p.add_argument("--times", required=True)
p.add_argument("--weights", default="/kaggle/working/weights")
p.add_argument("--device", default="cuda:0")
a = p.parse_args()
m = YOLO(os.path.join(a.weights, "football-player-detection.pt"))
cap = cv2.VideoCapture(a.video)
for t in (float(x) for x in a.times.split(",")):
    cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
    ok, f = cap.read()
    r = m(f, imgsz=1280, conf=0.1, verbose=False, device=a.device)[0]
    c = r.boxes.conf.cpu().numpy()
    k = r.boxes.cls.cpu().numpy().astype(int)
    print(t, f.shape, "boxes", len(c), ">0.3:", int((c > 0.3).sum()), "per class", np.bincount(k, minlength=4).tolist(),
          "top conf", np.round(np.sort(c)[-6:], 2).tolist())
if a.run:
    d = pd.read_parquet(os.path.join(a.run, "detections.parquet"))
    fr = pd.read_parquet(os.path.join(a.run, "frames.parquet"))
    print("kept per frame", d.groupby("frame").size().describe().round(1).to_dict())
    print("frames", len(fr), "n_people", fr.n_people.describe().round(1).to_dict())
    print("conf", d.conf.describe().round(2).to_dict())
