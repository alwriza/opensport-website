"""Show images (and JSON files) inline in a Kaggle/Jupyter cell:  %run club/show.py a.png b.json ..."""
import json
import sys

from IPython.display import Image, display

for path in sys.argv[1:]:
    if path.endswith(".json"):
        with open(path) as f:
            print(json.dumps(json.load(f), ensure_ascii=False, indent=1)[:6000])
    else:
        display(Image(filename=path))
