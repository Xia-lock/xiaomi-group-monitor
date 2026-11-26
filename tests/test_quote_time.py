import datetime as dt
import unittest

from xiaomi_group_monitor.sources import parse_google_finance_time
from xiaomi_group_monitor.scoring import calculate_price_metrics


class QuoteTimeTests(unittest.TestCase):
    def test_closed_time_preserves_session_and_inference(self):
        result = parse_google_finance_time("Closed: Oct 9, 4:00:00 PM GMT-4  ·   USD",
            dt.datetime(2026, 10, 10, 16, tzinfo=dt.timezone.utc))
        self.assertEqual(result["date"], "2026-10-09")
        self.assertEqual(result["quote_time"], "2026-10-09T16:00:00-04:00")
        self.assertEqual(result["quote_session"], "regular_closed")
        self.assertIn("fetch_year", result["date_basis"])

    def test_january_rollover(self):
        result = parse_google_finance_time("Closed: Dec 31, 4:00:00 PM GMT-5 · USD",
            dt.datetime(2027, 1, 2, tzinfo=dt.timezone.utc))
        self.assertEqual(result["date"], "2026-12-31")

    def test_explicit_year_and_intraday_not_declared_closed(self):
        result = parse_google_finance_time("Oct 9, 2026, 1:10:29 PM GMT-4 · USD",
            dt.datetime(2026, 10, 9, 18, tzinfo=dt.timezone.utc))
        self.assertEqual(result["date_basis"], "displayed_year")
        self.assertEqual(result["quote_session"], "timestamp_only")

    def test_future_or_unparseable_remains_unknown(self):
        now = dt.datetime(2026, 10, 10, 16, tzinfo=dt.timezone.utc)
        for text in ("Oct 12, 4:00:00 PM GMT-4", "N/A", "Feb 30, 4:00:00 PM GMT-4",
                     "Oct 9, 13:00:00 PM GMT-4", "Oct 9, 4:00:00 PM GMT-24"):
            with self.subTest(text=text):
                self.assertEqual(parse_google_finance_time(text, now), {})

    def test_metrics_keep_latest_only_and_date_provenance(self):
        stamp = parse_google_finance_time("Closed: Oct 9, 4:00:00 PM GMT-4",
            dt.datetime(2026, 10, 10, tzinfo=dt.timezone.utc))
        result = calculate_price_metrics({"latest_quote": {"price": 382.7, "currency": "USD", **stamp}})
        self.assertEqual(result["last_date"], "2026-10-09")
        self.assertFalse(result["history_available"])
        self.assertIsNone(result["sma50"])
        self.assertEqual(result["date_basis"], stamp["date_basis"])


if __name__ == "__main__":
    unittest.main()
