"""Rebuild data/partners.json from the highlighted rows in the NOP export.

The shortlist was made by hand in Excel: farmer groups filtered out, company
names highlighted (green), one row flagged orange. This script reads those
highlights so the shortlist stays reproducible; re-highlight in Excel and rerun.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import re

import openpyxl

from common import DATA, EMAIL_CERES_XLSX, EMAIL_NOP_XLSX, save_json


def main() -> list[dict]:
    ws = openpyxl.load_workbook(EMAIL_NOP_XLSX).active
    hdr = [c.value for c in ws[1]]
    name_col = hdr.index("Operation Name") + 1

    eu = openpyxl.load_workbook(EMAIL_CERES_XLSX).worksheets[0]
    eu_flagged = {
        str(eu.cell(r, 2).value).strip().lower()[:12]
        for r in range(2, eu.max_row + 1)
        if any(eu.cell(r, c).fill.fill_type == "solid" for c in range(1, 14))
    }

    out = []
    for r in range(2, ws.max_row + 1):
        fill = ws.cell(r, name_col).fill
        if not fill.fill_type:
            continue
        d = dict(zip(hdr, [c.value for c in ws[r]]))
        prods = d.get("Certified Products Under HANDLING Scope") or d.get("Certified Products Under CROPS Scope") or ""
        p = str(prods).lower()
        name = str(d["Operation Name"]).strip()
        if re.search(r"sesame|chia|soy", p) and "cocoa mass" not in p:
            tag = "seed"
        elif "cotton" in p or "ginning" in name.lower():
            tag = "cotton"
        else:
            tag = "buyer"
        certifier = str(d["Certifier Name"]).split(" (")[0]
        for a, b in [("CERES CERtification of Environmental Standards GmbH", "CERES"),
                     (" Certifications B.V.", ""), (" International Private Limited", ""),
                     (" SAS", ""), (" GmbH", "")]:
            certifier = certifier.replace(a, b)
        out.append({
            "n": name, "id": str(d["Operation ID"]), "c": certifier.strip(),
            "t": d.get("Physical Address: City") or "", "p": re.sub(r"\s+", " ", str(prods))[:200],
            "a": d.get("Total Certified Acres") or 0, "e": d.get("Email") or "", "tag": tag,
            "or": fill.fgColor.type == "rgb" and fill.fgColor.rgb == "FFFFC000",
            "eu": name.lower()[:12] in eu_flagged,
            "cr": d.get("CROPS Scope Certification Status") == "Certified",
            "hd": d.get("HANDLING Scope Certification Status") == "Certified",
        })
    save_json(DATA / "partners.json", out)
    print(f"partners.json: {len(out)} companies, {sum(o['eu'] for o in out)} also flagged on the EU list")
    return out


if __name__ == "__main__":
    main()
