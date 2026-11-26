from __future__ import annotations

import copy
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from xiaomi_group_monitor.score_history import build_score_history
from xiaomi_group_monitor.storage import init_db, save_run
from xiaomi_group_monitor.web_server import read_latest_snapshot


def sample(run_id="run-1", timestamp="2026-09-14T12:00:00+00:00", version="2.1.1", score=61.0, period="2026 Q2"):
    modules = {"core_devices": {"score": 57.0, "available": True}, "hstech_cycle": {"score": 11.0, "available": True}}
    return {
        "run_id": run_id, "generated_at": timestamp, "run_date": timestamp[:10],
        "scores": {"long_thesis_score": score, "risk_score": 84.0, "confidence": 65.0, "stance": "observe", "modules": modules},
        "investment_model": {"version": version, "composite_score": 99.0, "weights": {"core_devices": .8, "hstech_cycle": .2},
                             "pillars": modules, "financial_coverage": {}, "market_freshness": {"core_current": True, "markets": {"xiaomi": {"status": "current", "quote_date": "2026-09-14"}}}},
        "config": {"manual_financial_snapshot": {"period": period, "as_of": "2026-08-18"}, "a_share_watchlist": [{"secret": "private-position"}]},
        "price_metrics": {"xiaomi": {"last_close": 27.16, "last_date": "2026-09-14"}},
        "source_statuses": [{"name": "yahoo_chart:1810.HK", "status": "ok_fallback", "payload": {"private": "private-source"}}, {"name": "a_share_quotes", "status": "missing"}],
        "a_share_watchlist": [{"cost": 123, "name": "private-holding"}],
    }


def archive(root, snapshot, date=None):
    folder = root / "output/json"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{date or snapshot['run_date']}-xiaomi-monitor.json"
    path.write_text(json.dumps(snapshot))
    return path


