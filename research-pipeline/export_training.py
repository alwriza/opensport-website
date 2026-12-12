"""Gold segments -> a T-DEED training set (SoccerNet Ball layout), uploaded to the bucket.

    python3 export_training.py

Per done gold segment: the segment at 25 fps and 796x448 as frames/<match>/frame0.jpg ...,
and labels/<match>/Labels-ball.json with every gold label as a T-DEED class at its time
from the segment start. Plus train.json / val.json / class.txt (the last gold match by id
is validation). Written to gs://<bucket>/training/soccernetball.tar.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile

import db
from config import TDEED_FPS, TDEED_FRAME_WH, env
from download import raw_uri

# Our classes -> the T-DEED class each one is trained as. The other four T-DEED classes
# (HIGH PASS, FREE KICK, OUT, GOAL) get no positives.
TDEED_CLASS = {
    "pass": "PASS",
    "drive": "DRIVE",
    "cross": "CROSS",
    "shot": "SHOT",
    "header": "HEADER",
    "tackle": "PLAYER SUCCESSFUL TACKLE",
    "block": "BALL PLAYER BLOCK",
    "throw_in": "THROW IN",
}
TDEED_CLASSES = [
    "PASS", "DRIVE", "HEADER", "HIGH PASS", "OUT", "CROSS",
    "THROW IN", "SHOT", "BALL PLAYER BLOCK", "PLAYER SUCCESSFUL TACKLE", "FREE KICK", "GOAL",
]


def extract_frames(raw: str, start_s: float, end_s: float, out_dir: str) -> int:
    os.makedirs(out_dir)
    w, h = TDEED_FRAME_WH
    subprocess.run(
        [
            "ffmpeg", "-loglevel", "error", "-ss", f"{start_s:.3f}", "-i", raw, "-t", f"{end_s - start_s:.3f}",
            "-an", "-vf", f"fps={TDEED_FPS},scale={w}:{h}", "-q:v", "2", "-start_number", "0",
            os.path.join(out_dir, "frame%d.jpg"),
        ],
        check=True,
    )
    return len(os.listdir(out_dir))


def annotation(t_from_start: float, cls: str) -> dict:
    ms = round(t_from_start * 1000)
    return {"gameTime": f"1 - {ms // 60000}:{(ms % 60000) // 1000:02d}", "label": TDEED_CLASS[cls], "position": str(ms)}


def main() -> None:
    client = db.client()
    segments = (
        client.table("research_segments").select("id, match_id, start_s, end_s")
        .eq("mode", "gold").eq("status", "done").order("match_id").execute().data
    )
    if len(segments) < 2:
        raise RuntimeError(f"{len(segments)} done gold segment(s); need at least 2 (train + val)")

    root = tempfile.mkdtemp()
    data = os.path.join(root, "soccernetball")
    videos = []
    for seg in segments:
        m, start_s, end_s = seg["match_id"], float(seg["start_s"]), float(seg["end_s"])
        with tempfile.TemporaryDirectory() as workdir:
            raw = os.path.join(workdir, "raw.mp4")
            subprocess.run(["gcloud", "storage", "cp", raw_uri(m), raw], check=True)
            n = extract_frames(raw, start_s, end_s, os.path.join(data, "frames", m))
        labels = client.table("research_labels").select("t, class").eq("segment_id", seg["id"]).order("t").execute().data
        anns = [annotation(float(l["t"]) - start_s, l["class"]) for l in labels if start_s <= float(l["t"]) <= end_s]
        os.makedirs(os.path.join(data, "labels", m))
        with open(os.path.join(data, "labels", m, "Labels-ball.json"), "w") as f:
            json.dump({"annotations": anns}, f)
        videos.append({"video": m, "num_frames": n})
        print(f"{m}: {n} frames, {len(anns)} events", flush=True)

    for name, part in (("train.json", videos[:-1]), ("val.json", videos[-1:])):
        with open(os.path.join(data, name), "w") as f:
            json.dump(part, f)
    with open(os.path.join(data, "class.txt"), "w") as f:
        f.write("\n".join(TDEED_CLASSES))

    tar = os.path.join(root, "soccernetball.tar")
    subprocess.run(["tar", "-cf", tar, "-C", root, "soccernetball"], check=True)
    subprocess.run(["gcloud", "storage", "cp", tar, f"{env('RESEARCH_BUCKET').rstrip('/')}/training/"], check=True)
    print(f"train {[v['video'] for v in videos[:-1]]}, val {videos[-1]['video']}")


if __name__ == "__main__":
    main()
