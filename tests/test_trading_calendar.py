from __future__ import annotations

import datetime as dt
import unittest
from unittest.mock import patch

from xiaomi_group_monitor import sources
from xiaomi_group_monitor.comparison_history import _completed_cutoff, build_comparison_history
from xiaomi_group_monitor.investment_model import market_freshness
from xiaomi_group_monitor.outlook import build_outlook
from xiaomi_group_monitor.trading_calendar import (
    HK, HK_HOLIDAYS_2026, hk_calendar_metadata, hk_completed_session,
    hk_sessions_between, is_hk_trading_day, next_hk_trading_day,
)


def instant(text):
    return dt.datetime.fromisoformat(text)


class HKCalendarTests(unittest.TestCase):
    def test_complete_official_2026_closures(self):
        expected = {"01-01", "02-17", "02-18", "02-19", "04-03", "04-06", "04-07",
                    "05-01", "05-25", "06-19", "07-01", "10-01", "10-19", "12-25"}
        self.assertEqual({day.strftime("%m-%d") for day in HK_HOLIDAYS_2026 if day.weekday() < 5}, expected)
        self.assertEqual(len(HK_HOLIDAYS_2026), 17)
        self.assertTrue(all(not is_hk_trading_day(day) for day in HK_HOLIDAYS_2026))

    def test_chung_yeung_all_day_and_next_session(self):
        for hour in (0, 9, 16, 23):
            now = dt.datetime(2026, 10, 19, hour, 30, tzinfo=HK)
            self.assertEqual(hk_completed_session(now), dt.date(2026, 10, 16))
            self.assertEqual(sources._hk_expected_completed_date(now), "2026-10-16")
            self.assertEqual(_completed_cutoff(now), dt.date(2026, 10, 16))
        self.assertEqual(next_hk_trading_day(dt.date(2026, 10, 19)), dt.date(2026, 10, 20))

    def test_shared_1610_cutoff_and_utc_conversion(self):
        self.assertEqual(hk_completed_session(instant("2026-10-20T08:09:59+00:00")), dt.date(2026, 10, 16))
        self.assertEqual(hk_completed_session(instant("2026-10-20T08:10:00+00:00")), dt.date(2026, 10, 20))
        self.assertEqual(hk_completed_session(instant("2026-04-07T20:00:00+08:00")), dt.date(2026, 4, 2))
        self.assertEqual(hk_completed_session(instant("2026-02-19T20:00:00+08:00")), dt.date(2026, 2, 16))

    def test_unknown_year_is_explicit_weekday_fallback_not_guessed_holiday(self):
        # No 2027 holiday dates have been loaded; do not silently assume January 1.
        self.assertTrue(is_hk_trading_day(dt.date(2027, 1, 1)))
        self.assertEqual(hk_completed_session(instant("2027-01-01T20:00:00+08:00")), dt.date(2027, 1, 1))
        meta = hk_calendar_metadata(dt.date(2027, 1, 1))
        self.assertEqual(meta["uncovered_years"], [2027])
        self.assertEqual(meta["coverage"], "weekday_fallback")
        self.assertIn("未覆盖", meta["note"])
        self.assertEqual(len(meta["source_urls"]), 2)

    def test_holiday_not_stale_but_missing_next_session_is(self):
        prices = {name: {"available": True, "last_date": "2026-10-16"} for name in ("xiaomi", "hstech", "tesla")}
        holiday = market_freshness(prices, instant("2026-10-19T20:00:00+08:00"))
        self.assertTrue(holiday["core_current"])
        self.assertEqual(holiday["markets"]["xiaomi"]["session_lag"], 0)
        after = market_freshness(prices, instant("2026-10-20T16:10:00+08:00"))
        self.assertFalse(after["core_current"])
        self.assertEqual(after["markets"]["xiaomi"]["weekday_lag"], 1)
        self.assertEqual(hk_sessions_between(dt.date(2026, 10, 16), dt.date(2026, 10, 20)), [dt.date(2026, 10, 20)])

    def test_holiday_query_alignment_and_no_false_gap(self):
        data = {"generated_at": "2026-10-20T18:00:00+08:00", "market_history": {},
                "score_history": {"records": [{"run_id": "holiday", "generated_at": "2026-10-19T18:00:00+08:00"}]}}
        for asset in ("xiaomi", "hstech"):
            data["market_history"][asset] = [{"date": "2026-10-16", "close": 26.66}, {"date": "2026-10-19", "close": 999}, {"date": "2026-10-20", "close": 27}]
        result = build_comparison_history(data)
        self.assertEqual([row["date"] for row in result["market_sessions"]], ["2026-10-16", "2026-10-20"])
        self.assertEqual(result["market_sessions"][-1]["gap_before_weekdays"], [])
        self.assertEqual(result["market_sessions"][0]["xiaomi_segment_id"], result["market_sessions"][-1]["xiaomi_segment_id"])
        point = result["query_points"][0]
        self.assertEqual(point["price_date"], "2026-10-16")
        self.assertEqual(point["lag_weekdays"], 0)
        self.assertEqual(point["xiaomi_close"], 26.66)

    def test_source_rejects_future_or_unfinished_bars_even_if_fetch_is_later(self):
        result = sources.FetchResult("yahoo_chart:1810.HK", "ok_fallback", "https://example.test", "2026-10-20T22:00:00Z",
                                     {"bars": [{"date": d, "close": p} for d, p in [("2026-10-16", 26.66), ("2026-10-19", 999), ("2026-10-20", 27)]],
                                      "meta": {"regularMarketPrice": 27}})
        with patch.object(sources, "_hk_expected_completed_date", return_value="2026-10-16"), \
                patch.object(sources, "_read_yahoo_cache", return_value=None), \
                patch.object(sources, "_fetch_hk_stock_tencent_history", return_value=result), \
                patch.object(sources, "_fetch_yahoo_chart_legacy") as legacy:
            selected = sources.fetch_yahoo_chart("1810.HK")
        self.assertEqual(selected.payload["bars"], [{"date": "2026-10-16", "close": 26.66}])
        self.assertEqual(selected.payload["meta"]["regularMarketPrice"], 26.66)
        self.assertEqual(sources._history_last_date(selected), "2026-10-16")
        legacy.assert_not_called()

    def test_outlook_holiday_label_and_cutoff_consistent(self):
        bars = []
        day = dt.date(2026, 10, 16)
        while len(bars) < 65:
            if is_hk_trading_day(day):
                bars.append({"date": day.isoformat(), "close": 26, "open": 26, "high": 27, "low": 25, "volume": 1000})
            day -= dt.timedelta(days=1)
        bars.reverse()
        data = {"generated_at": "2026-10-19T20:00:00+08:00", "market_history": {"xiaomi": bars, "hstech": bars},
                "price_metrics": {"xiaomi": {"sma20": 26, "sma50": 27, "sma200": 30,
                                               "above_sma20": True, "above_sma50": False, "above_sma200": False}},
                "investment_model": {"cycle": {"phase": "测试"}}}
        result = build_outlook(data)
        self.assertIn("重阳节翌日", result["today"]["label"])
        self.assertIn("2026-10-20", result["today"]["label"])
        self.assertNotIn("滞后", result["today"]["phase"])
        bars.append({**bars[-1], "date": "2026-10-20"})
        data["generated_at"] = "2026-10-20T16:10:00+08:00"
        self.assertEqual(build_outlook(data)["today"]["label"], "已完成交易日收盘")


if __name__ == "__main__":
    unittest.main()
