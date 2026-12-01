"""Run with:  python -m unittest discover -s tests"""
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from oid import parse_profile  # noqa: E402
from sweep import diff_eu, expiring  # noqa: E402
from common import commodities, parse_date  # noqa: E402


class OidParser(unittest.TestCase):
    def setUp(self):
        self.rec = parse_profile((ROOT / "tests/fixtures/oid_profile_4080209955.md").read_text())

    def test_core_fields(self):
        r = self.rec
        self.assertTrue(r["found"])
        self.assertEqual(r["nop_id"], "4080209955")
        self.assertEqual(r["profile_updated"], "03/03/2026")
        self.assertEqual(r["name"], "ASWA I UNITED SESAME FARMERS' ASSOCIATION")
        self.assertEqual(r["status"], "Certified")
        self.assertEqual(r["anniversary"], "11/30/2026")
        self.assertEqual(r["acres"], "845.10")
        self.assertIn("CERES", r["certifier"])

    def test_scopes(self):
        s = self.rec["scopes"]
        self.assertEqual(s["CROPS"]["status"], "Certified")
        self.assertEqual(s["CROPS"]["products"], "Other: Sesame (Sesame)")
        self.assertEqual(s["HANDLING"]["status"], "--")

    def test_empty_page(self):
        self.assertFalse(parse_profile("")["found"])


class OidFetch(unittest.TestCase):
    def test_fetch_uses_firecrawl_markdown(self):
        import oid
        md = (ROOT / "tests/fixtures/oid_profile_4080209955.md").read_text()

        class Resp:
            ok = True
            status_code = 200
            def json(self):
                return {"success": True, "data": {"markdown": md}}

        calls = []
        orig = oid.requests.post
        oid.requests.post = lambda url, **kw: calls.append((url, kw)) or Resp()
        try:
            rec = oid.fetch_profile("4080209955", "test-key")
        finally:
            oid.requests.post = orig
        self.assertTrue(rec["found"])
        self.assertEqual(calls[0][1]["json"]["maxAge"], 0)
        self.assertIn("nopid=4080209955", calls[0][1]["json"]["url"])
        self.assertEqual(calls[0][1]["headers"]["Authorization"], "Bearer test-key")


class EuList(unittest.TestCase):
    prev = [{"operator_no": "A", "name": "Alpha", "certificate_no": "1", "category": "A", "status": "Certified", "valid_until": "2026-12-31"},
            {"operator_no": "B", "name": "Beta", "certificate_no": "2", "category": "D", "status": "Certified", "valid_until": "2027-06-30"}]
    new = [{"operator_no": "A", "name": "Alpha", "certificate_no": "1b", "category": "A", "status": "Certified", "valid_until": "2027-12-31"},
           {"operator_no": "C", "name": "Gamma", "certificate_no": "3", "category": "A", "status": "Certified", "valid_until": "2026-12-10"}]

    def test_diff(self):
        d = diff_eu(self.prev, self.new)
        self.assertEqual([r["operator_no"] for r in d["new"]], ["C"])
        self.assertEqual([r["operator_no"] for r in d["dropped"]], ["B"])
        self.assertEqual(d["changed"][0]["changes"]["valid_until"], ["2026-12-31", "2027-12-31"])

    def test_expiring(self):
        lapsed, soon = expiring(self.prev + self.new, date(2027, 1, 5))
        self.assertEqual({r["operator_no"] for r, _ in lapsed}, {"A", "C"})
        self.assertEqual(soon, [])
        lapsed, soon = expiring(self.new, date(2026, 11, 27))
        self.assertEqual([(r["operator_no"], d) for r, d in soon], [("C", 13)])


class Helpers(unittest.TestCase):
    def test_dates(self):
        self.assertEqual(parse_date("11/30/2026"), date(2026, 11, 30))
        self.assertEqual(parse_date("2026-11-30 00:00:00"), date(2026, 11, 30))
        self.assertIsNone(parse_date("N/A"))

    def test_commodities(self):
        self.assertEqual(commodities("Other: Chia Seed, Sesame, Soybean"), ["sesame", "chia", "soybean"])
        self.assertNotIn("beans", commodities("Coffee, Robusta - green beans"))


class UsdaDownloadBot(unittest.TestCase):
    """Drives the headless browser through a local copy of the search page's structure."""

    def test_export_flow(self):
        try:
            import playwright  # noqa: F401
        except ImportError:
            self.skipTest("playwright not installed")
        import shutil
        import tempfile
        import common
        import download_sources as ds
        tmp = Path(tempfile.mkdtemp())
        orig = ds.NOP_XLSX
        ds.NOP_XLSX = tmp / "usda_nop_uganda.xlsx"
        try:
            info = ds.download_usda(url=(ROOT / "tests/fixtures/oid_search_mock.html").as_uri(), timeout_ms=20_000)
        except Exception as e:
            if "Executable doesn't exist" in str(e):
                self.skipTest("chromium not installed (run: playwright install chromium)")
            raise
        finally:
            ds.NOP_XLSX = orig
        self.assertGreater(info["uganda_rows"], 100)
        self.assertTrue((tmp / "usda_nop_uganda.xlsx").exists())
        shutil.rmtree(tmp)


class Build(unittest.TestCase):
    def test_build_has_no_placeholders(self):
        import build
        html = build.main()
        for p in ("__SUPPLIERS__", "__PARTNERS__", "__MAAIF__", "__NURS__", "__SWEEP__"):
            self.assertNotIn(p, html)
        self.assertTrue(html.startswith("<!DOCTYPE html>"))


if __name__ == "__main__":
    unittest.main()
