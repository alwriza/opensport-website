#!/bin/bash
# Prepare a RunPod GPU pod (PyTorch template) for kaggle/finetune.py.
#   bash /workspace/opensport/research-pipeline/kaggle/runpod_setup.sh
# Leaves: /workspace/T-DEED (pinned, patched, original checkpoint). The training tar goes to /workspace/opensport.tar.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
apt-get update -qq && apt-get install -y -qq ffmpeg > /dev/null
TDEED_SHA=$(python3 -c "import config; print(config.TDEED_SHA)")
[ -d /workspace/T-DEED ] || git clone -q https://github.com/arturxe2/T-DEED.git /workspace/T-DEED
git -C /workspace/T-DEED checkout -q "$TDEED_SHA"
pip install -q SoccerNet gdown timm tabulate opencv-python-headless wandb  # T-DEED inference.py imports wandb
python3 fetch_tdeed_checkpoint.py /workspace/T-DEED
python3 patch_tdeed.py /workspace/T-DEED
nvidia-smi -L
echo "setup done"
