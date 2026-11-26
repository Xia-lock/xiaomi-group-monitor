import datetime as dt
import unittest
from unittest.mock import patch

from xiaomi_group_monitor.sources import _fetch_hstech_tencent


class HstechHistoryTests(unittest.TestCase):
    def test_index_turnover_is_not_share_volume(self):
        rows = [[(dt.date(2026, 1, 1) + dt.timedelta(days=i)).isoformat(),
                 "4300", "4310", "4320", "4290", "42000000000"] for i in range(65)]
        with patch("xiaomi_group_monitor.sources.http_get_json", return_value={"data": {"hkHSTECH": {"day": rows}}}):
            result = _fetch_hstech_tencent()
        self.assertIsNotNone(result)
        self.assertEqual(result.payload["meta"]["currency"], "点")
        self.assertTrue(all(b["volume"] is None for b in result.payload["bars"]))
        self.assertEqual(result.payload["bars"][-1]["turnover_hkd"], 42000000000)

    def test_unavailable_history_keeps_fallback_open(self):
        with patch("xiaomi_group_monitor.sources.http_get_json", return_value={"data": {}}):
            self.assertIsNone(_fetch_hstech_tencent())


if __name__ == "__main__":
    unittest.main()
