# Soul Agri supplier compliance

A compliance desk for Soul Agri's certified-organic, regenerative farms in Uganda. Inspections are by CERES, under the EU organic regulation (2018/848) and USDA NOP.

For anything Soul Agri buys (seed, seedlings, soil inputs, crop protection, packaging, services), it shows:

- the value chain the purchase sits in, and the exact document to ask each link for
- the EU, USDA NOP and Ugandan rules, and the regenerative angle
- Ugandan operators that already hold a certificate for it, with a status badge and a link to the live record
- which input products are permitted and registered in Uganda
- how each link can break, and the fix: *fixable with documents*, *contain the damage* or *prevent only*
- an onboarding pack, a risk register, a source map and a review rhythm

A scheduled GitHub Action re-checks the sources every week and every month. It reports what changed and opens an issue when QA needs to act.

> Rules are summarised for orientation, not legal advice. Confirm interpretations with CERES in writing. Borderline cases include certified grain used as planting seed, and non-organic planting material.

## Quick start

```bash
pip install -r requirements.txt
python -m playwright install chromium   # only needed for the USDA download bot
cd scripts
python download_sources.py    # fetch the latest CERES list and USDA Uganda export
python prepare_suppliers.py   # merge USDA export + CERES EU list -> data/suppliers.json
python extract_partners.py    # rebuild the commercial-partner shortlist from Excel highlights
python build.py               # -> docs/index.html (one self-contained page)
cd .. && python -m unittest discover -s tests
```

Open `docs/index.html` in a browser. It makes no network calls at runtime.

## Publish

1. Push to GitHub (branch `main`).
2. **Settings → Pages → Deploy from branch → `main` / `docs`**. The page is then at `https://<org>.github.io/<repo>/`.
   **Before you do this:** for a private repository, GitHub Pages needs a paid plan, and the published page is public unless your plan supports private Pages. The page contains supplier names and published business emails taken from public registers. Decide whether it should be public.
3. **Settings → Secrets and variables → Actions → New repository secret:** `FIRECRAWL_API_KEY`. The USDA profile pages are rendered by JavaScript, and Firecrawl reads them. Without the key, those checks are reported as *skipped*, never as passed.
4. Optional: create an issue label `compliance` so sweep issues are tagged.

## Review rhythm

