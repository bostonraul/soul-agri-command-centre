"""Scheduled compliance sweep: re-check sources, compare with last time, report.

    python scripts/sweep.py --mode weekly    # approved/candidate suppliers only
    python scripts/sweep.py --mode monthly   # + full CERES EU list, all NOP IDs, new entrants

What it checks
  * CERES EU list (Uganda): new, dropped and changed operators; certificates
    lapsed or ending within 60 days                                 [monthly]
  * USDA Organic Integrity Database, one profile per NOP ID (via Firecrawl):
    status changes, overdue annual updates                    [weekly/monthly]
  * USDA export dropped into data/source/: new and dropped NOP IDs   [monthly]
  * Register rows: every supplier in data/register/approved_suppliers.csv

Writes reports/sweep-<date>.md, data/live/sweep_summary.json and refreshed
data/live/*.json snapshots. Needs FIRECRAWL_API_KEY for the USDA checks;
without it those checks are listed as skipped, not silently passed.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import argparse
import csv
import io
import os
from datetime import date

import pandas as pd
import requests

from common import (APPROVED_CSV, CERES_EU_URL, CERES_LIVE, CERES_XLSX, DOWNLOAD_STATUS, LIVE, NOP_XLSX, OID_STATUS,
                    REPORTS, SWEEP_SUMMARY, clean, load_json, parse_date, save_json)

EXPIRY_WINDOW = 60
NOP_IDS_SNAPSHOT = LIVE / "nop_ids.json"


def read_register() -> list[dict]:
    if not APPROVED_CSV.exists():
        return []
    with APPROVED_CSV.open(newline="", encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if r.get("supplier")]


def fetch_ceres_eu(today: date) -> list[dict]:
    """Use today's download from download_sources.py if there is one, else fetch."""
    st = (load_json(DOWNLOAD_STATUS, {}) or {}).get("ceres", {})
    if st.get("ok") and str(st.get("at", ""))[:10] == str(today) and CERES_XLSX.exists():
        content = CERES_XLSX.read_bytes()
    else:
        r = requests.get(CERES_EU_URL, timeout=120)
        r.raise_for_status()
        content = r.content
    df = pd.read_excel(io.BytesIO(content), sheet_name=0)
    df = df[df["Country"].astype(str).str.strip() == "Uganda"]
    return [{
        "operator_no": clean(x["Operator No"]), "name": clean(x["Name"]), "town": clean(x["Town"]),
        "certificate_no": clean(x["Certificate No"]),
        "category": clean(x["Category of products covered by certificate"]),
        "status": clean(x["Status of certification"]),
        "valid_until": str(pd.to_datetime(x["Validity of certification"]).date()),
        "members": None if pd.isna(x["Number of members"]) else int(x["Number of members"]),
    } for _, x in df.iterrows()]


def diff_eu(prev: list[dict], new: list[dict]) -> dict:
    p = {r["operator_no"]: r for r in prev}
    n = {r["operator_no"]: r for r in new}
    changed = []
    for op in p.keys() & n.keys():
        fields = [f for f in ("certificate_no", "category", "status", "valid_until") if p[op].get(f) != n[op].get(f)]
        if fields:
            changed.append({"op": op, "name": n[op]["name"],
                            "changes": {f: [p[op].get(f), n[op].get(f)] for f in fields}})
    return {"new": [n[k] for k in sorted(n.keys() - p.keys())],
            "dropped": [p[k] for k in sorted(p.keys() - n.keys())],
            "changed": changed}


def expiring(rows: list[dict], today: date) -> tuple[list, list]:
    lapsed, soon = [], []
    for r in rows:
        d = parse_date(r.get("valid_until"))
        if not d:
            continue
        days = (d - today).days
        if days < 0:
            lapsed.append((r, days))
        elif days <= EXPIRY_WINDOW:
            soon.append((r, days))
    return lapsed, sorted(soon, key=lambda x: x[1])


def nop_ids_in_export() -> set[str]:
    if not NOP_XLSX.exists():
        return set()
    df = pd.read_excel(NOP_XLSX, sheet_name=0)
    df = df[df["Physical Address: Country"].astype(str).str.strip() == "Uganda"]
    return {clean(x) for x in df["Operation ID"] if clean(x)}


