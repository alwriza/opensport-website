#!/bin/bash
# Night of 30 Dec 2026 on one RunPod GPU: a gentler full run, then a learning curve (4 and 8 of the 13
# training matches) to see how much more gold data would help. Frames are extracted once and shared.
#   ACC_GRAD=4 bash /workspace/opensport/research-pipeline/kaggle/runpod_experiments.sh   (4 on a 24 GB card, 2 on 48 GB) > /workspace/exp.log 2>&1 &
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
DATA=/workspace/data/opensport
CKPT=/workspace/T-DEED/checkpoints/SoccerNetBall/SoccerNetBall_opensport/checkpoint_best.pt
mkdir -p /workspace/frames
run() {  # name, then finetune.py arguments
  local name=$1; shift
  if [ -f /workspace/runs/$name/comparison.json ]; then echo "=== $name already done"; return; fi
  mkdir -p /workspace/runs/$name && ln -sfn /workspace/frames /workspace/runs/$name/frames
  echo "=== $name start $(date -u +%T)"
  DEVICE=cuda python -u finetune.py --data $DATA --tdeed /workspace/T-DEED --work /workspace/runs/$name --acc-grad "${ACC_GRAD:-2}" "$@"
  cp "$CKPT" /workspace/runs/$name/
  echo "=== $name done $(date -u +%T)"
}
run lr5e-5_all --lr 5e-5 --epochs 4
# Learning curve: same schedule for every size, last epoch kept (val-best on one match kept the untrained model at 8).
run curve_n4 --lr 2e-4 --epochs 2 --keep last --train-matches 4
run curve_n8 --lr 2e-4 --epochs 2 --keep last --train-matches 8
run curve_n13 --lr 2e-4 --epochs 2 --keep last
