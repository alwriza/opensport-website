#!/bin/bash
# Kaggle -> bucket: pack the given paths into one tar and PUT it to the signed URL on line 1
# of /kaggle/temp/urls.txt (line 2 is the matching GET URL for the analysis side).
#   bash xfer.sh /kaggle/temp/out/m1 [more paths...]
set -euo pipefail
tar cf /kaggle/temp/k2w.tar "$@"
curl -sSf -X PUT -T /kaggle/temp/k2w.tar "$(sed -n 1p /kaggle/temp/urls.txt)"
ls -la /kaggle/temp/k2w.tar
echo sent
