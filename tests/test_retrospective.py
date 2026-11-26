import copy
import datetime as dt
import json
import unittest
import tempfile
from pathlib import Path

from xiaomi_group_monitor.snapshot_time import assessment_time
from xiaomi_group_monitor.comparison_history import build_comparison_history
from xiaomi_group_monitor.outlook import build_outlook
from xiaomi_group_monitor.score_history import build_score_history


class RetrospectiveTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.data = json.loads((Path(__file__).parent / "fixtures/retrospective_public.json").read_text())
        folder = self.root / 'output/json'
        folder.mkdir(parents=True)
        (folder / '2026-10-19-xiaomi-monitor.json').write_text(json.dumps(self.data))
        self.data.update(run_id="test-delayed-review", generated_at="2026-10-23T09:00:00+00:00", run_date="2026-10-23",
                         assessment_as_of="2026-10-20T16:10:00+08:00", report_kind="retrospective_close_review")
        for asset, close in (("xiaomi", 27.06), ("hstech", 4045.91)):
            row = copy.deepcopy(self.data["market_history"][asset][-1])
            row.update(date="2026-10-20", close=close)
            self.data["market_history"][asset].append(row)
            self.data["market_history"][asset].append({**row, "date": "2026-10-21", "close": close * 2})

    def test_rejects_future_or_undeclared_cutoff(self):
        self.assertEqual(assessment_time(self.data).day, 20)
        self.data["assessment_as_of"] = "2026-10-24T16:10:00+08:00"
        with self.assertRaises(ValueError):
            assessment_time(self.data)
        self.data["assessment_as_of"] = "2026-10-20T16:10:00"
        with self.assertRaises(ValueError):
            assessment_time(self.data)
        self.data["assessment_as_of"] = "2026-10-20T16:10:00+08:00"
        self.data.pop("report_kind")
        with self.assertRaises(ValueError):
            assessment_time(self.data)

    def test_query_time_not_backdated_and_price_cutoff_enforced(self):
        self.data["score_history"] = build_score_history(self.root, self.data)
        result = build_comparison_history(self.data)
        self.assertEqual(result["market_sessions"][-1]["date"], "2026-10-20")
        point = next(p for p in result["query_points"] if p["run_id"] == "test-delayed-review")
        self.assertEqual(point["query_date_hkt"], "2026-10-23")
        self.assertEqual(point["completed_session_cutoff"], "2026-10-20")
        self.assertEqual(point["price_date"], "2026-10-20")
        self.assertEqual(point["xiaomi_close"], 27.06)
        self.assertFalse(any(p["run_id"] == "test-delayed-review" for p in result["model_markers"]))

    def test_outlook_uses_target_not_wall_clock_or_later_bars(self):
        result = build_outlook(self.data)
        self.assertEqual(result["today"]["market_date"], "2026-10-20")
        self.assertEqual(result["today"]["close"], 27.06)
        self.assertIn("延期复盘", result["today"]["label"])
        self.assertNotIn("数据滞后", result["today"]["phase"])


if __name__ == "__main__":
    unittest.main()
