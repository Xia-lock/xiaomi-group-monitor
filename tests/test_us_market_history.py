from __future__ import annotations

import datetime as dt
import json
import unittest
from unittest.mock import patch

from xiaomi_group_monitor import sources
from xiaomi_group_monitor.investment_model import market_freshness
from xiaomi_group_monitor.trading_calendar import (
    US_HOLIDAYS_2026, is_us_trading_day, us_calendar_metadata,
    us_completed_session, us_sessions_between,
)


NOW = dt.datetime.fromisoformat("2026-11-26T23:00:00+00:00")


def rows(count=250):
    result = []
    day = dt.date(2026, 11, 25)
    while len(result) < count:
        if is_us_trading_day(day):
            result.append([day.isoformat(), "370.52", "380.14", "383.73", "357.64", "34915848"])
        day -= dt.timedelta(days=1)
    return result[::-1]


def payload(data=None, symbol="usTSLA.OQ", key="day"):
    return json.dumps({"data": {symbol: {key: rows() if data is None else data}}})


def history(day, *, status="ok_fallback"):
    return sources.FetchResult("yahoo_chart:TSLA", status, "https://example.test/history", NOW.isoformat(),
                               {"bars": [{"date": day, "open": 370.52, "high": 383.73,
                                          "low": 357.64, "close": 380.14, "volume": 34915848}]})


class USCalendarTests(unittest.TestCase):
    def test_official_2026_holidays_and_unknown_year_disclosure(self):
        self.assertEqual({d.strftime("%m-%d") for d in US_HOLIDAYS_2026},
                         {"01-01", "01-19", "02-16", "04-03", "05-25", "06-19", "07-03", "09-07", "11-26", "12-25"})
        self.assertTrue(is_us_trading_day(dt.date(2027, 1, 1)))
        meta = us_calendar_metadata(dt.date(2027, 1, 1))
        self.assertEqual(meta["uncovered_years"], [2027])
        self.assertEqual(meta["coverage"], "weekday_fallback")
        self.assertIn("未覆盖", meta["note"])

    def test_thanksgiving_even_after_normal_close_keeps_wednesday_current(self):
        self.assertEqual(us_completed_session(NOW), dt.date(2026, 11, 25))
        result = market_freshness({"tesla": {"available": True, "last_date": "2026-11-25"}}, NOW)
        market = result["markets"]["tesla"]
        self.assertEqual(market["status"], "current")
        self.assertEqual(market["session_lag"], 0)
        self.assertEqual(market["calendar"]["coverage"], "verified_holidays")

    def test_half_day_checkpoint_and_real_session_lag(self):
        before = dt.datetime.fromisoformat("2026-11-27T18:09:59+00:00")
        after = dt.datetime.fromisoformat("2026-11-27T18:10:00+00:00")
        self.assertEqual(us_completed_session(before), dt.date(2026, 11, 25))
        self.assertEqual(us_completed_session(after), dt.date(2026, 11, 27))
        old = {"tesla": {"available": True, "last_date": "2026-11-25"}}
        market = market_freshness(old, after)["markets"]["tesla"]
        self.assertEqual(market["status"], "stale")
        self.assertEqual(market["session_lag"], 1)
        self.assertEqual(us_sessions_between(dt.date(2026, 11, 25), dt.date(2026, 11, 27)), [dt.date(2026, 11, 27)])
        current = {"tesla": {"available": True, "last_date": "2026-11-27"}}
        self.assertEqual(market_freshness(current, before)["markets"]["tesla"]["status"], "unverifiable")
        self.assertEqual(market_freshness(current, after)["markets"]["tesla"]["status"], "current")

    def test_christmas_half_day_and_summer_dst(self):
        self.assertEqual(us_completed_session(dt.datetime.fromisoformat("2026-12-24T18:10:00Z")), dt.date(2026, 12, 24))
        self.assertEqual(us_completed_session(dt.datetime.fromisoformat("2026-12-25T23:00:00Z")), dt.date(2026, 12, 24))
        self.assertEqual(us_completed_session(dt.datetime.fromisoformat("2026-07-02T20:09:59Z")), dt.date(2026, 7, 1))
        self.assertEqual(us_completed_session(dt.datetime.fromisoformat("2026-07-02T20:10:00Z")), dt.date(2026, 7, 2))
        self.assertEqual(us_completed_session(dt.datetime.fromisoformat("2026-07-03T23:00:00Z")), dt.date(2026, 7, 2))


