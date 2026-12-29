#!/bin/bash
# The whole club pilot as one Kaggle "Save & Run All" version (interactive sessions stop after
# 40 minutes without edits, and take /kaggle/temp with them). Everything worth keeping ends up
# in /kaggle/working/club, which the saved version keeps.
#   !git clone -q --branch research-team-diagnostics https://github.com/alwriza/opensport-website.git /kaggle/working/opensport && bash /kaggle/working/opensport/research-pipeline/club/commit_all.sh
set -uo pipefail
C=/kaggle/working/opensport/research-pipeline/club
K=/kaggle/working/club
mkdir -p $K /kaggle/temp
exec > >(tee -a $K/log.txt) 2>&1
step() { echo "=== $(date +%H:%M:%S) $*"; }

step setup
bash $C/kaggle_setup.sh || exit 1
pip install -q -U --pre "yt-dlp[default]" deno
step fetch
bash $C/kaggle_fetch.sh || exit 1

step tracking + events, both matches
cd /kaggle/working/opensport/research-pipeline
bash $C/run_match.sh m1 0 roboflow red,teal > $K/m1.log 2>&1 & p1=$!
bash $C/run_match.sh m2 1 coco white,sky 960 7700 > $K/m2.log 2>&1 & p2=$!
wait $p1 $p2   # not a bare wait: that also waits for the tee behind exec > >(tee ...) and never returns
tail -n 3 $K/m1.log $K/m2.log

step post
bash $C/post.sh m1 0 0-2130,2915-5130 Жайык "3330,3660" "3305-3340,3630-3665" || echo "post m1 failed"
bash $C/post.sh m2 0 984-3790,4732-7650 Окжетпес "3183,4814,5848,5867,6356,6667" \
  "3165-3190,4795-4825,5828-5872,6340-6362,6650-6672" || echo "post m2 failed"
step report
bash $C/build_report.sh || echo "report failed"

step save
for m in m1 m2; do
  mkdir -p $K/out_$m
  cp /kaggle/temp/out/$m/*.parquet /kaggle/temp/out/$m/*.json /kaggle/temp/out/$m/*.jpg $K/out_$m/ 2>/dev/null
  cp -r /kaggle/temp/out/$m/qa $K/out_$m/ 2>/dev/null
done
cp -r /kaggle/temp/rep $K/ 2>/dev/null
du -sh $K/*
step done
