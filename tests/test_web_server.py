from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from xiaomi_group_monitor.web_server import read_latest_snapshot, snapshot_freshness, source_counts


class WebServerTests(unittest.TestCase):
    def test_read_latest_snapshot_and_count_sources(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            latest = root / "output" / "json" / "latest.json"
            latest.parent.mkdir(parents=True)
            latest.write_text(
                json.dumps(
                    {
                        "run_date": "2026-08-04",
                        "source_statuses": [
                            {"name": "a", "status": "ok"},
                            {"name": "b", "status": "ok_latest_only"},
                            {"name": "c", "status": "optional_missing"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            snapshot = read_latest_snapshot(root)
            self.assertEqual(snapshot["run_date"], "2026-08-04")
            self.assertEqual(source_counts(snapshot)["ok_latest_only"], 1)
            self.assertEqual(snapshot["comparison_history"]["schema_version"], 1)
            self.assertEqual(snapshot["comparison_history"]["market_sessions"], [])
            self.assertIn("query_points", snapshot["comparison_history"])

    def test_snapshot_freshness_marks_old_snapshot_stale(self) -> None:
        freshness = snapshot_freshness({"generated_at": "2020-01-01T00:00:00+00:00"})
        self.assertEqual(freshness["status"], "stale")
        self.assertGreater(freshness["age_hours"], 24)


if __name__ == "__main__":
    unittest.main()
