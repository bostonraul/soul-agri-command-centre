"""Merge the USDA NOP export and the CERES EU list (Uganda) into data/suppliers.json.

Inputs
  data/source/usda_nop_uganda.xlsx   Organic Integrity Database export, filtered to Uganda
  data/live/ceres_eu_uganda.json     written by sweep.py (falls back to data/source/ceres_eu_customer_list.xlsx)

Output
  data/suppliers.json                compact records the page reads
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd

from common import (CERES_LIVE, CERES_XLSX, DATA, EMAIL_CERES_XLSX, NOP_XLSX, clean, commodities,
                    load_json, norm_name, save_json)


def short_certifier(name: str) -> str:
    n = name.split(" (")[0]
    for a, b in [
        ("CERES CERtification of Environmental Standards GmbH", "CERES"),
        (" Certifications B.V.", ""), (" International Private Limited", ""),
        (" SAS", ""), (" S.A.", ""), (" GmbH", ""),
    ]:
        n = n.replace(a, b)
    return n.strip()


def load_eu_rows() -> list[dict]:
    live = load_json(CERES_LIVE)
    if live and live.get("rows"):
        return live["rows"]
    src = CERES_XLSX if CERES_XLSX.exists() else EMAIL_CERES_XLSX
    e = pd.read_excel(src, sheet_name=0)
    e = e[e["Country"].astype(str).str.strip() == "Uganda"]
    return [{
        "operator_no": clean(r["Operator No"]), "name": clean(r["Name"]), "town": clean(r["Town"]),
        "certificate_no": clean(r["Certificate No"]),
        "category": clean(r["Category of products covered by certificate"]),
        "status": clean(r["Status of certification"]),
        "valid_until": str(pd.to_datetime(r["Validity of certification"]).date()),
        "members": None if pd.isna(r["Number of members"]) else int(r["Number of members"]),
    } for _, r in e.iterrows()]


def source_eu_ops() -> set[str]:
    """Operators already in the emailed list; anything else is marked 'new'."""
    e = pd.read_excel(EMAIL_CERES_XLSX, sheet_name=0)
    return set(e[e["Country"].astype(str).str.strip() == "Uganda"]["Operator No"].astype(str))


def main() -> list[dict]:
    recs: dict[str, dict] = {}
    original_ops = source_eu_ops()
    for r in load_eu_rows():
        k = norm_name(r["name"])[:18]
        recs[k] = {
            "n": r["name"], "t": r.get("town", ""), "c": "CERES", "k": [], "r": [],
            "eu": [r["operator_no"], r["certificate_no"], r["category"], r["valid_until"], r.get("members")],
        }
        if r["operator_no"] not in original_ops:
            recs[k]["new"] = 1

    n = pd.read_excel(NOP_XLSX, sheet_name=0)
    n = n[n["Physical Address: Country"].astype(str).str.strip() == "Uganda"]
    for _, r in n.iterrows():
        name = clean(r["Operation Name"])
        prods = " | ".join(x for x in [
            clean(r.get("Certified Products Under CROPS Scope")),
            clean(r.get("Additional Certified Products Under CROPS Scope ")),
            clean(r.get("Certified Products Under WILD CROPS Scope")),
            clean(r.get("Certified Products Under HANDLING Scope")),
        ] if x)
        nop = [clean(r["Operation ID"]), clean(r["CROPS Scope Certification Status"]),
               clean(r["HANDLING Scope Certification Status"]), prods[:260],
               clean(r["NOP Anniversary Date"])[:10], clean(r["Data as of Date"])[:10]]
        k = norm_name(name)[:18]
        cert = short_certifier(clean(r["Certifier Name"]))
        grower = clean(r.get("Grower Group")) == "Yes"
        if k in recs and "nop" not in recs[k]:
            recs[k]["nop"] = nop
            recs[k]["gg"] = grower
        else:
            recs[k + "_" + nop[0]] = {"n": name, "t": clean(r["Physical Address: City"]), "c": cert,
                                      "k": [], "r": [], "nop": nop, "gg": grower}

    out = []
    for v in recs.values():
        blob = v["n"] + " " + (v["nop"][3] if v.get("nop") else "")
        v["k"] = commodities(blob)
        roles = []
        if v.get("gg") or (v.get("eu") and v["eu"][4]):
            roles.append("Grower group")
        if (v.get("eu") and "D" in v["eu"][2]) or (v.get("nop") and v["nop"][2] == "Certified"):
            roles.append("Handler/processor")
        if (v.get("nop") and v["nop"][1] == "Certified") or (v.get("eu") and "A" in v["eu"][2]):
            roles.append("Producer")
        v["r"] = roles
        v.pop("gg", None)
        out.append(v)
    save_json(DATA / "suppliers.json", out)
    print(f"suppliers.json: {len(out)} records "
          f"({sum(1 for x in out if x.get('eu'))} EU, {sum(1 for x in out if x.get('nop'))} NOP)")
    return out


if __name__ == "__main__":
    main()
