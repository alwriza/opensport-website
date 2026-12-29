#!/bin/bash
# Resume the club pilot after tracking: T-DEED events for both matches, then post, report, save.
# Used when commit_all.sh got through tracking but T-DEED failed (it needs DEVICE=cuda).
#   setsid nohup bash /kaggle/working/opensport/research-pipeline/club/resume_events.sh > /kaggle/resume.log 2>&1 < /dev/null &
set -uo pipefail
C=/kaggle/working/opensport/research-pipeline/club
K=/kaggle/working/club
exec > >(tee -a $K/log.txt) 2>&1
step() { echo "=== $(date +%H:%M:%S) $*"; }

step resume: waiting for the old run to stop
while pgrep -f run_match.sh >/dev/null; do sleep 20; done
pkill -f commit_all.sh; pkill -f club/post.sh; pkill -f club/analyze.py; pkill -f club/render.py; pkill -f club/clip.py
sleep 2

step events, both matches
cd /kaggle/working/opensport/research-pipeline
ev() {  # match gpu start end
  [ -d "/kaggle/temp/tdeed_$1" ] || cp -as /kaggle/working/T-DEED "/kaggle/temp/tdeed_$1"
  rm -rf "/kaggle/temp/tdeed_$1/inference_output"
  CUDA_VISIBLE_DEVICES=$2 DEVICE=cuda python club/tdeed_events.py --video /kaggle/temp/v/$1.mp4 \
    --tdeed "/kaggle/temp/tdeed_$1" --out /kaggle/temp/out/$1/events.json --start $3 --end $4
}
# wait on the two PIDs: a bare `wait` also waits for the tee behind `exec > >(tee ...)` and never returns
pids=()
[ -s /kaggle/temp/out/m1/events.json ] || { ev m1 0 0 0 > $K/m1_events.log 2>&1 & pids+=($!); }
[ -s /kaggle/temp/out/m2/events.json ] || { ev m2 1 960 7700 > $K/m2_events.log 2>&1 & pids+=($!); }
[ ${#pids[@]} -eq 0 ] || wait "${pids[@]}"
tail -n 2 $K/m1_events.log $K/m2_events.log

step post
pip install -q mplsoccer markdown 2>&1 | tail -1
bash $C/post.sh m1 0 0-2130,2915-5130 Жайык "3330,3660" "3305-3340,3630-3665" || echo "post m1 failed"
bash $C/post.sh m2 0 984-3790,4732-7650 Окжетпес "3183,4814,5848,5867,6356,6667" \
  "3165-3190,4795-4825,5828-5872,6340-6362,6650-6672" || echo "post m2 failed"
step report
bash $C/build_report.sh || echo "report failed"

step save
for m in m1 m2; do
  mkdir -p $K/out_$m
  cp /kaggle/temp/out/$m/*.parquet /kaggle/temp/out/$m/*.json /kaggle/temp/out/$m/*.jpg $K/out_$m/ 2>/dev/null
done
cp -r /kaggle/temp/rep $K/ 2>/dev/null
du -sh $K/*
step done
