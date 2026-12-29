"""Markdown report -> one self-contained HTML file (images and videos inlined), to send as a single file.

    python3 club/to_html.py report.md --out report.html

Image and video paths in the Markdown are relative to the Markdown file; videos go in as raw HTML,
e.g. <video controls width="100%" src="clips/goal1.mp4"></video>. A line {{include m1/tables.md}}
is replaced by that file.
"""

from __future__ import annotations

import argparse
import base64
import mimetypes
import os
import re

import markdown

CSS = """
body { font-family: -apple-system, Segoe UI, Roboto, Arial, sans-serif; max-width: 1100px; margin: 32px auto;
       padding: 0 20px; color: #1d1d1f; line-height: 1.5; }
h1 { font-size: 30px; margin-bottom: 4px; } h2 { margin-top: 44px; border-bottom: 2px solid #d7263d; padding-bottom: 4px; }
h3 { margin-top: 28px; } img { max-width: 100%; border-radius: 6px; margin: 8px 0; }
table { border-collapse: collapse; margin: 12px 0; font-size: 14px; } th, td { border: 1px solid #ddd; padding: 6px 10px; }
th { background: #f4f4f6; text-align: left; } td { vertical-align: top; }
video { max-width: 100%; border-radius: 6px; margin: 8px 0; }
blockquote { border-left: 4px solid #1b98e0; margin: 12px 0; padding: 4px 14px; background: #f3f8fc; }
code { background: #f4f4f6; padding: 1px 4px; border-radius: 4px; }
"""


def inline_media(html: str, base: str) -> str:
    def repl(m: re.Match) -> str:
        src = m.group(2)
        if src.startswith(("http:", "https:", "data:")):
            return m.group(0)
        path = os.path.join(base, src)
        mime = mimetypes.guess_type(path)[0] or "image/png"
        with open(path, "rb") as f:
            data = base64.b64encode(f.read()).decode()
        return f'{m.group(1)}data:{mime};base64,{data}{m.group(3)}'

    return re.sub(r'(<(?:img|video|source)[^>]*src=")([^"]+)(")', repl, html)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("md")
    p.add_argument("--out", required=True)
    a = p.parse_args()
    base = os.path.dirname(os.path.abspath(a.md))
    with open(a.md, encoding="utf-8") as f:
        text = f.read()
    text = re.sub(r"^\{\{include (.+?)\}\}$", lambda m: open(os.path.join(base, m.group(1)), encoding="utf-8").read(),
                  text, flags=re.M)
    title = next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), "Отчёт")
    body = markdown.markdown(text, extensions=["tables", "sane_lists"])
    body = inline_media(body, base)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(f'<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8"><title>{title}</title>'
                f'<meta name="viewport" content="width=device-width, initial-scale=1"><style>{CSS}</style></head>'
                f'<body>{body}</body></html>')
    print(f"{a.out}: {os.path.getsize(a.out) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
