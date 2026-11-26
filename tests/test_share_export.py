import copy
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from xiaomi_group_monitor.export_html import _display_time, _safe_url, export_html, public_payload, render_share_html


ROOT = Path(__file__).resolve().parents[1]


def fixture():
    return {
        "run_date": "2026-10-11", "run_id": "public-run", "generated_at": "2026-10-10T16:49:32+00:00",
        "config": {"secret": "PRIVATE_CONFIG", "manual_financial_snapshot": {"period": "2026 Q2", "group_revenue_rmb_billion": 108.9, "credentials": "PRIVATE_FINANCIAL"}},
        "a_share_watchlist": [{"quantity": 123456, "name": "PRIVATE_HOLDINGS"}],
        "classified_news": [{"title": '</script><script>window.PWNED=1</script>', "link": "javascript:alert(1)", "private": "PRIVATE_NEWS"}],
        "source_statuses": [{"name": "xiaomi", "status": "ok", "source_url": "https://example.com/?id=1&token=PRIVATE_TOKEN", "error": "PRIVATE_ERROR", "payload": {"credential": "PRIVATE_RAW"}}, {"name": "a_share_test", "status": "ok"}],
        "score_history": {"records": [{"run_id": str(i), "long_thesis_score": i, "unknown": "PRIVATE_HISTORY"} for i in range(40)]},
        "comparison_history": {"market_sessions": [{"date": "2026-10-09", "xiaomi_close": 25.96, "gap_before_weekdays": ["2026-10-08"], "path": "PRIVATE_PATH"}], "events": [{"id": "event", "date": "2026-10-01", "summary": "Public event"}]},
        "reviewed_evidence": {"scope_notes": ["file:///Users/owner/private.json password=PRIVATE_PASSWORD"], "inherited_evidence_file": "PRIVATE_FILENAME", "events": [{"id": "event", "date": "2026-10-01", "title": "Public", "source_url": "https://example.com"}]},
    }


