import copy
import datetime as dt
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from xiaomi_group_monitor.export_html import public_payload
from xiaomi_group_monitor.public_site import publish_public, refresh_public, require_completed_hk_close
from xiaomi_group_monitor.score_history import build_score_history


ROOT = Path(__file__).resolve().parents[1]
NOW = dt.datetime(2026, 11, 26, 17, 30, tzinfo=dt.timezone.utc)


def snapshot(run_id="baseline", date="2026-11-11", stamp="2026-11-11T08:59:54+00:00"):
    end = dt.date.fromisoformat(date)
    days = [end - dt.timedelta(days=i) for i in range(65, -1, -1)]
    days = [day.isoformat() for day in days if day.weekday() < 5]
    bars = [{"date": day, "open": 25, "high": 26, "low": 24, "close": 25, "volume": 1000} for day in days]
    price = {"available": True, "last_date": date, "last_close": 25, "sma20": 25, "sma50": 25, "sma200": None, "above_sma20": True, "above_sma50": True, "above_sma200": None}
    modules = {"core_devices": {"score": None, "available": False}, "hstech_cycle": {"score": 50, "available": True}}
    return {
        "run_id": run_id, "generated_at": stamp, "run_date": stamp[:10],
        "config": {"manual_financial_snapshot": {"period": "2026 Q3", "as_of": "2026-11-24"}, "investment_model": {"version": "2.1.3", "weights": {"core_devices": .8, "hstech_cycle": .2}}, "a_share_watchlist": [{"name": "PRIVATE_POSITION"}], "secret": "PRIVATE_CONFIG"},
        "scores": {"long_thesis_score": None, "risk_score": 74, "confidence": 84.3, "modules": modules},
        "investment_model": {"version": "2.1.3", "financial_coverage": {"available": False}, "weights": {"core_devices": .8, "hstech_cycle": .2}, "pillars": modules, "cycle": {"is_proxy": False}, "market_freshness": {"core_current": True, "markets": {}}, "valuation": {"available": False, "scenarios": {}}},
        "price_metrics": {asset: copy.deepcopy(price) for asset in ("xiaomi", "hstech", "tesla")},
        "market_history": {asset: copy.deepcopy(bars) for asset in ("xiaomi", "hstech")},
        "source_statuses": [{"name": "yahoo_chart:1810.HK", "status": "ok", "source_url": "https://finance.yahoo.com", "error": "PRIVATE_ERROR", "payload": {"secret": "PRIVATE_RAW"}}, {"name": "a_share_quotes", "status": "ok", "payload": "PRIVATE_POSITION"}],
        "a_share_watchlist": [{"quantity": 111, "cost": 222, "name": "PRIVATE_HOLDING"}],
        "reviewed_evidence": {"reviewed_at": "2026-11-11", "events": [{"id": "old-event", "date": "2026-11-03", "title": "Previously reviewed", "summary": "Old demonstration", "source_url": "https://example.com/old"}], "refresh_review": {"checked_at": stamp, "mode": "current_close_review", "summary": "Old research conclusion", "recent_events_since": "2026-11-01"}},
        "reference_changes": {"previous_date": "2026-11-06", "current_date": date, "rows": [{"group": "专项经营观察", "label": "手机存储", "before": "old", "after": "11/10 quote", "note": "观察截至11/10", "change": "本轮新增"}]},
        "classified_news": [{"title": "Automatic headline", "source": "RSS publisher", "published_at": stamp, "link": "https://example.com/news", "tags": {"technology_flow": ["AI"]}}],
    }


class PublicSiteTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        shutil.copytree(ROOT / "web", self.root / "web", ignore=shutil.ignore_patterns("result.html"))
        (self.root / "config").mkdir()
        self.before = snapshot()
        (self.root / "config/watchlist.json").write_text(json.dumps(self.before["config"]))
        self.before["score_history"] = build_score_history(self.root, self.before)
        publish_public(self.root, self.before, "example/xiaomi-monitor")

    def collector(self, work, core_only=False):
        self.assertTrue(core_only)
        self.assertNotEqual(work, self.root)
        self.assertNotIn("a_share_watchlist", json.loads((work / "config/watchlist.json").read_text()))
        self.assertEqual(json.loads((work / "config/reviewed_events_public.json").read_text())["reviewed_at"], "2026-11-11")
        (work / "data/cache").mkdir(parents=True)
        (work / "data/cache/raw.json").write_text("PRIVATE_RAW")
        return snapshot("new-query", "2026-11-26", "2026-11-26T17:29:00+00:00")

    def test_refresh_preserves_scores_dates_events_and_nulls_without_private_files(self):
        original = json.loads((self.root / "public/score-history.json").read_text())["records"]
        result = refresh_public(self.root, "example/xiaomi-monitor", collector=self.collector, now=NOW)
        current = json.loads((self.root / "public/latest.json").read_text())["snapshot"]
        self.assertEqual(result["queries"], 2)
        self.assertEqual(current["score_history"]["records"][:-1], original)
        self.assertIsNone(current["scores"]["long_thesis_score"])
        self.assertEqual(current["reviewed_evidence"]["events"], self.before["reviewed_evidence"]["events"])
        self.assertEqual(current["reviewed_evidence"]["reviewed_at"], "2026-11-11")
        self.assertEqual(current["reviewed_evidence"]["refresh_review"]["mode"], "market_only")
        self.assertNotEqual(current["reviewed_evidence"]["refresh_review"]["summary"], "Old research conclusion")
        self.assertIn("未审阅", current["classified_news"][0]["source"])
        self.assertEqual(current["run_date"], "2026-11-27")
        row = next(x for x in current["reference_changes"]["rows"] if x["label"] == "手机存储")
        self.assertEqual((row["before"], row["after"]), ("11/10 quote", "11/10 quote"))
        self.assertIn("未新增核验", row["change"])
        self.assertIn("11/10", row["note"])
        for folder in ("public", "docs"):
            for path in (self.root / folder).glob("*"):
                self.assertNotIn("PRIVATE_", path.read_text())
        self.assertFalse((self.root / "data").exists())
        self.assertFalse((self.root / "output").exists())
        html = (self.root / "docs/index.html").read_text()
        self.assertIn("connect-src 'none'", html)
        self.assertIn("actions/workflows/refresh-public.yml", html)
        self.assertIn(result["share"], html)
        self.assertTrue((self.root / "docs" / result["share"]).exists())

    def test_missing_stale_partial_or_conflicting_close_does_not_overwrite_site(self):
        original = {str(p.relative_to(self.root)): p.read_bytes() for folder in ("public", "docs") for p in (self.root / folder).glob("*")}
        for kind in ("missing", "stale", "intraday", "conflicting"):
            def broken(work, core_only=False):
                current = self.collector(work, core_only)
                price = current["price_metrics"]["hstech"]
                if kind == "missing": price["available"] = False
                elif kind == "stale": price["last_date"] = "2026-11-25"
                elif kind == "intraday": price["last_date"] = "2026-11-27"
                else: price["last_close"] = 99
                return current
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                refresh_public(self.root, "example/xiaomi-monitor", collector=broken, now=NOW)
            after = {str(p.relative_to(self.root)): p.read_bytes() for folder in ("public", "docs") for p in (self.root / folder).glob("*")}
            self.assertEqual(after, original)

    def test_incomplete_history_seed_fails_before_collection(self):
        (self.root / "public/score-history.json").write_text('{"schema_version":1,"records":[]}')
        with self.assertRaises(ValueError):
            refresh_public(self.root, "example/xiaomi-monitor", collector=lambda *a, **k: self.fail("must not collect"), now=NOW)

    def test_unreviewed_financial_valuation_and_rule_changes_require_review(self):
        path = self.root / "config/watchlist.json"
        original = (self.root / "public/latest.json").read_bytes()
        for kind in ("financial", "valuation", "weights", "version"):
            changed = copy.deepcopy(self.before["config"])
            if kind == "financial": changed["manual_financial_snapshot"]["smartphone_gross_margin_pct"] = 99
            elif kind == "valuation": changed["investment_model"]["valuation"] = {"scenarios": {"bull": {"multiples": {"smartphones": 999}}}}
            elif kind == "weights": changed["investment_model"]["weights"]["core_devices"] = .9
            else: changed["investment_model"]["version"] = "unreviewed"
            path.write_text(json.dumps(changed))
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                refresh_public(self.root, "example/xiaomi-monitor", collector=lambda *a, **k: self.fail("must not collect"), now=NOW)
            self.assertEqual((self.root / "public/latest.json").read_bytes(), original)

    def test_seed_preserves_measurement_boundaries_and_rejects_private_or_future(self):
        seed = public_payload(self.root, self.before)["snapshot"]["score_history"]["records"]
        current = snapshot("second", "2026-11-26", NOW.isoformat())
        current["config"]["investment_model"]["score_history_metadata"] = {"measurement_revision": "new-calendar", "measurement_break_metrics": ["confidence"]}
        history = build_score_history(self.root, current, seed_records=seed)
        self.assertEqual(history["records"][0], seed[0])
        self.assertEqual(history["records"][1]["metric_breaks"], ["confidence"])
        self.assertNotEqual(history["records"][0]["metric_segment_ids"]["confidence"], history["records"][1]["metric_segment_ids"]["confidence"])
        for mutated in ({**seed[0], "payload": {"secret": "PRIVATE"}}, {**seed[0], "generated_at": "2027-01-01T00:00:00Z"}, {**seed[0], "confidence": float("nan")}):
            with self.assertRaises(ValueError):
                build_score_history(self.root, current, seed_records=[mutated])

    def test_only_manual_refresh_and_explicit_public_paths_are_committed(self):
        workflow = (ROOT / ".github/workflows/refresh-public.yml").read_text()
        pages = (ROOT / ".github/workflows/pages.yml").read_text()
        self.assertIn("workflow_dispatch:", workflow)
        self.assertNotIn("schedule:", workflow + pages)
        self.assertNotIn("git add .", workflow)
        self.assertIn("git add -- public/latest.json public/score-history.json docs/index.html docs/xiaomi-share-*.html", workflow)
        self.assertIn("actions/deploy-pages", workflow)
        self.assertIn("default: true", workflow)


if __name__ == "__main__":
    unittest.main()
