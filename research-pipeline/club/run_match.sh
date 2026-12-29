#!/bin/bash
# One club match end to end on one GPU; run the two matches side by side, one per GPU:
#   bash club/bg.sh /kaggle/temp/m1.log bash club/run_match.sh m1 0 roboflow [start end]
#   bash club/bg.sh /kaggle/temp/m2.log bash club/run_match.sh m2 1 coco 960 7700
# Tracking first (track.py, then the team crop gallery), then T-DEED events. Each match gets
# its own symlinked T-DEED copy because T-DEED always writes inference_output/ in its cwd.
set -euo pipefail
m=$1; gpu=$2; detector=$3; start=${4:-0}; end=${5:-0}
export CUDA_VISIBLE_DEVICES=$gpu
cd /kaggle/working/opensport/research-pipeline
v=/kaggle/temp/v/$m.mp4
o=/kaggle/temp/out/$m
mkdir -p "$o"
python club/track.py --video "$v" --out "$o" --weights /kaggle/working/weights --fps 5 --start "$start" --end "$end" --device cuda:0 --detector "$detector"
python club/team_gallery.py --run "$o" --video "$v" --out "$o/teams.jpg"
[ -d "/kaggle/temp/tdeed_$m" ] || cp -as /kaggle/working/T-DEED "/kaggle/temp/tdeed_$m"
rm -rf "/kaggle/temp/tdeed_$m/inference_output"
python club/tdeed_events.py --video "$v" --tdeed "/kaggle/temp/tdeed_$m" --out "$o/events.json" --start "$start" --end "$end"
echo "match $m done"