class ScoreHistoryTests(unittest.TestCase):
    def test_preserves_same_day_runs_and_original_scores_in_time_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = sample("one", "2026-09-14T12:00:00+00:00", score=58.5)
            second = sample("two", "2026-09-14T20:05:00+08:00", score=61.1)
            save_run(root, second)
            save_run(root, first)
            history = build_score_history(root)
            self.assertEqual([r["run_id"] for r in history["records"]], ["one", "two"])
            self.assertEqual([r["long_thesis_score"] for r in history["records"]], [58.5, 61.1])
            self.assertEqual(history["record_count"], 2)
            self.assertEqual(history["day_count"], 1)
            self.assertFalse(history["records"][1]["break_before"])

    def test_dated_archive_overrides_db_then_current_wins_without_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stored = sample(score=58)
            save_run(root, stored)
            reviewed = sample(score=61)
            path = archive(root, reviewed)
            contents = path.read_bytes()
            history = build_score_history(root)
            self.assertEqual(history["records"][0]["long_thesis_score"], 61)
            self.assertEqual(history["records"][0]["provenance"], "dated_json")
            current = sample(score=62)
            record = build_score_history(root, current)["records"][0]
            self.assertEqual(record["long_thesis_score"], 62)
            self.assertEqual(record["provenance"], "current_snapshot")
            self.assertTrue(record["reconciled_conflict"])
            self.assertEqual(path.read_bytes(), contents)
            with sqlite3.connect(root / "data/monitor.db") as conn:
                self.assertEqual(conn.execute("SELECT long_thesis_score FROM runs").fetchone()[0], 58)

    def test_missing_db_falls_back_to_archives_and_null_is_not_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshot = sample(score=None)
            snapshot["scores"]["risk_score"] = 0
            snapshot["scores"]["confidence"] = float("nan")
            snapshot["scores"]["modules"]["core_devices"]["score"] = None
            archive(root, snapshot)
            history = build_score_history(root)
            record = history["records"][0]
            self.assertIsNone(record["long_thesis_score"])
            self.assertEqual(record["risk_score"], 0)
            self.assertIsNone(record["confidence"])
            self.assertIsNone(record["pillars"]["core_devices"]["score"])
            json.dumps(history, allow_nan=False)
            self.assertTrue(history["warnings"])
            self.assertFalse((root / "data/monitor.db").exists())

    def test_versions_financial_period_weights_and_returning_groups_break(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            specs = [("old", "2.0.0", "2026 Q2"), ("guard", "2.1.0", "2026 Q2"),
                     ("stable", "2.1.1", "2026 Q2"), ("copy", "2.1.2", "2026 Q2"),
                     ("q3", "2.1.2", "2026 Q3"), ("return", "2.1.2", "2026 Q2")]
            for i, (name, version, period) in enumerate(specs):
                save_run(root, sample(name, f"2026-09-{14+i:02d}T12:00:00+00:00", version, period=period))
            rows = build_score_history(root)["records"]
            self.assertEqual([r["break_before"] for r in rows], [True, True, True, False, True, True])
            self.assertTrue(rows[3]["version_changed"])
            self.assertEqual(rows[2]["comparable_group_id"], rows[5]["comparable_group_id"])
            self.assertNotEqual(rows[2]["segment_id"], rows[5]["segment_id"])
            changed = sample("weights", "2026-09-20T12:00:00+00:00", "2.1.2")
            changed["investment_model"]["weights"]["core_devices"] = .7
            rows = build_score_history(root, changed)["records"]
            self.assertTrue(rows[-1]["break_before"])

    def test_measurement_fix_breaks_confidence_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            save_run(root, sample("prior", version="2.1.2"))
            fixed = sample("fixed", "2026-10-11T00:00:00+00:00", "2.1.3")
            fixed["scores"]["confidence"] = 82.5
            rows = build_score_history(root, fixed)["records"]
            self.assertFalse(rows[-1]["break_before"])
            self.assertEqual(rows[-1]["comparable_group_id"], rows[0]["comparable_group_id"])
            self.assertEqual(rows[-1]["metric_breaks"], ["confidence"])
            self.assertTrue(rows[-1]["measurement_change_notes"])
            self.assertEqual(rows[0]["metric_segment_ids"]["long_thesis_score"], rows[-1]["metric_segment_ids"]["long_thesis_score"])
            self.assertNotEqual(rows[0]["metric_segment_ids"]["confidence"], rows[-1]["metric_segment_ids"]["confidence"])
            save_run(root, fixed)
            newer = sample("next", "2026-10-12T00:00:00+00:00", "2.1.3")
            next_row = build_score_history(root, newer)["records"][-1]
            self.assertEqual(next_row["metric_breaks"], [])
            self.assertEqual(next_row["metric_segment_ids"]["confidence"], rows[-1]["metric_segment_ids"]["confidence"])

    def test_export_embeds_flat_history_without_mutating_input(self):
        from xiaomi_group_monitor.export_html import export_html
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "web").mkdir()
            (root / "web/index.html").write_text('<!doctype html><html><head><link rel="stylesheet" href="/styles.css" /></head><body><script src="/comparison.js"></script><script src="/app.js"></script><script src="/share-export.js"></script></body></html>')
            (root / "web/styles.css").write_text('body {}')
            (root / "web/comparison.js").write_text('window.comparisonReady = true;')
            (root / "web/app.js").write_text('window.ready = true;')
            share_source = Path(__file__).resolve().parents[1] / "web/share-export.js"
            (root / "web/share-export.js").write_text(share_source.read_text(encoding="utf-8"), encoding="utf-8")
            snapshot = sample()
            before = copy.deepcopy(snapshot)
            html = export_html(root, snapshot).read_text()
            self.assertIn('"score_history"', html)
            self.assertIn('"record_count":1', html)
            self.assertNotIn('private-holding', html)
            self.assertNotIn('private-position', html)
            self.assertNotIn('private-source', html)
            self.assertEqual(snapshot, before)

    def test_legacy_never_joins_v2_and_no_private_or_recursive_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy = sample("legacy")
            legacy.pop("investment_model")
            legacy["scores"]["modules"] = {key: {"score": 50, "notes": ["private-note"]} for key in ["fundamentals", "risk", "robotics_signal", "technology_flow", "tesla_readthrough", "valuation_window"]}
            legacy["score_history"] = {"records": [{"score_history": {"secret": "private-nested"}}]}
            archive(root, legacy)
            current = sample("current", "2026-09-15T00:00:00+00:00")
            history = build_score_history(root, current)
            self.assertEqual(history["records"][0]["model_version"], "legacy-unversioned")
            self.assertTrue(history["records"][1]["break_before"])
            text = json.dumps(history)
            self.assertNotIn("private-", text)
            self.assertNotIn("score_history", text)
            self.assertEqual(history["records"][0]["source_health"]["counts"], {"ok_fallback": 1})
            current["score_history"] = copy.deepcopy(history)
            self.assertEqual(build_score_history(root, current), history)

    def test_current_as_of_excludes_future_and_damaged_inputs_degrade_gracefully(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            save_run(root, sample("future", "2026-10-12T00:00:00+00:00"))
            archive(root, sample("archive", "2026-09-14T00:00:00+00:00"))
            (root / "output/json/2026-09-13-xiaomi-monitor.json").write_text("invalid")
            current = sample("current", "2026-10-11T00:00:00+00:00")
            history = build_score_history(root, current)
            self.assertEqual([r["run_id"] for r in history["records"]], ["archive", "current"])
            self.assertEqual(len(history["warnings"]), 2)

    def test_corrupt_db_payload_preserves_column_scores_as_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            save_run(root, sample(score=60))
            with sqlite3.connect(init_db(root)) as conn:
                conn.execute("UPDATE runs SET payload_json='broken'")
            history = build_score_history(root)
            self.assertEqual(history["records"][0]["long_thesis_score"], 60)
            self.assertEqual(history["records"][0]["model_version"], "unknown")
            self.assertTrue(history["warnings"])

    def test_web_read_attaches_history_without_rewriting_latest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshot = sample()
            path = archive(root, snapshot)
            latest = path.parent / "latest.json"
            latest.write_bytes(path.read_bytes())
            before = latest.read_bytes()
            result = read_latest_snapshot(root)
            self.assertEqual(result["score_history"]["record_count"], 1)
            self.assertEqual(latest.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
