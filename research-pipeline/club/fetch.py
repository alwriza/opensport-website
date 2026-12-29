"""Download the club's two matches from YouTube into gs://<bucket>/club/<name>.mp4 (1080p).

    python3 club/fetch.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import YTDLP_FORMAT, env  # noqa: E402

VIDEOS = {
    "m1_kyzylzhar_zhaiyk_u13": "https://www.youtube.com/watch?v=8qF5yFr9oJc",
    "m2_okzhetpes_kyzylzhar": "https://www.youtube.com/watch?v=15Ss_HMDAZY",
}


def main() -> None:
    # YouTube changes its player every few weeks; an old yt-dlp then sees no formats.
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "yt-dlp", "yt-dlp-ejs"], check=True)
    bucket = env("RESEARCH_BUCKET").rstrip("/")
    for name, url in VIDEOS.items():
        with tempfile.TemporaryDirectory() as workdir:
            local = os.path.join(workdir, f"{name}.mp4")
            subprocess.run(["yt-dlp", "--no-playlist", "-f", YTDLP_FORMAT, "-o", local, url], check=True)
            subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height,r_frame_rate",
                            "-of", "compact", local], check=True)
            subprocess.run(["gcloud", "storage", "cp", local, f"{bucket}/club/{name}.mp4"], check=True)
            print(f"uploaded {name}", flush=True)


if __name__ == "__main__":
    main()
