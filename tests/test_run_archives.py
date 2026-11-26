"""Run/archive persistence tests use temporary directories and no network."""
import copy
import datetime as dt
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from xiaomi_group_monitor import cli
from xiaomi_group_monitor.score_history import build_score_history
from xiaomi_group_monitor.sources import FetchResult
from xiaomi_group_monitor.storage import archive_artifact, persist_run, preserve_latest_run


def sample(run_id, stamp, score, **extra):
    return {"run_id": run_id, "run_date": "2026-10-23", "generated_at": stamp,
            "scores": {"long_thesis_score": score, "risk_score": 40, "confidence": 82.5, "stance": "observe"},
            "source_statuses": [], **extra}


class RunArchiveTests(unittest.TestCase):
    def test_cli_uses_versioned_persistence_and_embeds_legacy_query_before_latest_changes(self):
        class Clock(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 10, 23, 18, 0, tzinfo=tz)

        with tempfile.TemporaryDirectory() as temporary, ExitStack() as stack:
            root = Path(temporary)
            old = sample("old", "2026-10-23T02:00:00Z", 60)
            persist_run(root, old, "OLD MD")
            canonical = root / "output/json/2026-10-23-xiaomi-monitor.json"
            canonical_bytes = canonical.read_bytes()
            config = {"company": {"yahoo_symbol": "1810.HK"}, "benchmarks": [{"symbol": "TSLA"}]}
            fetched = FetchResult("test-source", "ok", "https://example.com", "2026-10-23T17:59:00Z", {"bars": []})
            model = {"composite_score": 64, "risk_score": 40, "confidence": 80, "stance": "observe", "pillars": {}}
            patches = {
                "load_config": {"return_value": config}, "dt": {"new": SimpleNamespace(datetime=Clock, timezone=dt.timezone)},
                "build_deep_investment_model": {"return_value": model}, "build_outlook": {"return_value": {}},
                "build_comparison_history": {"return_value": {}}, "render_daily_report": {"return_value": "NEW MD"},
                "export_html": {"return_value": root / "output/html/versioned.html"},
                **{name: {"return_value": fetched} for name in ("fetch_yahoo_chart", "fetch_hstech_benchmark", "fetch_cny_hkd_rate", "fetch_a_share_quotes", "fetch_a_share_history", "fetch_a_share_sector_info")},
            }
            for name, arguments in patches.items():
                stack.enter_context(patch.object(cli, name, **arguments))
            stack.enter_context(patch.object(cli.uuid, "uuid4", return_value="new-live"))
            printed = io.StringIO()
            with redirect_stdout(printed):
                self.assertEqual(cli.cmd_run_daily(root, core_only=True), 0)
            output = json.loads(printed.getvalue())
            self.assertIn("runs/2026-10-23", output["json"])
            self.assertIn("runs/2026-10-23", output["report"])
            self.assertEqual(canonical.read_bytes(), canonical_bytes)
            latest = json.loads((root / "output/json/latest.json").read_text())
            self.assertEqual(latest["run_id"], "new-live")
            self.assertEqual([row["run_id"] for row in latest["score_history"]["records"]], ["old", "new-live"])

    def test_same_day_new_query_preserves_canonicals_and_latest_only_legacy_run(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            old = sample("old-retrospective", "2026-10-23T02:00:00Z", 60,
                         report_kind="retrospective_close_review", assessment_as_of="2026-10-20T16:10:00+08:00")
            existing = {
                "output/json/latest.json": json.dumps(old),
                "output/json/2026-10-23-xiaomi-monitor.json": json.dumps(old),
                "reports/daily/latest.md": "OLD MD",
                "reports/daily/2026-10-23-xiaomi-monitor.md": "OLD MD",
                "output/html/latest.html": "OLD HTML",
                "output/html/xiaomi-outlook-2026-10-23.html": "OLD HTML",
                "output/html/xiaomi-team-share-2026-10-20.html": "CANONICAL SHARE NEVER CHANGES",
            }
            for name, text in existing.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
            new = sample("new-close", "2026-10-23T10:00:00Z", 65)
            preserve_latest_run(root)
            # Old query was never in SQLite; it must be visible before constructing the new snapshot.
            self.assertEqual([row["run_id"] for row in build_score_history(root, new)["records"]], ["old-retrospective", "new-close"])
            json_path, report_path = persist_run(root, new, "NEW MD")
            self.assertIn("runs/2026-10-23", str(json_path))
            self.assertEqual(report_path.read_text(), "NEW MD")
            self.assertEqual(json.loads((root / "output/json/latest.json").read_text())["run_id"], "new-close")
            for name, text in existing.items():
                if "latest." not in name:
                    self.assertEqual((root / name).read_text(), text)
            rows = build_score_history(root)["records"]
            self.assertEqual([row["run_id"] for row in rows], ["old-retrospective", "new-close"])
            self.assertEqual(rows[0]["assessment_as_of"], old["assessment_as_of"])
            self.assertEqual(rows[0]["generated_at"], "2026-10-23T02:00:00+00:00")

    def test_same_run_review_versions_do_not_add_queries_and_survive_without_db(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first = sample("first", "2026-10-23T02:00:00Z", 60)
            initial_json, initial_md = persist_run(root, first, "FIRST MD")
            initial_bytes = initial_json.read_bytes()
            second = sample("second", "2026-10-23T10:00:00Z", 65)
            persist_run(root, second, "SECOND MD")
            reviewed = copy.deepcopy(second)
            reviewed["scores"]["long_thesis_score"] = 66
            revised_json, revised_md = persist_run(root, reviewed, "REVIEWED MD")
            self.assertEqual(initial_json.read_bytes(), initial_bytes)
            self.assertEqual(initial_md.read_text(), "FIRST MD")
            self.assertEqual(json.loads((root / "output/json/2026-10-23-xiaomi-monitor.json").read_text())["run_id"], "first")
            self.assertEqual((root / "reports/daily/2026-10-23-xiaomi-monitor.md").read_text(), "FIRST MD")
            self.assertEqual(revised_md.read_text(), "REVIEWED MD")
            again, _ = persist_run(root, reviewed, "REVIEWED MD")
            self.assertEqual(again, revised_json)
            with sqlite3.connect(root / "data/monitor.db") as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 2)
            (root / "data/monitor.db").unlink()
            rows = build_score_history(root)["records"]
            self.assertEqual([row["run_id"] for row in rows], ["first", "second"])
            self.assertEqual([row["long_thesis_score"] for row in rows], [60, 66])
            self.assertEqual(build_score_history(root, first)["record_count"], 1)

    def test_archive_rejects_unsafe_identity_and_damaged_latest_before_overwrite(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            unsafe = sample("../outside", "2026-10-23T02:00:00Z", 60)
            with self.assertRaises(ValueError):
                archive_artifact(root / "out.json", unsafe, "{}")
            latest = root / "output/json/latest.json"
            latest.parent.mkdir(parents=True)
            latest.write_text("damaged but must preserve")
            with self.assertRaises(ValueError):
                persist_run(root, sample("valid", "2026-10-23T02:00:00Z", 60), "new")
            self.assertEqual(latest.read_text(), "damaged but must preserve")


if __name__ == "__main__":
    unittest.main()
