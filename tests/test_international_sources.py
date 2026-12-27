import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from scripts.international_sources import GLOBAL_SOURCES, allowed_article, parse_public_list
from scripts.additional_sources import (
    EmptySourceError, collect_additional, failure_code,
)

class MITPublicSourcesTests(unittest.TestCase):
    def test_bulletin_date_url_and_dedup(self):
        spec = next(s for s in GLOBAL_SOURCES if s["kind"]=="hst")
        html = """
        <a href="/news-events/twihst/volume-28-number-10">November 20, 2026 - Volume 28, Number 10</a>
        <a href="/news-events/twihst/volume-28-number-9">November 13, 2026 - Volume 28, Number 9</a>
        <a href="/news-events/twihst/volume-28-number-10">November 20, 2026 - Volume 28, Number 10</a>
        <a href="https://notmit.edu/news-events/twihst/volume-28-number-11">November 21, 2026 - Volume 28, Number 11</a>
        """
        rows = parse_public_list(html, spec)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["published_at"], "2026-11-20")
        self.assertEqual(rows[0]["school"], "MIT")
        self.assertEqual(rows[0]["timezone"], "America/New_York")
        self.assertEqual(rows[0]["date_events"], [])
        self.assertEqual(rows[0]["content"], "")

    def test_funding_reference_not_open_deadline(self):
        spec = next(s for s in GLOBAL_SOURCES if s["kind"]=="oge")
        rows = parse_public_list("""
        <a href="/fellowships/nsf/">NSF Graduate Research Fellowship Program</a>
        <a href="/fellowships/hugh-hampton-young-fellowship/">Hugh Hampton Young Fellowship</a>
        <a href="/fellowships/external-fellowship-intake-form/">External fellowship intake form</a>
        """,spec)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(x["published_at"] is None and x["topics"]==["scholarships"] and not x["date_events"] for x in rows))
        self.assertFalse(allowed_article("https://oge.mit.edu.evil.example/fellowships/nsf/", spec))
        self.assertFalse(allowed_article("https://oge.mit.edu/fellowships/nsf/?private=1",spec))

    def test_global_source_failure_preserves_valid_prior(self):
        spec = next(s for s in GLOBAL_SOURCES if s["kind"]=="hst")
        rows = parse_public_list('<a href="/news-events/twihst/volume-28-number-10">November 20, 2026 - Volume 28, Number 10</a>',spec)
        with patch("scripts.additional_sources.fetch_public_html",side_effect=TimeoutError("offline")):
            records,sources,errors = collect_additional({"notices":rows, "sources":[]})
        self.assertTrue(any(x["stale"] and x["source_id"]==spec["id"] for x in records))
        self.assertEqual(next(x["status"] for x in sources if x["id"]==spec["id"]),"error")

