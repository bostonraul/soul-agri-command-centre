"""Read a USDA Organic Integrity Database operation profile.

The profile page (https://organic.ams.usda.gov/integrity/CP/OPP?nopid=<id>) is
rendered by JavaScript, so it is fetched through Firecrawl, which returns it as
markdown. parse_profile() turns that markdown into a small record.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import os
import re
import time

import requests

from common import OID_PROFILE_URL

FIRECRAWL_URL = os.environ.get("FIRECRAWL_API_URL", "https://api.firecrawl.dev/v2/scrape")


def _field(md: str, label: str) -> str:
    """Value on the first non-empty line after 'Label:'."""
    m = re.search(rf"{re.escape(label)}:\s*\n+\s*([^\n]+)", md)
    if not m:
        return ""
    v = m.group(1).strip()
    v = re.sub(r"\\?\[([^\]]*)\\?\]", r"[\1]", v)  # unescape \[CERES\]
    return v.replace("\\", "").strip()


def parse_profile(md: str) -> dict:
    head = re.search(r"Operation Profile \((\d+)\)(?: updated on ([\d/]+))?", md)
    rec = {
        "nop_id": head.group(1) if head else "",
        "profile_updated": head.group(2) if head and head.group(2) else "",
        "name": _field(md, "Operation Name"),
        "status": _field(md, "Operation Status"),
        "status_effective": _field(md, "Status Effective Date"),
        "certifier": _field(md, "Certifier"),
        "anniversary": _field(md, "NOP Anniversary Date"),
        "acres": _field(md, "Total Certified Acres"),
        "business_types": _field(md, "Business Types/Services"),
        "scopes": {},
    }
    for scope, status, eff, products in re.findall(
            r"\|\s*\|\s*(CROPS|HANDLING|LIVESTOCK|WILD CROPS)\s*\|\s*([^|]*)\|\s*([^|]*)\|\s*([^|]*)\|", md):
        rec["scopes"][scope] = {"status": status.strip(), "effective": eff.strip(), "products": products.strip()}
    rec["found"] = bool(rec["nop_id"] and rec["status"])
    return rec


def fetch_profile(nop_id: str, api_key: str, retries: int = 2) -> dict:
    """Fetch one profile through Firecrawl (fresh, not cached) and parse it."""
    body = {"url": OID_PROFILE_URL.format(nop_id=nop_id), "formats": ["markdown"],
            "onlyMainContent": True, "waitFor": 3000, "maxAge": 0}
    last = ""
    for attempt in range(retries + 1):
        try:
            r = requests.post(FIRECRAWL_URL, json=body, timeout=120,
                              headers={"Authorization": f"Bearer {api_key}"})
            if r.ok:
                md = (r.json().get("data") or {}).get("markdown", "")
                rec = parse_profile(md)
                rec["nop_id"] = rec["nop_id"] or nop_id
                return rec
            last = f"HTTP {r.status_code}: {r.text[:200]}"
        except requests.RequestException as e:
            last = str(e)
        time.sleep(5 * (attempt + 1))
    return {"nop_id": nop_id, "found": False, "error": last}