class ShareExportTests(unittest.TestCase):
    def test_generated_html_defaults_to_all_comparable_queries_but_explicit_view_wins(self):
        def state_from(html):
            boot = re.findall(r"<script\b[^>]*>([\s\S]*?)</script\s*>", html, re.I)[0]
            return json.loads(boot.split("window.XIAOMI_VIEW_STATE=", 1)[1].split(";window.XIAOMI_SHARE_METADATA=", 1)[0])

        default = state_from(render_share_html(ROOT, fixture()))
        self.assertEqual(default["scoreHistoryFilters"], {"range": "all", "basis": "comparable", "frequency": "all"})
        chosen = {"schema_version": 1, "scoreHistoryFilters": {"range": "30", "basis": "all", "frequency": "daily"}, "scoreHistorySelectedId": "chosen-query"}
        before = copy.deepcopy(chosen)
        self.assertEqual(state_from(render_share_html(ROOT, fixture(), chosen)), chosen)
        self.assertEqual(chosen, before)
        self.assertEqual(state_from(render_share_html(ROOT, fixture(), {})), {"schema_version": 1})

    def test_delayed_review_keeps_cutoff_query_and_export_times_separate(self):
        snapshot = fixture()
        review = {"assessment_as_of": "2026-10-20T16:10:00+08:00", "report_kind": "retrospective_close_review"}
        snapshot.update(review, run_date="2026-10-23", generated_at="2026-10-23T02:30:00Z")
        snapshot["score_history"]["records"][-1].update(review, generated_at=snapshot["generated_at"])
        snapshot["comparison_history"]["query_points"] = [{"run_id": "39", **review, "generated_at": snapshot["generated_at"]}]
        state = {"schema_version": 1, "scoreHistoryFilters": {"range": "all", "basis": "comparable", "frequency": "all"}}
        html = render_share_html(ROOT, snapshot, state, "2026-10-23T03:00:00Z")
        notice = re.search(r'<aside role="note"[^>]*>(.*?)</aside>', html, re.S).group(1)
        self.assertIn("延期收盘复盘（非当日实时判断）", notice)
        self.assertIn("行情/评估截点 2026-10-20 16:10:00", notice)
        self.assertIn("数据生成 2026-10-23 10:30:00", notice)
        self.assertIn("导出 2026-10-23 11:00:00", notice)
        clean = public_payload(ROOT, snapshot)["snapshot"]
        self.assertEqual(clean["assessment_as_of"], review["assessment_as_of"])
        self.assertEqual(clean["score_history"]["records"][-1]["assessment_as_of"], review["assessment_as_of"])
        self.assertEqual(clean["comparison_history"]["query_points"][0]["report_kind"], review["report_kind"])
        self.assertEqual(len(clean["score_history"]["records"]), 40)
        self.assertNotIn("PRIVATE_", html)

    def test_notice_uses_beijing_times_without_altering_metadata(self):
        html = render_share_html(ROOT, fixture(), {}, "2026-10-18T16:05:06Z")
        notice = re.search(r'<aside role="note"[^>]*>(.*?)</aside>', html, re.S).group(1)
        self.assertIn("数据生成 2026-10-11 00:49:32（北京时间）", notice)
        self.assertIn("导出 2026-10-19 00:05:06（北京时间）", notice)
        self.assertIn('"exported_at":"2026-10-18T16:05:06Z"', html)
        self.assertIn('"data_generated_at":"2026-10-10T16:49:32+00:00"', html)
        self.assertEqual(_display_time(None), "未记录")
        self.assertEqual(_display_time("2026-10-19T00:05:06"), "时间缺少时区")

    def test_public_allowlist_excludes_private_nested_unknowns_without_mutation(self):
        snapshot = fixture()
        before = copy.deepcopy(snapshot)
        payload = public_payload(ROOT, snapshot)
        encoded = json.dumps(payload)
        self.assertNotIn("PRIVATE_", encoded)
        self.assertNotIn("/Users/", encoded)
        self.assertNotIn("config", payload["snapshot"])
        self.assertEqual(payload["snapshot"]["public_financial"]["group_revenue_rmb_billion"], 108.9)
        self.assertEqual(len(payload["snapshot"]["score_history"]["records"]), 40)
        self.assertEqual(payload["snapshot"]["comparison_history"]["market_sessions"][0]["gap_before_weekdays"], ["2026-10-08"])
        self.assertEqual(snapshot, before)

    def test_safe_url_retains_audited_market_query_but_not_credentials(self):
        close = "https://www.capitalfutures.com.tw/zh-tw/financial/breakingnewsarticle"
        self.assertEqual(_safe_url(close+"?contentid=c26111100701&token=PRIVATE"), close+"?contentid=c26111100701")
        self.assertEqual(_safe_url(close+"?contentid=PRIVATE"), close)
        url = "https://web.ifzq.gtimg.cn/appstock/app/hkfqkline/get?param=hk01810,day,,,260,qfq&token=bad"
        self.assertIn("param=hk01810%2Cday%2C%2C%2C260%2Cqfq", _safe_url(url))
        for bad in ["javascript:alert(1)", "file:///Users/test/x", "https://user:secret@example.com/", "http://localhost:8765", "http://127.0.0.1/", "http://[::1]/", "http://192.168.1.1/"]:
            self.assertEqual(_safe_url(bad), "")

    def test_same_renderer_is_inline_safe_and_preserves_view_with_distinct_timestamps(self):
        state = {"schema_version": 1, "scoreHistoryFilters": {"range": "all", "basis": "all", "frequency": "all"}, "currentNewsFilter": "tesla", "historySessions": 120, "private": "PRIVATE_FILTER"}
        html = render_share_html(ROOT, fixture(), state, "2026-10-12T00:00:00+00:00")
        scripts = re.findall(r"<script\b([^>]*)>([\s\S]*?)</script\s*>", html, re.I)
        self.assertEqual(len(scripts), 4)
        self.assertTrue(all("src=" not in attributes for attributes, _ in scripts))
        self.assertIn("connect-src 'none'", html)
        self.assertIn("function renderValuation", html)
        self.assertNotIn("PRIVATE_", html)
        self.assertNotIn('</script><script>window.PWNED', html)
        boot = scripts[0][1]
        payload = json.loads(boot.split("window.XIAOMI_SNAPSHOT_PAYLOAD=", 1)[1].split(";window.XIAOMI_VIEW_STATE=", 1)[0])
        view = json.loads(boot.split("window.XIAOMI_VIEW_STATE=", 1)[1].split(";window.XIAOMI_SHARE_METADATA=", 1)[0])
        self.assertEqual(view["currentNewsFilter"], "tesla")
        self.assertEqual(view["scoreHistoryFilters"]["range"], "all")
        self.assertEqual(payload["snapshot"]["generated_at"], fixture()["generated_at"])
        self.assertIn('"exported_at":"2026-10-12T00:00:00+00:00"', boot)

    def test_archive_contract_rebuilds_histories_and_preserves_input(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            shutil.copytree(ROOT / "web", root / "web", ignore=shutil.ignore_patterns("result.html"))
            snapshot = fixture()
            before = copy.deepcopy(snapshot)
            with patch("xiaomi_group_monitor.export_html.build_score_history", return_value=snapshot["score_history"]) as scores, patch("xiaomi_group_monitor.export_html.build_comparison_history", return_value=snapshot["comparison_history"]) as comparison:
                target = export_html(root, snapshot)
            self.assertEqual(target.parent, root / "output/html/runs/2026-10-11")
            self.assertIn("public-run-r000001", target.name)
            self.assertEqual(target.read_bytes(), (root / "output/html/xiaomi-outlook-2026-10-11.html").read_bytes())
            self.assertEqual(target.read_bytes(), (root / "output/html/latest.html").read_bytes())
            self.assertEqual(target.read_bytes(), (root / "web/result.html").read_bytes())
            html = target.read_text()
            boot = re.findall(r"<script\b[^>]*>([\s\S]*?)</script\s*>", html, re.I)[0]
            state = json.loads(boot.split("window.XIAOMI_VIEW_STATE=", 1)[1].split(";window.XIAOMI_SHARE_METADATA=", 1)[0])
            self.assertEqual(state["scoreHistoryFilters"], {"range": "all", "basis": "comparable", "frequency": "all"})
            scores.assert_called_once()
            comparison.assert_called_once()
            self.assertEqual(snapshot, before)

    def test_new_same_day_html_preserves_existing_canonical_and_share(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            shutil.copytree(ROOT / "web", root / "web", ignore=shutil.ignore_patterns("result.html"))
            folder = root / "output/html"
            folder.mkdir(parents=True)
            canonical = folder / "xiaomi-outlook-2026-10-11.html"
            canonical.write_text("OLD CANONICAL")
            share = folder / "xiaomi-team-share-2026-10-20.html"
            share.write_text("IMMUTABLE REVIEW SHARE")
            snapshot = fixture()
            with patch("xiaomi_group_monitor.export_html.build_score_history", return_value=snapshot["score_history"]), patch("xiaomi_group_monitor.export_html.build_comparison_history", return_value=snapshot["comparison_history"]):
                target = export_html(root, snapshot)
            self.assertNotEqual(target, canonical)
            self.assertEqual(canonical.read_text(), "OLD CANONICAL")
            self.assertEqual(share.read_text(), "IMMUTABLE REVIEW SHARE")
            self.assertEqual(target.read_bytes(), (folder / "latest.html").read_bytes())

    def test_python_and_browser_share_identical_allowlist(self):
        if not shutil.which("node"):
            self.skipTest("Node runtime not available")
        result = subprocess.run(["node", "-e", "const s=require('./web/share-export.js'); let b=''; process.stdin.on('data',x=>b+=x); process.stdin.on('end',()=>process.stdout.write(JSON.stringify(s.publicPayload(JSON.parse(b)))));"], input=json.dumps(fixture()), capture_output=True, text=True, cwd=ROOT, check=True)
        self.assertEqual(json.loads(result.stdout), public_payload(ROOT, fixture()))


if __name__ == "__main__":
    unittest.main()
