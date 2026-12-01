"""Shared paths and helpers for the Soul Agri supplier compliance tools."""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SOURCE = DATA / "source"
LIVE = DATA / "live"
REGISTER = DATA / "register"
REPORTS = ROOT / "reports"
DOCS = ROOT / "docs"
SRC = ROOT / "src"

# Downloaded monthly by scripts/download_sources.py (overwritten each time).
NOP_XLSX = SOURCE / "usda_nop_uganda.xlsx"
CERES_XLSX = SOURCE / "ceres_eu_customer_list.xlsx"
# The files as sent in the email of 26 Nov 2026, with Sripad's highlights. Never overwritten.
EMAIL = SOURCE / "email-2026-11-26"
EMAIL_NOP_XLSX = EMAIL / "Uganda USDA NOP list of entities.xlsx"
EMAIL_CERES_XLSX = EMAIL / "EUCustomerList.xlsx"
DOWNLOAD_STATUS = LIVE / "download_status.json"
CERES_LIVE = LIVE / "ceres_eu_uganda.json"
OID_STATUS = LIVE / "oid_status.json"
SWEEP_SUMMARY = LIVE / "sweep_summary.json"
APPROVED_CSV = REGISTER / "approved_suppliers.csv"

CERES_EU_URL = "https://www.ceres-cert.de/docs/transfer/EUCustomerList.xlsx"
OID_SEARCH_URL = "https://organic.ams.usda.gov/integrity/Search"
OID_PROFILE_URL = "https://organic.ams.usda.gov/integrity/CP/OPP?nopid={nop_id}"

# Commodity tags read from operation names and certified products.
COMMODITY_PATTERNS = {
    "coffee": r"coffee|arabica|robusta",
    "cocoa": r"coco|cacao",
    "sesame": r"sesame|simsim",
    "chia": r"chia",
    "soybean": r"soy",
    "sunflower": r"sunflower",
    "beans": r"black bean|kidney|common bean|cowpea|pulse|mung|lablab|other: beans|\bbeans \(",
    "maize": r"maize|corn",
    "cotton": r"cotton",
    "vanilla": r"vanilla",
    "fruit": r"pineapple|mango|jackfruit|banana|papaya|passion|avocado|fruit",
    "spices_herbs": r"ginger|lemongrass|rosemary|cardamom|cinnamon|moringa|chilli|pepper|turmeric|herb",
    "shea": r"shea",
}


def clean(v) -> str:
    """Excel cell to trimmed text; NaN/None become ''."""
    if v is None:
        return ""
    s = str(v).strip()
    return "" if s.lower() in ("nan", "nat", "none") else s


def norm_name(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def commodities(text: str) -> list[str]:
    t = text.lower()
    return [k for k, p in COMMODITY_PATTERNS.items() if re.search(p, t)]


def parse_date(s) -> date | None:
    """Accept ISO, US (MM/DD/YYYY) and Excel datetimes."""
    if s is None or s == "":
        return None
    if isinstance(s, datetime):
        return s.date()
    if isinstance(s, date):
        return s
    s = str(s).strip()[:10]
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def load_json(path: Path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
