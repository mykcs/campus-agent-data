import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from scripts.collect import main
from scripts.source_health import (
    append_receipt, assess_snapshot, freshness_assessment, freshness_issues,
    receipt, utc_now,
)


def example(count=10, status="ok", *, sid="zju-ai-admissions", checked="2026-11-20T06:00:00Z",
            last_success=None):
    source = {
        "id": sid, "status": status, "count": count,
        "last_checked_at": checked,
        "last_success_at": last_success or checked,
    }
    records = [{
        "id": f"item_{i:02d}", "source_id": sid,
        "title": f"公开招生通知 {i}", "url": f"https://ai.zju.edu.cn/2026/1101/c123a{i+5000}/page.htm"
    } for i in range(count)]
    return {
        "version": 2, "checked_at": checked,
        "sources": [source], "notices": records, "errors": []
    }


class SourceHealthTests(unittest.TestCase):
    def test_all_sources_healthy_with_explicit_partial_coverage(self):
        old = example()
        now = example(status="partial", checked="2026-11-20T08:00:00Z")
        health = assess_snapshot(now, old)
        self.assertEqual(health["status"], "healthy")
        self.assertEqual(health["issues"], [])

    def test_single_source_degraded_reaches_failure_gate(self):
        old = example()
        now = example(status="error", checked="2026-11-20T08:00:00Z",
                      last_success=old["sources"][0]["last_success_at"])
        now["errors"] = ["zju-ai-admissions: simulated timeout"]
        health = assess_snapshot(now, old)
        self.assertEqual(health["status"], "degraded")
        codes = {r["code"] for r in health["issues"]}
        self.assertIn("source_read_failed", codes)
        self.assertIn("collector_reported_errors", codes)

    def test_failure_cannot_advance_last_success(self):
        old = example()
        now = example(status="error", checked="2026-11-20T08:00:00Z")
        self.assertEqual(assess_snapshot(now, old)["status"], "failed")
        self.assertIn("failed_source_advanced_success_time",
                      [i["code"] for i in assess_snapshot(now, old)["issues"]])

    def test_abnormal_drop_fails_closed(self):
        before = example(15)
        after = example(4, checked="2026-11-20T08:00:00Z")
        health = assess_snapshot(after, before)
        self.assertEqual(health["status"], "failed")
        self.assertIn("suspicious_source_drop", [r["code"] for r in health["issues"]])

    def test_disappearing_source_is_fatal(self):
        before = example()
        after = example(10, sid="different-zju-source", checked="2026-11-20T08:00:00Z")
        health = assess_snapshot(after, before)
        self.assertEqual(health["status"], "failed")
        self.assertIn("source_disappeared", [r["code"] for r in health["issues"]])

    def test_duplicated_notice_fails(self):
        now = example(4)
        now["notices"][1]["id"] = now["notices"][0]["id"]
        self.assertEqual(assess_snapshot(now)["status"], "failed")

    def test_unattributed_notice_fails_closed(self):
        for source_id, code in ((None, "notice_source_missing"),
                                ("", "notice_source_missing"),
                                ("unregistered-source", "notice_source_unknown")):
            with self.subTest(source_id=source_id):
                snap = example()
                snap["notices"][0]["source_id"] = source_id
                health = assess_snapshot(snap)
                self.assertEqual(health["status"], "failed")
                self.assertIn(code, [issue["code"] for issue in health["issues"]])

    def test_success_without_valid_timestamp_fails_closed(self):
        for status in ("ok", "partial"):
            for timestamp in (None, "not-a-date"):
                with self.subTest(status=status, timestamp=timestamp):
                    snap = example(status=status)
                    snap["sources"][0]["last_success_at"] = timestamp
                    health = assess_snapshot(snap)
                    self.assertEqual(health["status"], "failed")
                    self.assertIn("source_success_time_missing",
                                  [issue["code"] for issue in health["issues"]])

    def test_previous_notice_ids_can_be_deduplicated_across_sources(self):
        old = example()
        now = example(status="partial", checked="2026-11-20T08:00:00Z")
        now["sources"][0]["count"] = 15  # discovered URL count before URL merge
        self.assertEqual(assess_snapshot(now, old)["status"], "healthy")

    def test_health_receipts_idempotent_and_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "health-checks.json"
            first = receipt("healthy", current=example(), issues=[],
                            attempted_at="2026-11-20T06:00:00Z")
            append_receipt(path, first)
            append_receipt(path, first)
            self.assertEqual(len(json.loads(path.read_text())["checks"]), 1)
            for i in range(140):
                append_receipt(path, receipt(
                    "healthy", current=example(), issues=[],
                    attempted_at=(datetime(2026, 11, 20, tzinfo=timezone.utc)
                                  + timedelta(seconds=i)).isoformat().replace("+00:00", "Z")
                ))
            entries = json.loads(path.read_text())["checks"]
            self.assertEqual(len(entries), 120)
            self.assertEqual(entries[-1]["status"], "healthy")
            self.assertNotIn("apiKey", path.read_text())

    def test_freshness_fails_if_cron_missing_or_latest_degraded(self):
        now = datetime(2026, 11, 20, 8, 0, tzinfo=timezone.utc)
        old_snapshot = example(checked="2026-11-20T00:00:00Z")
        old_history = {"checks": [{"attempted_at": "2026-11-20T00:00:00Z", "status": "healthy"}]}
        self.assertIn("snapshot_stale", freshness_issues(old_snapshot, old_history, now=now))
        self.assertIn("health_receipt_stale", freshness_issues(old_snapshot, old_history, now=now))
        current_snapshot = example(checked="2026-11-20T07:00:00Z")
        current_history = {"checks": [{"attempted_at": "2026-11-20T07:00:00Z", "status": "degraded"}]}
        self.assertEqual(freshness_issues(current_snapshot, current_history, now=now),
                         ["latest_collection_not_healthy"])

    def test_collector_success_writes_both_snapshots(self):
        with tempfile.TemporaryDirectory() as tmp:
            notices_path = Path(tmp) / "notices.json"
            checks_path = Path(tmp) / "checks.json"
            snap = example(10, checked=utc_now())
            with patch("sys.argv", ["collect.py", "--output", str(notices_path),
                                    "--checks-output", str(checks_path), "--fast"]), \
                 patch("scripts.collect.collect", return_value=snap):
                result = main()
            self.assertEqual(result, 0)
            data = json.loads(notices_path.read_text())
            self.assertEqual(data["health"]["status"], "healthy")
            self.assertEqual(json.loads(checks_path.read_text())["checks"][-1]["status"], "healthy")

    def test_collector_degraded_updates_data_but_exit_code_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            notices_path = Path(tmp) / "notices.json"
            checks_path = Path(tmp) / "checks.json"
            old = example(10)
            now = example(10, status="error", checked=utc_now(),
                          last_success=old["sources"][0]["last_success_at"])
            now["errors"] = ["simulated source read error"]
            notices_path.write_text(json.dumps(old))
            with patch("sys.argv", ["collect.py", "--output", str(notices_path),
                                    "--checks-output", str(checks_path), "--fast"]), \
                 patch("scripts.collect.collect", return_value=now):
                result = main()
            self.assertEqual(result, 2)
            self.assertEqual(json.loads(notices_path.read_text())["health"]["status"], "degraded")
            self.assertEqual(json.loads(checks_path.read_text())["checks"][-1]["status"], "degraded")

    def test_total_abort_preserves_last_known_good_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            notices_path = Path(tmp) / "notices.json"
            checks_path = Path(tmp) / "checks.json"
            old_bytes = (json.dumps(example())+"\n").encode()
            notices_path.write_bytes(old_bytes)
            with patch("sys.argv", ["collect.py", "--output", str(notices_path),
                                    "--checks-output", str(checks_path), "--fast"]), \
                 patch("scripts.collect.collect", side_effect=ConnectionError("Do not leak credentials")):
                result = main()
            self.assertEqual(result, 2)
            self.assertEqual(notices_path.read_bytes(), old_bytes)
            self.assertIn("collector_aborted", checks_path.read_text())
            self.assertNotIn("Do not leak credentials", checks_path.read_text())

    def _optional_pair(self, status="error", checked="2026-11-20T08:00:00Z",
                       last_success="2026-11-20T06:00:00Z", errors=None):
        old = example()
        mit_rows = [{
            "id": f"mit_{i:02d}", "source_id": "mit-oge-funding",
            "title": f"MIT 公开资助入口 {i}",
            "url": f"https://oge.mit.edu/fellowships/nsf/",
        } for i in range(5)]
        old["sources"].append({
            "id": "mit-oge-funding", "status": "partial", "count": 5,
            "last_checked_at": old["checked_at"], "last_success_at": old["checked_at"],
            "critical": False,
        })
        old["notices"].extend(mit_rows)
        now = example(checked=checked)
        if status == "error":
            now["sources"].append({
                "id": "mit-oge-funding", "status": "error", "count": 5,
                "last_checked_at": checked, "last_success_at": last_success,
                "critical": False, "last_error_code": "http_403",
            })
            now["notices"].extend([{**row, "stale": True} for row in mit_rows])
            now["errors"] = errors if errors is not None else [
                "mit-oge-funding: HTTPError: HTTP Error 403: Forbidden"
            ]
        else:
            now["sources"].append({
                "id": "mit-oge-funding", "status": status, "count": 5,
                "last_checked_at": checked, "last_success_at": checked,
                "critical": False,
            })
            now["notices"].extend(mit_rows)
        return old, now

    def test_optional_source_degraded_is_visible_but_not_blocking(self):
        old, now = self._optional_pair()
        health = assess_snapshot(now, old)
        self.assertEqual(health["status"], "degraded")
        self.assertFalse(health["blocking"])
        by_code = {issue["code"]: issue for issue in health["issues"]}
        self.assertFalse(by_code["source_read_failed"]["blocking"])
        self.assertFalse(by_code["collector_reported_errors"]["blocking"])
        rec = receipt("degraded", current=now, issues=health["issues"],
                      attempted_at=now["checked_at"], blocking=health["blocking"])
        self.assertFalse(rec["blocking"])
        mit = next(s for s in rec["sources"] if s["id"] == "mit-oge-funding")
        self.assertIs(mit["critical"], False)
        self.assertEqual(mit["last_success_at"], "2026-11-20T06:00:00Z")
        self.assertEqual(mit["last_error_code"], "http_403")
        self.assertNotIn("oge.mit.edu", json.dumps(rec))
        self.assertEqual(rec["status"], "degraded")

    def test_critical_source_degraded_still_blocks(self):
        old = example()
        now = example(status="error", checked="2026-11-20T08:00:00Z",
                      last_success=old["sources"][0]["last_success_at"])
        now["sources"][0]["critical"] = True
        now["errors"] = ["zju-ai-admissions: simulated timeout"]
        health = assess_snapshot(now, old)
        self.assertEqual(health["status"], "degraded")
        self.assertTrue(health["blocking"])
        self.assertTrue(all(issue["blocking"] for issue in health["issues"]))

    def test_unattributed_error_keeps_collection_blocking(self):
        old, now = self._optional_pair(
            errors=["mit-oge-funding: HTTPError: HTTP Error 403: Forbidden",
                    "Index https://ai.zju.edu.cn/zstz/list1.htm: timeout"])
        health = assess_snapshot(now, old)
        self.assertEqual(health["status"], "degraded")
        self.assertTrue(health["blocking"])
        by_code = {issue["code"]: issue for issue in health["issues"]}
        self.assertFalse(by_code["source_read_failed"]["blocking"])
        self.assertTrue(by_code["collector_reported_errors"]["blocking"])

    def test_optional_source_recovery_returns_healthy(self):
        _, failed = self._optional_pair()
        _, recovered = self._optional_pair(status="partial", checked="2026-11-20T09:00:00Z")
        health = assess_snapshot(recovered, failed)
        self.assertEqual(health["status"], "healthy")
        self.assertFalse(health["blocking"])
        self.assertEqual(health["issues"], [])
        rec = receipt("healthy", current=recovered, issues=health["issues"],
                      attempted_at=recovered["checked_at"], blocking=health["blocking"])
        mit = next(s for s in rec["sources"] if s["id"] == "mit-oge-funding")
        self.assertEqual(mit["status"], "partial")
        self.assertNotIn("last_error_code", mit)

    def test_collector_optional_degraded_exits_zero_but_stays_truthful(self):
        with tempfile.TemporaryDirectory() as tmp:
            notices_path = Path(tmp) / "notices.json"
            checks_path = Path(tmp) / "checks.json"
            old, now = self._optional_pair(checked=utc_now())
            notices_path.write_text(json.dumps(old))
            with patch("sys.argv", ["collect.py", "--output", str(notices_path),
                                    "--checks-output", str(checks_path), "--fast"]), \
                 patch("scripts.collect.collect", return_value=now):
                result = main()
            self.assertEqual(result, 0)
            data = json.loads(notices_path.read_text())
            self.assertEqual(data["health"]["status"], "degraded")
            self.assertFalse(data["health"]["blocking"])
            mit = next(s for s in data["sources"] if s["id"] == "mit-oge-funding")
            self.assertEqual(mit["status"], "error")
            self.assertTrue(all(n.get("stale") for n in data["notices"] if n["source_id"] == "mit-oge-funding"))
            rec = json.loads(checks_path.read_text())["checks"][-1]
            self.assertEqual(rec["status"], "degraded")
            self.assertFalse(rec["blocking"])
            self.assertNotIn("oge.mit.edu", checks_path.read_text())

    def test_freshness_optional_degraded_nonblocking_but_visible(self):
        old, now = self._optional_pair(checked="2026-11-20T07:00:00Z")
        health = assess_snapshot(now, old)
        history = {"checks": [receipt(
            "degraded", current=now, issues=health["issues"],
            attempted_at="2026-11-20T07:00:00Z", blocking=health["blocking"],
        )]}
        at = datetime(2026, 11, 20, 8, 0, tzinfo=timezone.utc)
        assessment = freshness_assessment(now, history, now=at)
        self.assertEqual(assessment["status"], "degraded")
        self.assertEqual(assessment["blocking"], [])
        self.assertEqual(assessment["degraded_sources"], ["mit-oge-funding"])
        self.assertIn("source_degraded:mit-oge-funding", assessment["codes"])
        self.assertEqual(freshness_issues(now, history, now=at), [])
        later = datetime(2026, 11, 20, 14, 0, tzinfo=timezone.utc)
        stale = freshness_assessment(now, history, now=later)
        self.assertEqual(stale["status"], "failed")
        self.assertIn("snapshot_stale", stale["blocking"])
        self.assertIn("health_receipt_stale", stale["blocking"])

    def test_freshness_critical_failed_and_missing_still_fail(self):
        at = datetime(2026, 11, 20, 8, 0, tzinfo=timezone.utc)
        current = example(checked="2026-11-20T07:00:00Z")
        critical_issues = [{"code": "source_read_failed", "source_id": "zju-ai-admissions",
                            "severity": "warning", "blocking": True}]
        critical_receipt = receipt("degraded", current=current, issues=critical_issues,
                                   attempted_at="2026-11-20T07:00:00Z")
        a = freshness_assessment(current, {"checks": [critical_receipt]}, now=at)
        self.assertEqual(a["status"], "failed")
        self.assertIn("latest_collection_not_healthy", a["blocking"])
        failed_issues = [{"code": "collector_aborted", "source_id": "*",
                          "severity": "fatal", "blocking": True}]
        failed_receipt = receipt("failed", current=None, issues=failed_issues,
                                 attempted_at="2026-11-20T07:00:00Z")
        b = freshness_assessment(current, {"checks": [failed_receipt]}, now=at)
        self.assertEqual(b["status"], "failed")
        self.assertIn("latest_collection_failed", b["blocking"])
        unhealthy = example(checked="2026-11-20T07:00:00Z")
        unhealthy["sources"][0]["status"] = "error"
        healthy_receipt = receipt("healthy", current=example(checked="2026-11-20T07:00:00Z"),
                                  issues=[], attempted_at="2026-11-20T07:00:00Z")
        c = freshness_assessment(unhealthy, {"checks": [healthy_receipt]}, now=at)
        self.assertEqual(c["status"], "failed")
        self.assertIn("critical_source_unhealthy", c["blocking"])
        d = freshness_assessment(current, {"checks": []}, now=at)
        self.assertEqual(d["status"], "failed")
        self.assertIn("health_receipt_timestamp_invalid", d["blocking"])

    def test_freshness_recovery_and_cli_exit_codes(self):
        import contextlib
        import io
        from scripts import check_freshness
        with tempfile.TemporaryDirectory() as tmp:
            snapshot_path = Path(tmp) / "notices.json"
            checks_path = Path(tmp) / "checks.json"
            _, snap = self._optional_pair(checked=utc_now())
            health = assess_snapshot(snap, None)
            snap["health"] = {"status": health["status"], "blocking": health["blocking"],
                              "assessed_at": snap["checked_at"], "issues": health["issues"]}
            snapshot_path.write_text(json.dumps(snap))
            checks_path.write_text(json.dumps({"version": 1, "checks": [receipt(
                "degraded", current=snap, issues=health["issues"],
                attempted_at=snap["checked_at"], blocking=health["blocking"])]}))
            out = io.StringIO()
            with patch("sys.argv", ["check_freshness.py", "--snapshot", str(snapshot_path),
                                    "--checks", str(checks_path)]), \
                 contextlib.redirect_stdout(out):
                code = check_freshness.main()
            self.assertEqual(code, 0)
            payload = json.loads(out.getvalue())
            self.assertEqual(payload["status"], "degraded")
            self.assertEqual(payload["degraded_sources"], ["mit-oge-funding"])
            self.assertIn("source_degraded:mit-oge-funding", payload["codes"])
            # Stale receipt/snapshot still fails the watchdog.
            old_ts = (datetime.now(timezone.utc) - timedelta(hours=7)).isoformat().replace("+00:00", "Z")
            snap["checked_at"] = old_ts
            snapshot_path.write_text(json.dumps(snap))
            checks_path.write_text(json.dumps({"version": 1, "checks": [{
                "attempted_at": old_ts, "status": "degraded", "blocking": False,
                "sources": [], "issues": [],
            }]}))
            out2 = io.StringIO()
            with patch("sys.argv", ["check_freshness.py", "--snapshot", str(snapshot_path),
                                    "--checks", str(checks_path)]), \
                 contextlib.redirect_stdout(out2):
                code2 = check_freshness.main()
            self.assertEqual(code2, 2)
            self.assertIn("snapshot_stale", json.loads(out2.getvalue())["blocking_codes"])
            # Recovery clears degraded state.
            _, healthy = self._optional_pair(status="partial", checked=utc_now())
            health2 = assess_snapshot(healthy, snap)
            self.assertEqual(health2["status"], "healthy")
            rec2 = receipt("healthy", current=healthy, issues=health2["issues"],
                           attempted_at=healthy["checked_at"], blocking=health2["blocking"])
            ok = freshness_assessment(healthy, {"checks": [rec2]}, now=datetime.now(timezone.utc))
            self.assertEqual(ok["status"], "healthy")
            self.assertEqual(ok["degraded_sources"], [])

    def test_suspect_drop_preserves_existing_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            notices_path = Path(tmp) / "notices.json"
            checks_path = Path(tmp) / "checks.json"
            old_bytes = json.dumps(example(10)).encode()
            notices_path.write_bytes(old_bytes)
            now = example(2, checked=utc_now())
            with patch("sys.argv", ["collect.py", "--output", str(notices_path),
                                    "--checks-output", str(checks_path), "--fast"]), \
                 patch("scripts.collect.collect", return_value=now):
                result = main()
            self.assertEqual(result, 2)
            self.assertEqual(notices_path.read_bytes(), old_bytes)
            self.assertIn("suspicious_source_drop", checks_path.read_text())


if __name__ == "__main__":
    unittest.main()
