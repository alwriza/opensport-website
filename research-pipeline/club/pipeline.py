"""One match: video + the club's short form -> report.html, with no hand-made step in between.

    python3 club/pipeline.py --video match.mp4 --job job.json --work /workspace/job1 \
        --weights /workspace/weights --tdeed /workspace/T-DEED --out report.html

job.json is what the club fills in (it knows all of it; for the models these are the hardest calls):
    {"ours": "Кызылжар", "opp": "Жайык", "kits": ["red", "teal"],      # ours first; names from kits.py
     "halves": [["0:00", "35:30"], ["48:35", "85:30"]],                 # video time of each kick-off and final whistle
     "score": "1:1", "date": "30 декабря 2026"}                         # optional

Steps (the same ones the Kyzylzhar pilot ran by hand): players, ball and pitch lines -> teams by kit
(ours = team 0, because our kit is listed first) -> ball events with the fine-tuned T-DEED ->
team metrics -> transitions -> key moments picked from the data -> fixed-template text -> one HTML file.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

CLUB = os.path.dirname(os.path.abspath(__file__))
TDEED_MODEL = "SoccerNetBall_opensport"
MAX_DANGER_MOMENTS = 3
CLIPPED_MOMENTS = 2
CLIP_BEFORE_S, CLIP_AFTER_S = 20, 8


def seconds(clock: str) -> float:
    """'1:02:03' / '48:35' / '0' -> seconds."""
    s = 0.0
    for part in clock.split(":"):
        s = s * 60 + float(part)
    return s


def run(*cmd: str) -> None:
    print("$", " ".join(cmd), flush=True)
    subprocess.run([sys.executable, *cmd], check=True)


def pick_moments(moments: list[dict]) -> list[dict]:
    """Goals the event model saw, its two most confident shots, and a few dangerous losses spread over the match."""
    goals = [m for m in moments if m["kind"].startswith("GOAL")]
    shots = sorted((m for m in moments if m["kind"].startswith("SHOT")), key=lambda m: -m.get("conf", 0))[:2]
    danger = [m for m in moments if m["kind"].startswith("наша потеря")]
    step = max(1, len(danger) // MAX_DANGER_MOMENTS)
    picked = goals + shots + danger[::step][:MAX_DANGER_MOMENTS]
    return sorted({m["t"]: m for m in picked}.values(), key=lambda m: m["t"])


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--video", required=True)
    p.add_argument("--job", required=True)
    p.add_argument("--work", required=True)
    p.add_argument("--weights", required=True)
    p.add_argument("--tdeed", required=True, help="patched T-DEED with the fine-tuned checkpoint")
    p.add_argument("--out", required=True)
    p.add_argument("--detector", choices=["roboflow", "coco"], default="roboflow")
    a = p.parse_args()
    with open(a.job, encoding="utf-8") as f:
        job = json.load(f)
    for key in ("ours", "opp", "kits", "halves"):
        if key not in job:
            raise SystemExit(f"{a.job}: '{key}' is missing")
    if len(job["kits"]) != 2 or len(job["halves"]) != 2:
        raise SystemExit(f"{a.job}: need two kits (ours first) and two halves")
    sys.path.insert(0, CLUB)
    from kits import kit_seeds
    unknown = [k for k in job["kits"] if k not in kit_seeds()]
    if unknown:
        raise SystemExit(f"{a.job}: unknown kit colours {unknown}; known: {sorted(kit_seeds())}")
    ckpt = os.path.join(a.tdeed, "checkpoints", "SoccerNetBall", TDEED_MODEL, "checkpoint_best.pt")
    if not os.path.isfile(ckpt):
        raise SystemExit(f"fine-tuned T-DEED checkpoint missing: {ckpt}")

    halves = [(seconds(k), seconds(e)) for k, e in job["halves"]]
    halves_arg = ",".join(f"{k:g}-{e:g}" for k, e in halves)
    start, end = halves[0][0], halves[1][1]
    out, rep = os.path.join(a.work, "run"), os.path.join(a.work, "report")
    os.makedirs(out, exist_ok=True)
    os.makedirs(os.path.join(rep, "moments"), exist_ok=True)
    os.makedirs(os.path.join(rep, "clips"), exist_ok=True)
    os.environ["DEVICE"] = "cuda"  # read by the patched T-DEED

    run(f"{CLUB}/track.py", "--video", a.video, "--out", out, "--weights", a.weights, "--fps", "5",
        "--start", f"{start:g}", "--end", f"{end:g}", "--device", "cuda:0", "--detector", a.detector,
        "--kits", ",".join(job["kits"]))
    run(f"{CLUB}/team_gallery.py", "--run", out, "--video", a.video, "--out", os.path.join(rep, "teams.jpg"))
    shutil.rmtree(os.path.join(a.tdeed, "inference_output"), ignore_errors=True)
    run(f"{CLUB}/tdeed_events.py", "--video", a.video, "--tdeed", a.tdeed, "--model", TDEED_MODEL,
        "--out", os.path.join(out, "events.json"), "--start", f"{start:g}", "--end", f"{end:g}")
    run(f"{CLUB}/analyze.py", "--run", out, "--out", rep, "--ours-team", "0", "--ours-name", job["ours"],
        "--opp-name", job["opp"], "--halves", halves_arg, "--events", os.path.join(out, "events.json"))
    run(f"{CLUB}/deep.py", "--run", out, "--rep", rep, "--ours-team", "0", "--halves", halves_arg,
        "--ours-name", job["ours"], "--opp-name", job["opp"])

    with open(os.path.join(rep, "moments.json"), encoding="utf-8") as f:
        chosen = pick_moments(json.load(f))
    with open(os.path.join(rep, "moments.json"), "w", encoding="utf-8") as f:
        json.dump(chosen, f, ensure_ascii=False, indent=1)
    if chosen:
        run(f"{CLUB}/render.py", "--run", out, "--video", a.video, "--ours-team", "0",
            "--out", os.path.join(rep, "moments"), "--moments", os.path.join(rep, "moments.json"))
    for m in chosen[:CLIPPED_MOMENTS]:
        stem = f"{int(m['t'] // 60):03d}m{int(m['t'] % 60):02d}s"
        run(f"{CLUB}/clip.py", "--run", out, "--video", a.video, "--ours-team", "0",
            "--start", f"{m['t'] - CLIP_BEFORE_S:g}", "--end", f"{m['t'] + CLIP_AFTER_S:g}",
            "--out", os.path.join(rep, "clips", f"{stem}.mp4"))

    run(f"{CLUB}/tables.py", os.path.join(rep, "summary.json"), "--out", os.path.join(rep, "tables.md"))
    shutil.copy(os.path.join(CLUB, "report_method.md"), os.path.join(rep, "method.md"))
    run(f"{CLUB}/auto_report.py", "--rep", rep, "--ours", job["ours"], "--opp", job["opp"],
        "--score", job.get("score", ""), "--date", job.get("date", ""))
    run(f"{CLUB}/to_html.py", os.path.join(rep, "report.md"), "--out", a.out,
        "--eyebrow", f"Разбор матча · {job['ours']} – {job['opp']}")


if __name__ == "__main__":
    main()