| When | What | How |
|---|---|---|
| Every order and delivery | Live check of that supplier | Manual, using the onboarding pack in the app |
| **Weekly (Mon 08:00 IST)** | Register suppliers: USDA status, overdue annual updates, EU certificates ending within 60 days | **Automated**: `sweep.py --mode weekly` |
| **Monthly (1st)** | **Download both spreadsheets the way Sripad did**: CERES's EU list (direct file) and the USDA Uganda export (a headless browser clicks Country = Uganda › Search › Export to Excel). Then diff new, dropped and changed operators, and re-check every NOP ID | **Automated**: `download_sources.py` + `sweep.py --mode monthly` |
| If a download fails | The last good file is kept, the failure is reported as a HIGH action, and QA downloads that file by hand that month | Fallback |
| Monthly | Input databases: [CERES](https://www.ceres-cert.de/en/service/inputs-for-organic-production) and [Ecocert](https://www.inputs.bio) (filter Uganda, Kenya) | Manual; listed in each monthly report |
| Quarterly | Decide which new entrants to onboard; supplier performance | QA + Procurement |
| 3 months before planting | Organic seed/seedling search, logged for derogations | Agronomy |
| Dec–Jan | Expiry wave: many EU certificates end 31 Dec | QA |
| Yearly, before CERES audit | Re-approve every supplier; review the source list | QA, CXO sign-off |

Each sweep writes `reports/sweep-<date>-<mode>.md` and `data/live/sweep_summary.json`, then rebuilds the page. The page shows the last sweep's date and its top actions.

## The approved-supplier register

`data/register/approved_suppliers.csv` is the list the weekly sweep watches. Edit it in Excel or on GitHub.

| column | meaning |
|---|---|
| `status` | `candidate`, `approved`, `suspended` or `dropped` |
| `route` | `seed`, `planting`, `input` or `service` |
| `nop_id` | USDA NOP ID, which triggers the weekly USDA check |
| `eu_operator_no`, `eu_certificate_no` | CERES operator no. (`CE-…`) and certificate no. (`UG-BIO-140.800-…`), which trigger the EU expiry and number-change checks |
| `approved_by`, `approved_on`, `next_review` | QA sign-off. Procurement must not approve its own supplier. |

It is seeded with the 8 candidates from the live checks of 26–27 Nov 2026. None is approved yet.

## Repository layout

```
src/template.html                 the page: rules, chains, risks, documents, onboarding pack (edit here)
docs/index.html                   built page (GitHub Pages)
data/source/email-2026-11-26/     the two files exactly as emailed, with Sripad's highlights (never overwritten)
data/source/*.xlsx                latest bot downloads (USDA Uganda export, CERES EU list), replaced monthly
data/live/                        snapshots written by the sweep (CERES EU Uganda, USDA statuses, NOP IDs, last summary)
data/register/approved_suppliers.csv
data/suppliers.json               merged operators (generated)
data/partners.json                commercial-partner shortlist (generated from Excel highlights)
data/maaif_organic_compatible.json   MAAIF-registered inputs that could be organic-compatible
data/nurseries.json               UCDA/MAAIF coffee nursery directory summary
scripts/                          download_sources (bot), prepare_suppliers, extract_partners, build, sweep, oid (USDA profile parser)
tests/                            parser, diff, expiry and build tests
reports/                          sweep reports
```

## Sources and what they can and can't do

| Source | Covers | Status |
|---|---|---|
| USDA Organic Integrity Database | All NOP-certified operations, every certifier | 176 Ugandan operations; profiles re-checked weekly/monthly |
| CERES EU operator list | CERES's own EU clients only | 61 Ugandan operators; re-downloaded monthly |
| TRACES (EU) | EU certificates and COIs | A bulk search for Uganda returned 0 on 27 Nov 2026, although CERES lists 61 live EU certificates. Use it per certificate number. |
| Control Union / Ecocert certificate search | Their own clients | Check per supplier |
| CERES input database | Inputs CERES evaluated | 5 Ugandan products (Vermipro Ltd.) |
| Ecocert input database | 11,000+ inputs | 0 Ugandan suppliers, 29 Kenyan |
| bio.inspecta input list | Third-country inputs | 15 products, none East African |
| MAAIF chemicals register | Legal registration in Uganda, **not** organic approval | 49 organic-compatible candidates from the Dec 2022 register (latest online). One contains carbosulfan, which is prohibited. |
| UCDA/MAAIF coffee & cocoa directory (2022) | Registered nurseries (not organic) | 127 coffee nursery listings, 3 tissue-culture producers |
| UgoCert | East African and Uganda organic standards, PGS, ICS | Local discovery only; not valid for EU/NOP export chains |

**Principle:** lists are for finding suppliers; official databases are for checking them. A supplier from any channel enters through the onboarding pack and is checked in the database for its standard.

## Known limits

- **USDA download bot:** the Organic Integrity Database has no public download link, so the bot uses the page's own Export button. It is tested against a local copy of the page's structure (`tests/fixtures/oid_search_mock.html`). If USDA changes the page, the download fails loudly, the last good file is kept, and the selectors in `download_sources.py` need updating.
- **Crop tags** (sesame, coffee…) come from operation names and certified products, so a few may be missed or over-matched. The live record is the authority.
- **TRACES** is checked per certificate, not as a list (see above).
- **Risk scores** are starting estimates; QA should calibrate them against Soul Agri's own history.
- **Not yet built (parked):** derogation register, input-use log, field and plot register with maps (also needed for EUDR), harvest/yield check, mass balance, lot tracer, non-conformity log. See *Scope of work* in the app.

## Data provenance

All operator and input data comes from public registers: USDA AMS, CERES, Ecocert, bio.inspecta, MAAIF, UCDA and UgoCert. Each file records its source URL and retrieval date where available. The two original spreadsheets are kept unchanged in `data/source/`.
