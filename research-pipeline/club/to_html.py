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

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "public")

# OpenSport site style (src/index.css): cream paper, deep pitch green, Archivo + IBM Plex Mono.
CSS = """
:root { --bg: #f2f0ea; --card: #ebe8e0; --ink: #14150f; --muted: #5a5c53; --line: #d9d5c9; --green: #0e5c3a;
        --green-soft: #b8d9c7; --sans: Archivo, Arial, sans-serif; --mono: 'IBM Plex Mono', monospace; }
* { box-sizing: border-box; }
html { background: var(--bg); }
body { margin: 0; font-family: var(--sans); color: var(--ink); background: var(--bg); line-height: 1.6;
       -webkit-font-smoothing: antialiased; font-size: 16px; counter-reset: sec; }
::selection { background: var(--green-soft); }
.top { border-bottom: 1px solid var(--line); }
.top-in, main, .foot-in { max-width: 1040px; margin: 0 auto; padding: 0 28px; }
.top-in { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding-top: 18px; padding-bottom: 18px; }
.top img { height: 44px; width: auto; display: block; margin: 0; border: 0; border-radius: 0; background: none; filter: url(#ink); }
.eyebrow { font: 500 11px/1.4 var(--mono); letter-spacing: .12em; text-transform: uppercase; color: var(--muted); }
main { padding-top: 56px; padding-bottom: 40px; }
h1, h2, h3 { letter-spacing: -.025em; font-weight: 800; }
h1 { font-size: 44px; line-height: 1.05; margin: 0 0 18px; max-width: 880px; }
h2 { counter-increment: sec; font-size: 28px; line-height: 1.15; margin: 72px 0 18px; padding-top: 22px; border-top: 2px solid var(--ink); }
h2::before { content: counter(sec, decimal-leading-zero); display: block; font: 500 12px/1 var(--mono); letter-spacing: .12em;
             color: var(--green); margin-bottom: 10px; }
h3 { font-size: 20px; margin: 40px 0 10px; }
p { margin: 0 0 14px; max-width: 820px; }
strong { font-weight: 700; }
a { color: var(--green); }
ul, ol { max-width: 840px; padding-left: 22px; }
li { margin-bottom: 10px; }
ol { counter-reset: item; list-style: none; padding-left: 0; }
ol > li { counter-increment: item; position: relative; padding-left: 44px; }
ol > li::before { content: counter(item, decimal-leading-zero); position: absolute; left: 0; top: 2px;
                  font: 500 13px/1.4 var(--mono); color: var(--green); }
li::marker { color: var(--green); }
img, video { display: block; max-width: 100%; height: auto; margin: 14px 0; border: 1px solid var(--line); border-radius: 4px; background: #fff; }
.tw { overflow-x: auto; margin: 16px 0 22px; }
table { border-collapse: collapse; font-size: 14px; min-width: 60%; }
th { font: 500 11px/1.4 var(--mono); letter-spacing: .08em; text-transform: uppercase; color: var(--muted); text-align: left;
     padding: 8px 14px 8px 0; border-bottom: 1.5px solid var(--ink); white-space: nowrap; }
td { padding: 9px 14px 9px 0; border-bottom: 1px solid var(--line); vertical-align: top; font-variant-numeric: tabular-nums; }
td:not(:first-child) { font-family: var(--mono); font-size: 13.5px; }
tr:hover td { background: rgba(14, 92, 58, .04); }
blockquote { margin: 18px 0; padding: 14px 18px; background: var(--card); border-left: 3px solid var(--green); border-radius: 0 4px 4px 0; }
blockquote p:last-child { margin-bottom: 0; }
code { font-family: var(--mono); font-size: 13px; background: var(--card); padding: 1px 5px; border-radius: 3px; }
hr { border: 0; border-top: 1px solid var(--line); margin: 40px 0; }
.foot { border-top: 1px solid var(--line); margin-top: 56px; }
.foot-in { display: flex; justify-content: space-between; gap: 16px; flex-wrap: wrap; padding-top: 22px; padding-bottom: 32px; }
@media (max-width: 640px) { h1 { font-size: 32px; } h2 { font-size: 23px; margin-top: 56px; } .top-in, main, .foot-in { padding-left: 18px; padding-right: 18px; } }
@media print { body { background: #fff; } h2 { break-after: avoid; } img, video, table { break-inside: avoid; } }
"""

FONTS = [  # (family, file, weight, unicode-range or None)
    ("Archivo", "archivo-latin.woff2", "400 900", None),
    ("Archivo", "archivo-latin-ext.woff2", "400 900", "U+0100-024F, U+1E00-1EFF"),
    ("IBM Plex Mono", "plex-mono-latin.woff2", "400", None),
    ("IBM Plex Mono", "plex-mono-cyrillic.woff2", "400", "U+0400-052F"),
    ("IBM Plex Mono", "plex-mono-medium-latin.woff2", "500 700", None),
    ("IBM Plex Mono", "plex-mono-medium-cyrillic.woff2", "500 700", "U+0400-052F"),
]


def data_uri(path: str, mime: str) -> str:
    with open(path, "rb") as f:
        return f"data:{mime};base64,{base64.b64encode(f.read()).decode()}"


def page(title: str, body: str, eyebrow: str) -> str:
    """The report body in the OpenSport page: header with logo, embedded site fonts, footer."""
    faces = "".join(
        f"@font-face {{ font-family: '{fam}'; src: url({data_uri(os.path.join(ASSETS, 'fonts', file), 'font/woff2')}) format('woff2'); "
        f"font-weight: {weight}; font-display: swap;{f' unicode-range: {rng};' if rng else ''} }}"
        for fam, file, weight, rng in FONTS)
    logo = data_uri(os.path.join(ASSETS, "logo.svg"), "image/svg+xml")
    body = re.sub(r"<table>", '<div class="tw"><table>', body).replace("</table>", "</table></div>")
    return (f'<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8"><title>{title}</title>'
            f'<meta name="viewport" content="width=device-width, initial-scale=1"><style>{faces}{CSS}</style></head><body>'
            # The site's filter: keep the green emblem, turn the white wordmark into ink on paper.
            f'<svg width="0" height="0" style="position:absolute"><filter id="ink" color-interpolation-filters="sRGB">'
            f'<feColorMatrix type="matrix" values=".078 0 0 0 0 -.918 1 0 0 0 0 0 .059 0 0 0 0 0 1 0"/></filter></svg>'
            f'<header class="top"><div class="top-in"><img src="{logo}" alt="OPENsport"><span class="eyebrow">{eyebrow}</span></div></header>'
            f'<main>{body}</main>'
            f'<footer class="foot"><div class="foot-in"><span class="eyebrow">OPENsport · opensport.app</span>'
            f'<span class="eyebrow">Анализ сделан моделями компьютерного зрения</span></div></footer></body></html>')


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
    p.add_argument("--eyebrow", default="OPENsport · анализ матча")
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
        f.write(page(title, body, a.eyebrow))
    print(f"{a.out}: {os.path.getsize(a.out) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