def run(mode: str, offline: bool, today: date) -> dict:
    actions: list[dict] = []
    notes: list[str] = []
    sections: list[str] = []
    register = read_register()

    def act(level: str, text: str):
        actions.append({"level": level, "text": text})

    # 0. Source downloads (download_sources.py)
    if mode == "monthly":
        for name, st in (load_json(DOWNLOAD_STATUS, {}) or {}).items():
            if not st.get("ok") and str(st.get("at", ""))[:10] == str(today):
                act("high", f"{name.upper()} download failed ({st.get('error', '')[:120]}); last good file from {st.get('last_ok') or 'the email'}. Download it by hand this month.")
            elif st.get("ok") and str(st.get("at", ""))[:10] == str(today):
                notes.append(f"{name.upper()} file downloaded automatically: {st.get('uganda_rows')} Ugandan rows.")

    # 1. CERES EU list
    prev_live = load_json(CERES_LIVE, {"rows": []})
    eu_rows = prev_live["rows"]
    if mode == "monthly" and not offline:
        try:
            new_rows = fetch_ceres_eu(today)
            d = diff_eu(eu_rows, new_rows)
            save_json(CERES_LIVE, {"source": CERES_EU_URL, "retrieved": str(today), "country": "Uganda", "rows": new_rows})
            lines = [f"Live list: {len(new_rows)} Ugandan operators (previously {len(eu_rows)})."]
            for r in d["new"]:
                lines.append(f"- NEW: {r['name']} ({r['operator_no']}), category {r['category']}, valid to {r['valid_until']}")
                act("info", f"New on CERES EU list: {r['name']}")
            for r in d["dropped"]:
                lines.append(f"- DROPPED: {r['name']} ({r['operator_no']})")
                act("high", f"Dropped from CERES EU list: {r['name']}")
            for c in d["changed"]:
                lines.append(f"- CHANGED: {c['name']}: " + "; ".join(f"{k} {v[0]} → {v[1]}" for k, v in c["changes"].items()))
            sections.append("## CERES EU list (Uganda)\n" + "\n".join(lines))
            eu_rows = new_rows
        except Exception as e:  # network or format change: report, don't hide
            notes.append(f"CERES EU list download failed: {e}")
            act("high", "CERES EU list could not be downloaded: check manually")
    lapsed, soon = expiring(eu_rows, today)
    if soon or lapsed:
        lines = [f"- {r['name']}: {'LAPSED' if days < 0 else f'ends in {days} days'} ({r['valid_until']}), {r['certificate_no']}"
                 for r, days in lapsed + soon]
        sections.append(f"## EU certificates lapsed or ending within {EXPIRY_WINDOW} days\n" + "\n".join(lines))

    # 2. Register checks against the EU list
    eu_by_op = {r["operator_no"]: r for r in eu_rows}
    reg_lines = []
    for s in register:
        op = s.get("eu_operator_no", "").strip()
        if not op:
            continue
        r = eu_by_op.get(op)
        if not r:
            reg_lines.append(f"- {s['supplier']}: {op} not on the CERES EU list; check TRACES by certificate number")
            act("high", f"{s['supplier']}: EU certificate not found on CERES list")
            continue
        d = parse_date(r["valid_until"])
        days = (d - today).days if d else None
        if days is not None and days < 0:
            reg_lines.append(f"- {s['supplier']}: EU certificate LAPSED {r['valid_until']}")
            act("high", f"{s['supplier']}: EU certificate lapsed; stop organic purchases")
        elif days is not None and days <= EXPIRY_WINDOW:
            reg_lines.append(f"- {s['supplier']}: EU certificate ends in {days} days; request renewal")
            act("medium", f"{s['supplier']}: EU certificate ends in {days} days")
        if r.get("certificate_no") and s.get("eu_certificate_no") and r["certificate_no"] != s["eu_certificate_no"]:
            reg_lines.append(f"- {s['supplier']}: certificate number changed to {r['certificate_no']}; update the register")
            act("info", f"{s['supplier']}: new EU certificate number {r['certificate_no']}")

    # 3. USDA Organic Integrity Database profiles
    key = os.environ.get("FIRECRAWL_API_KEY", "")
    ids = [s["nop_id"].strip() for s in register if s.get("nop_id", "").strip()]
    if mode == "monthly":
        sup = load_json(LIVE.parent / "suppliers.json", []) or []
        ids += [x["nop"][0] for x in sup if x.get("nop") and x["nop"][0]]
    ids = list(dict.fromkeys(ids))
    prev_oid = load_json(OID_STATUS, {})
    if offline or not key:
        notes.append(f"USDA profile checks skipped ({'offline' if offline else 'no FIRECRAWL_API_KEY'}): {len(ids)} NOP IDs not re-checked.")
        if not offline:
            act("medium", "USDA checks skipped: add the FIRECRAWL_API_KEY secret")
    else:
        from oid import fetch_profile
        cur = dict(prev_oid)
        reg_ids = {s["nop_id"].strip(): s["supplier"] for s in register if s.get("nop_id")}
        oid_lines = []
        for i in ids:
            rec = fetch_profile(i, key)
            rec["checked"] = str(today)
            if not rec.get("found"):
                oid_lines.append(f"- {i}: profile not read ({rec.get('error', 'not found')})")
                if i in reg_ids:
                    act("medium", f"{reg_ids[i]}: USDA profile could not be read")
                continue
            old = prev_oid.get(i, {})
            if old.get("status") and old["status"] != rec["status"]:
                oid_lines.append(f"- {rec['name']} ({i}): status {old['status']} → {rec['status']}")
                act("high" if rec["status"] != "Certified" else "info", f"{rec['name']}: NOP status now {rec['status']}")
            elif rec["status"] != "Certified":
                oid_lines.append(f"- {rec['name']} ({i}): status {rec['status']}")
                if i in reg_ids:
                    act("high", f"{reg_ids[i]}: NOP status {rec['status']}")
            ann = parse_date(rec.get("anniversary"))
            if ann and ann < today and i in reg_ids:
                oid_lines.append(f"- {reg_ids[i]} ({i}): annual update overdue since {rec['anniversary']}")
                act("medium", f"{reg_ids[i]}: NOP annual update overdue; request current certificate")
            cur[i] = rec
        save_json(OID_STATUS, cur)
        sections.append(f"## USDA Organic Integrity Database ({len(ids)} profiles)\n" + ("\n".join(oid_lines) or "No changes or issues."))

    # 4. New / dropped NOP operations in the latest export
    if mode == "monthly":
        now_ids = nop_ids_in_export()
        prev_ids = set(load_json(NOP_IDS_SNAPSHOT, []))
        if prev_ids and now_ids != prev_ids:
            added, gone = sorted(now_ids - prev_ids), sorted(prev_ids - now_ids)
            sections.append("## USDA export: operations added / removed\n" +
                            "\n".join([f"- ADDED {x}" for x in added] + [f"- REMOVED {x}" for x in gone]))
            for x in added:
                act("info", f"New NOP operation in Uganda: {x}")
        elif not prev_ids:
            notes.append("First run: NOP ID snapshot created; new entrants are reported from next month.")
        save_json(NOP_IDS_SNAPSHOT, sorted(now_ids))
        if not ((load_json(DOWNLOAD_STATUS, {}) or {}).get("usda", {}).get("ok")):
            notes.append("USDA export not downloaded automatically: export Uganda from the Organic Integrity "
                         "Database by hand into data/source/usda_nop_uganda.xlsx so new entrants are caught.")

    if reg_lines:
        sections.insert(0, "## Register suppliers needing action\n" + "\n".join(reg_lines))

    if mode == "monthly":
        sections.append("## Manual checks this month\n"
                        "- CERES input database, Country = Uganda: https://www.ceres-cert.de/en/service/inputs-for-organic-production\n"
                        "- Ecocert input database, Country = Uganda and Kenya: https://www.inputs.bio\n"
                        "- TRACES: confirm each register supplier's EU certificate by number\n"
                        "- MAAIF: ask each input supplier for a current registration certificate")

    order = {"high": 0, "medium": 1, "info": 2}
    actions.sort(key=lambda a: order.get(a["level"], 3))
    summary = {"date": str(today), "mode": mode + (" (offline)" if offline else ""), "actions": actions, "notes": notes,
               "eu_operators": len(eu_rows), "register_suppliers": len(register), "nop_ids_checked": 0 if (offline or not key) else len(ids)}
    REPORTS.mkdir(exist_ok=True)
    report = [f"# Compliance sweep, {today} ({mode}{', offline' if offline else ''})", "",
              f"**{len(actions)} actions** · {len(register)} register suppliers · {len(eu_rows)} CERES EU operators (Uganda)", ""]
    if actions:
        report += ["## Actions for QA"] + [f"- [{a['level'].upper()}] {a['text']}" for a in actions] + [""]
    report += [s + "\n" for s in sections]
    if notes:
        report += ["## Notes"] + [f"- {n}" for n in notes]
    path = REPORTS / f"sweep-{today}-{mode}.md"
    path.write_text("\n".join(report) + "\n", encoding="utf-8")
    save_json(SWEEP_SUMMARY, summary)
    print(f"{path.name}: {len(actions)} actions")
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=["weekly", "monthly"], default="weekly")
    ap.add_argument("--offline", action="store_true", help="no network: re-evaluate dates and the register only")
    ap.add_argument("--today", help="YYYY-MM-DD, for testing")
    a = ap.parse_args()
    run(a.mode, a.offline, parse_date(a.today) if a.today else date.today())


if __name__ == "__main__":
    main()