class TeslaHistoryTests(unittest.TestCase):
    def fetch(self, body):
        with patch.object(sources, "_curl_get", return_value=body) as get:
            result = sources._fetch_us_stock_tencent_history("TSLA", "1y", "1d", None, as_of=NOW)
        return result, get

    def test_live_history_uses_qualified_symbol_actual_basis_and_bounded_timeout(self):
        result, get = self.fetch(payload())
        self.assertEqual(result.name, "yahoo_chart:TSLA")
        self.assertEqual(result.payload["provider_symbol"], "usTSLA.OQ")
        self.assertIn("usTSLA.OQ", result.source_url)
        self.assertEqual(result.payload["meta"]["adjustment"], "unadjusted")
        self.assertEqual(result.payload["meta"]["history_as_of"], "2026-11-25")
        self.assertEqual(len(result.payload["bars"]), 250)
        self.assertEqual(result.payload["bars"][-1]["volume"], 34915848)
        self.assertEqual(get.call_args.kwargs["timeout"], 12)
        adjusted, _ = self.fetch(payload(key="qfqday"))
        self.assertEqual(adjusted.payload["meta"]["adjustment"], "qfq")

    def test_unqualified_discontinuous_response_and_short_history_rejected(self):
        self.assertIsNone(self.fetch(payload(symbol="usTSLA"))[0])
        self.assertIsNone(self.fetch(payload(data=[rows()[0], rows()[-1]]))[0])
        self.assertIsNone(self.fetch(payload(data=rows(199)))[0])
        # Still above 200 observations, but missing a recent scheduled session.
        discontinuous = rows()
        discontinuous.pop(-5)
        self.assertIsNone(self.fetch(payload(data=discontinuous))[0])
        with patch.object(sources, "_curl_get") as get:
            self.assertIsNone(sources._fetch_us_stock_tencent_history("AAPL", "1y", "1d", None, as_of=NOW))
            get.assert_not_called()

    def test_future_holiday_invalid_ohlc_and_nan_excluded_without_fabricating(self):
        valid = rows()
        bad = [["2026-11-26", "1", "2", "3", "1", "1"],
               ["2026-11-27", "1", "2", "3", "1", "1"],
               ["2026-12-01", "1", "2", "3", "1", "1"],
               ["not-a-date", "1", "2", "3", "1", "1"],
               ["2026-11-25", "400", "380", "383", "357", "1"],
               ["2026-11-25", "NaN", "380", "383", "357", "1"]]
        result, _ = self.fetch(payload(data=list(reversed(valid + bad))))
        self.assertEqual(len(result.payload["bars"]), 250)
        self.assertEqual(result.payload["bars"][-1]["date"], "2026-11-25")
        self.assertEqual(result.payload["bars"][-1]["close"], 380.14)

    def test_current_tencent_prevents_old_legacy_or_latest_only_downgrade(self):
        with patch.object(sources, "us_completed_session", return_value=dt.date(2026, 11, 25)), \
                patch.object(sources, "_fetch_us_stock_tencent_history", return_value=history("2026-11-25")), \
                patch.object(sources, "_fetch_yahoo_chart_legacy") as legacy:
            result = sources.fetch_yahoo_chart("TSLA")
        self.assertEqual(result.payload["bars"][-1]["date"], "2026-11-25")
        legacy.assert_not_called()

    def test_newer_legacy_and_cache_selected_by_date_and_future_bar_filtered(self):
        old = history("2026-11-23")
        legacy = history("2026-11-24")
        cache = history("2026-11-25", status="ok_cached")
        cache.payload["bars"].append({**cache.payload["bars"][0], "date": "2026-11-27", "close": 381})
        with patch.object(sources, "us_completed_session", return_value=dt.date(2026, 11, 25)), \
                patch.object(sources, "_fetch_us_stock_tencent_history", return_value=old), \
                patch.object(sources, "_fetch_yahoo_chart_legacy", return_value=legacy), \
                patch.object(sources, "_read_yahoo_cache", return_value=cache), \
                patch.object(sources, "_write_yahoo_cache") as write:
            result = sources.fetch_yahoo_chart("TSLA")
        self.assertEqual(result.status, "ok_cached")
        self.assertEqual(sources._history_last_date(result), "2026-11-25")
        self.assertEqual(result.payload["meta"]["regularMarketPrice"], 380.14)
        write.assert_not_called()

    def test_timeout_is_recoverable(self):
        with patch.object(sources, "_curl_get", side_effect=TimeoutError("bounded")):
            self.assertIsNone(sources._fetch_us_stock_tencent_history("TSLA", "1y", "1d", None, as_of=NOW))


if __name__ == "__main__":
    unittest.main()
