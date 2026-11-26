import datetime as dt
import unittest
from xiaomi_group_monitor.investment_model import _reviewed_monitor_alerts


class ReviewedAlertTests(unittest.TestCase):
    def test_only_reviewed_events_available_at_observation_time(self):
        evidence = {"reviewed_at": "2026-10-11", "events": [{"id": "audit"}],
                    "monitor_alerts": [{"event_id": "audit", "date": "2026-10-07", "level": "watch", "title": "评测核验", "detail": "待复现"},
                                       {"event_id": "missing", "date": "2026-10-07", "level": "watch"}]}
        self.assertEqual(_reviewed_monitor_alerts(evidence, dt.datetime(2026, 10, 9, tzinfo=dt.timezone.utc)), [])
        visible = _reviewed_monitor_alerts(evidence, dt.datetime(2026, 10, 10, 17, tzinfo=dt.timezone.utc))
        self.assertEqual(len(visible), 1)
        self.assertEqual(visible[0]["event_id"], "audit")

    def test_timestamp_review_preserves_same_day_alerts_without_future_leakage(self):
        evidence = {"reviewed_at": "2026-10-23T17:40:00+08:00", "events": [{"id": "cost"}],
                    "monitor_alerts": [{"event_id": "cost", "date": "2026-10-22", "level": "watch"}]}
        now = dt.datetime(2026, 10, 23, 9, 45, tzinfo=dt.timezone.utc)
        self.assertEqual(len(_reviewed_monitor_alerts(evidence, now)), 1)
        evidence["reviewed_at"] = "2026-10-23T09:46:00Z"
        self.assertEqual(_reviewed_monitor_alerts(evidence, now), [])
        for invalid in ("2026-10-23T09:40:00", "invalid-date"):
            evidence["reviewed_at"] = invalid
            self.assertEqual(_reviewed_monitor_alerts(evidence, now), [])


if __name__ == "__main__":
    unittest.main()
