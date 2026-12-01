"""Build docs/index.html: inject data files into src/template.html.

The result is one self-contained page (no server, no external data calls),
served by GitHub Pages from /docs.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import json

from common import DATA, DOCS, SRC, SWEEP_SUMMARY, load_json

PLACEHOLDERS = {
    "__SUPPLIERS__": DATA / "suppliers.json",
    "__PARTNERS__": DATA / "partners.json",
    "__MAAIF__": DATA / "maaif_organic_compatible.json",
    "__NURS__": DATA / "nurseries.json",
}


def compact(obj) -> str:
    # Escape '</' so data can never close the <script> tag.
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def main() -> str:
    html = (SRC / "template.html").read_text(encoding="utf-8")
    for key, path in PLACEHOLDERS.items():
        if key not in html:
            raise SystemExit(f"template is missing placeholder {key}")
        html = html.replace(key, compact(load_json(path)))
    html = html.replace("__SWEEP__", compact(load_json(SWEEP_SUMMARY)))
    leftover = [p for p in (*PLACEHOLDERS, "__SWEEP__") if p in html]
    if leftover:
        raise SystemExit(f"unreplaced placeholders: {leftover}")
    DOCS.mkdir(exist_ok=True)
    out = DOCS / "index.html"
    out.write_text(html, encoding="utf-8")
    print(f"built {out.relative_to(DOCS.parent)} ({len(html)//1024} KB)")
    return html


if __name__ == "__main__":
    main()
