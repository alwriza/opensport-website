#!/bin/bash
# GPU machine setup for the club analysis (repo already cloned to $ROOT/opensport).
#   bash /kaggle/working/opensport/research-pipeline/club/kaggle_setup.sh            (Kaggle)
#   ROOT=/workspace bash /workspace/opensport/research-pipeline/club/kaggle_setup.sh  (RunPod)
set -euo pipefail
ROOT=${ROOT:-/kaggle/working}
PIPE=$ROOT/opensport/research-pipeline
pip install -q ultralytics supervision==0.26.1 umap-learn gdown easyocr mplsoccer markdown pyarrow "git+https://github.com/roboflow/sports.git" 2>&1 | tail -3
mkdir -p $ROOT/weights
cd $ROOT/weights
[ -s football-player-detection.pt ] || gdown -q -O football-player-detection.pt "https://drive.google.com/uc?id=17PXFNlx-jI7VjVo_vQnB1sONjRyvoB-q"
[ -s football-ball-detection.pt ] || gdown -q -O football-ball-detection.pt "https://drive.google.com/uc?id=1isw4wx-MK9h9LMr36VvIWlJD6ppUvw7V"
[ -s football-pitch-detection.pt ] || gdown -q -O football-pitch-detection.pt "https://drive.google.com/uc?id=1Ma5Kt86tgpdjCTKfum79YMgNnSjcoOyf"
ls -la $ROOT/weights
# T-DEED at the pinned commit with the SoccerNet Ball checkpoint, patched for the device.
TDEED=$ROOT/T-DEED
if [ ! -d "$TDEED" ]; then
  git clone -q https://github.com/arturxe2/T-DEED.git "$TDEED"
  git -C "$TDEED" checkout -q "$(cd $PIPE && python -c 'import config; print(config.TDEED_SHA)')"
  pip install -q SoccerNet
  (cd $PIPE && DEVICE=cuda python fetch_tdeed_checkpoint.py "$TDEED" && DEVICE=cuda python patch_tdeed.py "$TDEED")
fi
python -c "import torch, ultralytics, supervision, umap, sports; print('ok', torch.cuda.device_count(), 'GPUs')"