class OptionalSourceFailureContractTests(unittest.TestCase):
    def setUp(self):
        self.oge = next(s for s in GLOBAL_SOURCES if s["id"] == "mit-oge-funding")
        self.hst = next(s for s in GLOBAL_SOURCES if s["id"] == "mit-hst-bulletin")
        self.sigs = next(s for s in GLOBAL_SOURCES if s["id"] == "tsinghua-sigs-admissions")
        self.oge_html = (
            '<a href="/fellowships/nsf/">NSF Graduate Research Fellowship Program</a>'
            '<a href="/fellowships/hugh-hampton-young-fellowship/">Hugh Hampton Young Fellowship</a>')
        self.hst_html = '<a href="/news-events/twihst/volume-28-number-10">November 20, 2026 - Volume 28, Number 10</a>'
        self.sigs_html = '<li><a href="/2026/0813/c7770a292544/page.htm">清华大学深圳国际研究生院2027年博士招生综合考核办法</a><span>2026-08-14</span></li>'

    def test_all_global_sources_are_explicitly_optional(self):
        for spec in GLOBAL_SOURCES:
            self.assertIs(spec.get("critical"), False, spec["id"])

    def test_oge_403_preserves_last_success_and_reports_stable_reason(self):
        prior_rows = parse_public_list(self.oge_html, self.oge)
        previous = {"notices": prior_rows, "sources": []}
        denied = HTTPError(self.oge["url"], 403, "Forbidden", {}, None)

        def fetch(url):
            if url == self.oge["url"]:
                raise denied
            if url == self.hst["url"]:
                return self.hst_html
            if url == self.sigs["url"]:
                return self.sigs_html
            raise AssertionError("unexpected URL")

        with patch("scripts.additional_sources.QUERIES", list(GLOBAL_SOURCES)), \
             patch("scripts.additional_sources.fetch_public_html", side_effect=fetch):
            notices, sources, errors = collect_additional(previous)
        oge = next(s for s in sources if s["id"] == "mit-oge-funding")
        self.assertEqual(oge["status"], "error")
        self.assertIs(oge["critical"], False)
        self.assertEqual(oge["last_error_code"], "http_403")
        self.assertEqual(oge["count"], 2)
        self.assertNotIn("oge.mit.edu", oge["last_error_code"])
        cached = [n for n in notices if n["source_id"] == "mit-oge-funding"]
        self.assertEqual(len(cached), 2)
        self.assertTrue(all(n.get("stale") is True for n in cached))
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith("mit-oge-funding: HTTPError"))
        others = {s["id"]: s for s in sources if s["id"] != "mit-oge-funding"}
        self.assertEqual(others["mit-hst-bulletin"]["status"], "partial")
        self.assertEqual(others["tsinghua-sigs-admissions"]["status"], "partial")

        # Recovery clears stale flags and the per-source failure code.
        def fetch_ok(url):
            if url == self.oge["url"]:
                return self.oge_html
            if url == self.hst["url"]:
                return self.hst_html
            if url == self.sigs["url"]:
                return self.sigs_html
            raise AssertionError("unexpected URL")

        with patch("scripts.additional_sources.QUERIES", list(GLOBAL_SOURCES)), \
             patch("scripts.additional_sources.fetch_public_html", side_effect=fetch_ok):
            recovered, sources2, errors2 = collect_additional({"notices": notices, "sources": sources})
        oge2 = next(s for s in sources2 if s["id"] == "mit-oge-funding")
        self.assertEqual(oge2["status"], "partial")
        self.assertNotIn("last_error_code", oge2)
        self.assertEqual(oge2["last_success_at"], oge2["last_checked_at"])
        self.assertEqual(errors2, [])
        live = [n for n in recovered if n["source_id"] == "mit-oge-funding"]
        self.assertFalse(any(n.get("stale") for n in live))

    def test_failure_codes_are_stable_allowlisted_tokens(self):
        self.assertEqual(failure_code(HTTPError("https://x.example/", 403, "Forbidden", {}, None)), "http_403")
        self.assertEqual(failure_code(TimeoutError("slow")), "timeout")
        self.assertEqual(failure_code(URLError(TimeoutError("slow"))), "timeout")
        self.assertEqual(failure_code(URLError("dns down")), "network_error")
        self.assertEqual(failure_code(EmptySourceError("no rows")), "empty_source")
        self.assertEqual(failure_code(ValueError("bad html")), "invalid_response")
        self.assertEqual(failure_code(RuntimeError("secret detail")), "unknown_error")


class TsinghuaPublicSourcesTests(unittest.TestCase):
    def test_sigs_visible_date_and_distinct_rows(self):
        spec=next(s for s in GLOBAL_SOURCES if s["kind"]=="sigs")
        rows=parse_public_list("""
        <ul><li><a href="/2026/0813/c7770a292544/page.htm">清华大学深圳国际研究生院2027年博士招生综合考核办法</a><span>2026-08-14</span></li>
        <li><a href="/2026/1109/c7770a294243/page.htm">清华大学深圳国际研究生院研究生报名事宜</a></li>
        <li><a href="https://evil.example/2026/1109/c7770a294243/page.htm">伪造清华招生通知</a></li>
        <li><a href="/2026/1109/c9999a294243/page.htm">未批准栏目招生通知</a></li></ul>
        """,spec)
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]["published_at"],"2026-08-14")
        self.assertFalse(rows[0]["date_inferred"])
        self.assertEqual(rows[1]["published_at"],"2026-11-09")
        self.assertTrue(rows[1]["date_inferred"])
        self.assertTrue(all(x["school"]=="清华大学" and x["topics"]==["admissions"] and not x["date_events"] for x in rows))

if __name__=="__main__":
    unittest.main()
