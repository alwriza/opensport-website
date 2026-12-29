"""Show images (and JSON files) inline in a Kaggle/Jupyter cell or console:  %run club/show.py a.png b.json ...
Images go out as HTML <img> at full width: the Kaggle console shrinks plain image outputs to a thumbnail."""
import base64
import json
import mimetypes
import sys

from IPython.display import HTML, display

for path in sys.argv[1:]:
    if path.endswith(".json"):
        with open(path) as f:
            print(json.dumps(json.load(f), ensure_ascii=False, indent=1)[:6000])
    else:
        with open(path, "rb") as f:
            data = base64.b64encode(f.read()).decode()
        mime = mimetypes.guess_type(path)[0] or "image/png"
        display(HTML(f'<img src="data:{mime};base64,{data}" style="width:100%;max-width:none;height:auto">'))
