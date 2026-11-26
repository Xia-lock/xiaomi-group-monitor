from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
import unittest

from xiaomi_group_monitor.scoring import calculate_price_metrics, calculate_a_share_watchlist_metrics, classify_news
from xiaomi_group_monitor.investment_model import (
    _period_return, _score_confidence, _score_supply_chain, build_deep_investment_model,
    calculate_sotp, market_freshness,
)

ROOT = Path(__file__).resolve().parents[1]
NOW = dt.datetime(2026, 9, 12, 9, tzinfo=dt.timezone.utc)


def payload(count=260):
    start = dt.date(2026, 9, 11) - dt.timedelta(days=count - 1)
    return {"bars": [{"date": (start + dt.timedelta(days=i)).isoformat(), "close": 100 + i, "volume": 1000} for i in range(count)]}


class ModelQualityTests(unittest.TestCase):
    def setUp(self):
        fixture = json.loads((ROOT / "tests/fixtures/retrospective_public.json").read_text())["config"]
        self.model = fixture["investment_model"]
        self.financial = fixture["manual_financial_snapshot"]

    def test_returns_require_n_plus_one_and_full_average_windows(self):
        short = calculate_price_metrics(payload(20))
        self.assertIsNone(short["return_20d_pct"])
        self.assertIsNone(short["sma50"])
        self.assertIsNone(short["sma200"])
        self.assertEqual(calculate_price_metrics(payload(21))["return_20d_pct"], 20)
        self.assertAlmostEqual(_period_return(list(range(100, 121)), 20), 20)
        self.assertIsNone(_period_return(list(range(100, 120)), 20))

    def test_bars_sort_dedupe_and_remove_invalid_price(self):
        data = payload(21)
        data["bars"] = list(reversed(data["bars"])) + [
            {"date": "2026-09-12", "close": "N/A"},
            {"date": "2026-09-13", "close": float("nan")},
            {"date": "2026-09-14", "close": 0},
            {"date": "not a date", "close": 3},
        ]
        metrics = calculate_price_metrics(data)
        self.assertEqual(metrics["bars"], 21)
        self.assertEqual(metrics["last_close"], 120)
        self.assertEqual(metrics["last_date"], "2026-09-11")

    def test_unavailable_a_share_quote_does_not_crash(self):
        result = calculate_a_share_watchlist_metrics(
            [{"code": "300503", "holding_snapshot": {"cost": "N/A", "shares": 100}}],
            {"items": [{"代码": "300503", "最新价": "N/A"}]}, None)
        self.assertIsNone(result[0]["latest_price"])
        self.assertIsNone(result[0]["position_pnl_pct"])

    def test_news_is_recent_sorted_and_future_excluded(self):
        items = [{"title": "Xiaomi " + date, "source": "sample", "published_at": date}
                 for date in ("2023-01-01", "2026-09-01", "2026-09-11", "2026-09-13", "bad")]
        result = classify_news([{"payload": {"items": items}}], {"technology_flow": ["Xiaomi"]}, as_of=NOW)
        self.assertEqual([r["published_at"] for r in result], ["2026-09-11", "2026-09-01"])
        empty_score = _score_supply_chain(self.financial, [])["score"]
        self.assertEqual(_score_supply_chain(self.financial, result)["score"], empty_score)

    def test_weekend_expected_friday_and_stale_quote_degrades_confidence(self):
        fresh = {name: {"available": True, "last_date": "2026-09-11"} for name in ("xiaomi", "hstech", "tesla")}
        status = market_freshness(fresh, NOW)
        self.assertEqual(status["markets"]["xiaomi"]["expected_last_completed_weekday"], "2026-09-11")
        self.assertTrue(status["core_current"])
        good = _score_confidence([], {"aligned_days": 260}, 1.1, "ok", "2026-08-18", fresh, NOW)
        stale = {**fresh, "xiaomi": {"available": True, "last_date": "2026-09-02"}}
        bad = _score_confidence([], {"aligned_days": 260}, 1.1, "ok", "2026-08-18", stale, NOW)
        self.assertGreater(good, bad)
        self.assertLessEqual(bad, 44)

    def test_missing_financials_suspend_pillars_and_valuation(self):
        bars = payload()
        metrics = calculate_price_metrics(bars)
        result = build_deep_investment_model(
            {"investment_model": self.model, "manual_financial_snapshot": {}},
            {name: metrics for name in ("xiaomi", "hstech", "tesla")},
            {name: bars for name in ("xiaomi", "hstech", "tesla")}, [], [], [], "ok", 1.1, "ok", NOW)
        self.assertIsNone(result["pillars"]["core_devices"]["score"])
        self.assertIsNone(result["composite_score"])
        self.assertEqual(result["financial_coverage"]["coverage_pct"], 0)
        self.assertFalse(result["valuation"]["available"])
        self.assertEqual(result["valuation"]["scenarios"], {})

    def test_capital_debt_and_revenue_reconciliation(self):
        financial = {**self.financial, "cash_resources_rmb_billion": 10, "total_borrowings_rmb_billion": 20}
        value = calculate_sotp(self.model, financial, 1.1, 28)
        haircut = self.model["valuation"]["scenarios"]["base"]["capital_resource_haircut"]
        self.assertAlmostEqual(value["scenarios"]["base"]["capital_bridge_rmb_billion"], 10 * haircut - 20)
        self.assertAlmostEqual(value["revenue_reconciliation"]["unmodeled_core_quarter_revenue_rmb_billion"], 1.6)
        financial["cash_resources_rmb_billion"] = 0
        self.assertEqual(calculate_sotp(self.model, financial, 1.1, 28)["scenarios"]["base"]["capital_bridge_rmb_billion"], -20)


if __name__ == "__main__":
    unittest.main()
