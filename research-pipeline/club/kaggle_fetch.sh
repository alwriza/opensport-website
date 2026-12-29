#!/bin/bash
# Download the two club matches on Kaggle (YouTube asks the GCP VM to sign in).
# Needs: pip install -U --pre "yt-dlp[default]" deno.  Run it in the foreground: started
# through bg.sh, yt-dlp does not find deno and YouTube answers 403.
set -euo pipefail
mkdir -p /kaggle/temp/v && cd /kaggle/temp/v
yt-dlp --no-playlist --no-progress -N 8 -f bv -S res:1080,vcodec:h264 -o m1.mp4 https://www.youtube.com/watch?v=8qF5yFr9oJc
yt-dlp --no-playlist --no-progress -N 8 -f bv -S res:1080,vcodec:h264 -o m2.mp4 https://www.youtube.com/watch?v=15Ss_HMDAZY
for m in m1 m2; do ffprobe -v error -show_entries stream=codec_name,width,height,r_frame_rate:format=duration -of compact $m.mp4; done
echo downloaded
