"""T-DEED ball-action events over a whole match.

    python3 club/tdeed_events.py --video m1.mp4 --tdeed /kaggle/working/T-DEED --out m1_events.json [--model SoccerNetBall_challenge1]

The video is first resampled to exactly 25 fps at 796x448 (what T-DEED reads), so frame k
of the result is at k / 25 s of the source video.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import TDEED_FPS, TDEED_FRAME_WH, TDEED_MODEL  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--video", required=True)
    p.add_argument("--tdeed", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--model", default=TDEED_MODEL)
    p.add_argument("--threshold", type=float, default=0.2)
    a = p.parse_args()
    small = os.path.splitext(a.video)[0] + "_25.mp4"
    if not os.path.exists(small):
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", a.video, "-an",
                        "-vf", f"fps={TDEED_FPS},scale={TDEED_FRAME_WH[0]}:{TDEED_FRAME_WH[1]}",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", small], check=True)
    out = os.path.join(a.tdeed, "inference_output", "results_inference.json")
    if os.path.exists(out):
        os.remove(out)
    subprocess.run([sys.executable, "inference.py", "--model", a.model, "--video_path", os.path.abspath(small),
                    "--frame_width", str(TDEED_FRAME_WH[0]), "--frame_height", str(TDEED_FRAME_WH[1]),
                    "--inference_threshold", str(a.threshold)], cwd=a.tdeed, check=True)
    shutil.copy(out, a.out)
    with open(a.out) as f:
        n = len(json.load(f)["predictions"])
    print(f"{n} events -> {a.out}")


if __name__ == "__main__":
    main()
