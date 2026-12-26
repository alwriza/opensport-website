"""Done gold segments -> a fine-tuning set for kaggle/finetune.py, uploaded to the bucket.

    python3 export_training.py

Per done gold segment, named by match id:
  clips/<match>.mp4               the segment at 25 fps and 796x448 (frame k is at start_s + k / 25 s)
  labels/<match>/Labels-ball.json every gold label as a T-DEED class, at its time from the segment start
  gold/<match>.json               the same labels in our classes, with team, for evaluation
plus split.json: TEST_MATCHES are held out for the before/after comparison, VAL_MATCH picks the
checkpoint, the rest is training. Written to gs://<bucket>/training/opensport.tar.

Clips, not frames: a 10-minute segment is ~30 MB as a clip and ~1 GB as JPEG frames. Frames are
extracted where the training runs.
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

# Held out: one match per camera type, and one of each Brands League camera. Never trained on.
TEST_MATCHES = ["match005", "match008", "match013", "match018", "match025"]
# Picks the best epoch.
VAL_MATCH = "match007"


def cut_segment(raw: str, start_s: float, end_s: float, out: str) -> None:
    w, h = TDEED_FRAME_WH
    subprocess.run(
        [
            "ffmpeg", "-loglevel", "error", "-y", "-ss", f"{start_s:.3f}", "-i", raw, "-t", f"{end_s - start_s:.3f}",
            "-an", "-vf", f"fps={TDEED_FPS},scale={w}:{h}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
            out,
        ],
        check=True,
    )


def annotation(t_from_start: float, cls: str) -> dict:
    ms = round(t_from_start * 1000)
    return {"gameTime": f"1 - {ms // 60000}:{(ms % 60000) // 1000:02d}", "label": TDEED_CLASS[cls], "position": str(ms)}


def main() -> None:
    client = db.client()
    segments = (
        client.table("research_segments").select("id, match_id, start_s, end_s")
        .eq("mode", "gold").eq("status", "done").order("match_id").execute().data
    )
    done = [s["match_id"] for s in segments]
    if VAL_MATCH not in done:
        raise RuntimeError(f"validation match {VAL_MATCH} is not a done gold segment")
    split = {
        "train": [m for m in done if m not in TEST_MATCHES and m != VAL_MATCH],
        "val": [VAL_MATCH],
        "test": [m for m in done if m in TEST_MATCHES],
    }
    if not split["train"] or not split["test"]:
        raise RuntimeError(f"nothing to train on or to test on: {split}")

    root = os.path.join(tempfile.mkdtemp(), "opensport")
    for sub in ("clips", "labels", "gold"):
        os.makedirs(os.path.join(root, sub))
    for seg in segments:
        m, start_s, end_s = seg["match_id"], float(seg["start_s"]), float(seg["end_s"])
        with tempfile.TemporaryDirectory() as workdir:
            raw = os.path.join(workdir, "raw.mp4")
            subprocess.run(["gcloud", "storage", "cp", raw_uri(m), raw], check=True)
            cut_segment(raw, start_s, end_s, os.path.join(root, "clips", f"{m}.mp4"))
        labels = (
            client.table("research_labels").select("t, class, team").eq("segment_id", seg["id"]).order("t").execute().data
        )
        inside = [l for l in labels if start_s <= float(l["t"]) <= end_s]
        os.makedirs(os.path.join(root, "labels", m))
        with open(os.path.join(root, "labels", m, "Labels-ball.json"), "w") as f:
            json.dump({"annotations": [annotation(float(l["t"]) - start_s, l["class"]) for l in inside]}, f)
        with open(os.path.join(root, "gold", f"{m}.json"), "w") as f:
            json.dump([{"t": float(l["t"]) - start_s, "class": l["class"], "team": l["team"]} for l in inside], f)
        print(f"{m}: {len(inside)} labels", flush=True)

    with open(os.path.join(root, "split.json"), "w") as f:
        json.dump(split, f, indent=1)
    tar = os.path.join(os.path.dirname(root), "opensport.tar")
    subprocess.run(["tar", "-cf", tar, "-C", os.path.dirname(root), "opensport"], check=True)
    subprocess.run(["gcloud", "storage", "cp", tar, f"{env('RESEARCH_BUCKET').rstrip('/')}/training/opensport.tar"], check=True)
    print(f"split {split}")


if __name__ == "__main__":
    main()
