"""Download the two source spreadsheets the way they were obtained by hand.

    python scripts/download_sources.py            # both
    python scripts/download_sources.py --only ceres
    python scripts/download_sources.py --only usda

CERES  The EU operator list is a plain file on CERES's website
       (Online tools > Certified clients). A direct HTTP download.

USDA   The Organic Integrity Database has no download link: its search page
       has an "Export to Excel" button. This script drives a headless browser
       (Playwright/Chromium) through the same clicks a person makes:
       Country/Territory = Uganda > Search > Export to Excel.

Each file is checked before it replaces the previous one: it must open, have
the expected columns and contain Ugandan rows. A failed download leaves the
last good file in place and is recorded in data/live/download_status.json, so
the sweep reports it instead of silently using stale data.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import argparse
import io
import shutil
import tempfile
from datetime import datetime, timezone

import pandas as pd
import requests

from common import (CERES_EU_URL, CERES_XLSX, DOWNLOAD_STATUS, NOP_XLSX, OID_SEARCH_URL,
                    load_json, save_json)

UA = "Mozilla/5.0 (compatible; SoulAgriComplianceBot/1.0; +https://github.com/)"


def _validate_ceres(content: bytes) -> int:
    df = pd.read_excel(io.BytesIO(content), sheet_name=0)
    need = {"Operator No", "Name", "Country", "Certificate No", "Validity of certification"}
    missing = need - set(df.columns)
    if missing:
        raise ValueError(f"CERES file is missing columns {sorted(missing)}")
    n = int((df["Country"].astype(str).str.strip() == "Uganda").sum())
    if n == 0:
        raise ValueError("CERES file has no Ugandan operators")
    return n


def _validate_usda(path: Path) -> int:
    df = pd.read_excel(path, sheet_name=0)
    need = {"Operation ID", "Operation Name", "Physical Address: Country", "Operation Certification Status"}
    missing = need - set(df.columns)
    if missing:
        raise ValueError(f"USDA export is missing columns {sorted(missing)}")
    n = int((df["Physical Address: Country"].astype(str).str.strip() == "Uganda").sum())
    if n == 0:
        raise ValueError("USDA export has no Ugandan operations")
    return n


def download_ceres() -> dict:
    r = requests.get(CERES_EU_URL, timeout=120, headers={"User-Agent": UA})
    r.raise_for_status()
    n = _validate_ceres(r.content)
    CERES_XLSX.parent.mkdir(parents=True, exist_ok=True)
    CERES_XLSX.write_bytes(r.content)
    return {"file": str(CERES_XLSX.name), "uganda_rows": n, "bytes": len(r.content)}


def download_usda(country: str = "Uganda", url: str = OID_SEARCH_URL, headless: bool = True,
                  timeout_ms: int = 180_000) -> dict:
    from playwright.sync_api import sync_playwright  # imported here so other scripts don't need it

    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        ctx = browser.new_context(accept_downloads=True, user_agent=UA)
        page = ctx.new_page()
        page.set_default_timeout(timeout_ms)
        page.goto(url, wait_until="networkidle")

        # Country/Territory is a Telerik multiselect: type, then pick the option.
        box = page.locator("#country-multiselect")
        box.click()
        box.fill(country)
        page.get_by_role("option", name=country, exact=True).first.click()
        page.keyboard.press("Escape")

        page.locator("button[title='Search for Operations']").first.click()
        page.wait_for_load_state("networkidle")
        # Wait until the result grid shows an operation in the chosen country
        # (best effort: the export below is validated either way).
        try:
            page.get_by_role("gridcell", name=country).first.wait_for(timeout=60_000)
        except Exception:
            page.wait_for_timeout(5_000)

        with page.expect_download(timeout=timeout_ms) as dl:
            page.locator("button.exportToExcel, button[title='Export to Excel']").first.click()
        tmp_file = Path(tmp) / "export.xlsx"
        dl.value.save_as(tmp_file)
        browser.close()

        n = _validate_usda(tmp_file)
        NOP_XLSX.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(tmp_file, NOP_XLSX)
        return {"file": str(NOP_XLSX.name), "uganda_rows": n, "bytes": NOP_XLSX.stat().st_size}


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", choices=["ceres", "usda"])
    ap.add_argument("--usda-url", default=OID_SEARCH_URL, help=argparse.SUPPRESS)  # tests
    ap.add_argument("--headed", action="store_true", help="show the browser (debugging)")
    a = ap.parse_args(argv)

    status = load_json(DOWNLOAD_STATUS, {}) or {}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    jobs = {"ceres": download_ceres,
            "usda": lambda: download_usda(url=a.usda_url, headless=not a.headed)}
    for name, fn in jobs.items():
        if a.only and a.only != name:
            continue
        try:
            info = fn()
            status[name] = {"ok": True, "at": now, **info}
            print(f"{name}: ok, {info['uganda_rows']} Ugandan rows")
        except Exception as e:  # keep the last good file; report the failure
            prev = status.get(name, {})
            status[name] = {"ok": False, "at": now, "error": f"{type(e).__name__}: {e}"[:400],
                            "last_ok": prev.get("at") if prev.get("ok") else prev.get("last_ok")}
            print(f"{name}: FAILED: {e}", file=sys.stderr)
    save_json(DOWNLOAD_STATUS, status)
    return status


if __name__ == "__main__":
    main()
