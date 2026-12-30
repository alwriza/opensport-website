"""Put an already built report (to_html.py output) into the current OpenSport page design,
keeping its text, tables, images and videos as they are.

    python3 club/restyle.py old_report.html --out new_report.html --eyebrow "Пилот · ФК Кызылжар · 30.12.2026"
"""

from __future__ import annotations

import argparse
import os
import re

from to_html import page


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("html")
    p.add_argument("--out", required=True)
    p.add_argument("--eyebrow", required=True)
    a = p.parse_args()
    with open(a.html, encoding="utf-8") as f:
        old = f.read()
    title = re.search(r"<title>(.*?)</title>", old, re.S)
    body = re.search(r"<body>(.*)</body>", old, re.S)
    if not title or not body:
        raise SystemExit(f"{a.html}: no <title> or <body>; not a to_html.py report")
    # Reports built before report.md had a blank line above its first list show "- item" inside a <p>.
    html = re.sub(r"<p>([^<]*?:)\n- (.*?)</p>",
                  lambda m: f"<p>{m.group(1)}</p><ul><li>" + "</li><li>".join(m.group(2).split("\n- ")) + "</li></ul>",
                  body.group(1), count=1, flags=re.S)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(page(title.group(1), html, a.eyebrow))
    print(f"{a.out}: {os.path.getsize(a.out) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
