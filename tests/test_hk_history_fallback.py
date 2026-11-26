from __future__ import annotations

import datetime as dt
import json
import unittest
from unittest.mock import patch

from xiaomi_group_monitor import sources


def history(last_date: str, *, status="ok_fallback", price=27.16):
    return sources.FetchResult("yahoo_chart:1810.HK", status, "https://example.test/history", "2026-09-14T12:30:00+00:00",
                               {"bars": [{"date": last_date, "close": price}]})


def provider_payload(key="day"):
    end = dt.date(2026, 9, 14)
    rows = [[(end - dt.timedelta(days=59-i)).isoformat(), "26.420", "27.160", "27.340", "26.420", "110183277.00"] for i in range(60)]
    return json.dumps({"data": {"hk01810": {key: rows}}})


class HKHistoryFallbackTests(unittest.TestCase):
    @patch.object(sources, "_curl_get")
    def test_tencent_day_payload_preserves_unadjusted_basis_and_volume(self, get):
        get.return_value = provider_payload()
        result = sources._fetch_hk_stock_tencent_history("1810.HK", "1y", "1d", None)
        self.assertEqual(result.name, "yahoo_chart:1810.HK")
        self.assertEqual(result.payload["meta"]["adjustment"], "unadjusted")
        self.assertEqual(result.payload["meta"]["history_as_of"], "2026-09-14")
        self.assertEqual(result.payload["bars"][-1]["volume"], 110183277)
        self.assertEqual(result.payload["bars"][-1]["close"], 27.16)
        self.assertEqual(get.call_args.kwargs["timeout"], 12)
        self.assertIn("hk01810", result.source_url)

    @patch.object(sources, "_curl_get", return_value=provider_payload("qfqday"))
    def test_adjustment_follows_returned_field_not_requested_parameter(self, get):
        result = sources._fetch_hk_stock_tencent_history("1810.HK", "1y", "1d", None)
        self.assertEqual(result.payload["meta"]["adjustment"], "qfq")

    @patch.object(sources, "_hk_expected_completed_date", return_value="2026-09-14")
    @patch.object(sources, "_fetch_yahoo_chart_legacy")
    @patch.object(sources, "_fetch_hk_stock_tencent_history")
    def test_current_tencent_is_not_blocked_by_old_successful_provider(self, tencent, legacy, expected):
        tencent.return_value = history("2026-09-14")
        legacy.return_value = history("2026-09-11", price=26.36)
        result = sources.fetch_yahoo_chart("1810.HK")
        self.assertEqual(sources._history_last_date(result), "2026-09-14")
        legacy.assert_not_called()

    @patch.object(sources, "_hk_expected_completed_date", return_value="2026-09-14")
    @patch.object(sources, "_fetch_yahoo_chart_legacy")
    @patch.object(sources, "_fetch_hk_stock_tencent_history")
    def test_newer_legacy_beats_stale_tencent(self, tencent, legacy, expected):
        tencent.return_value = history("2026-09-10")
        legacy.return_value = history("2026-09-14")
        result = sources.fetch_yahoo_chart("1810.HK")
        self.assertIs(result, legacy.return_value)

    @patch.object(sources, "_hk_expected_completed_date", return_value="2026-09-14")
    @patch.object(sources, "_read_yahoo_cache")
    @patch.object(sources, "_fetch_yahoo_chart_legacy")
    @patch.object(sources, "_fetch_hk_stock_tencent_history")
    def test_stale_success_does_not_overwrite_newer_dated_cache(self, tencent, legacy, cache, expected):
        tencent.return_value = history("2026-09-10")
        legacy.return_value = history("2026-09-11")
        cache.return_value = history("2026-09-14", status="ok_cached")
        result = sources.fetch_yahoo_chart("1810.HK")
        self.assertEqual(result.status, "ok_cached")
        self.assertEqual(sources._history_last_date(result), "2026-09-14")

    @patch.object(sources, "_fetch_yahoo_chart_legacy")
    @patch.object(sources, "_fetch_hk_stock_tencent_history")
    def test_non_xiaomi_symbols_keep_existing_route(self, tencent, legacy):
        sources.fetch_yahoo_chart("^HSTECH")
        legacy.assert_called_once_with("^HSTECH", "1y", "1d", None)
        tencent.assert_not_called()

    @patch.object(sources, "_curl_get", side_effect=TimeoutError("bounded transfer timeout"))
    def test_tencent_timeout_returns_recoverable_failure(self, get):
        self.assertIsNone(sources._fetch_hk_stock_tencent_history("1810.HK", "1y", "1d", None))


if __name__ == "__main__":
    unittest.main()
