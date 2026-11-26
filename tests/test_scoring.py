from __future__ import annotations

import datetime as dt
import unittest

from xiaomi_group_monitor.scoring import (
    calculate_a_share_watchlist_metrics,
    calculate_price_metrics,
    score_monitor,
)


def _bars(start: float, count: int = 260) -> list[dict]:
    today = dt.date(2026, 8, 3)
    values = []
    for idx in range(count):
        close = start + idx * 0.1
        values.append(
            {
                "date": (today - dt.timedelta(days=count - idx)).isoformat(),
                "open": close - 0.1,
                "high": close + 0.2,
                "low": close - 0.2,
                "close": close,
                "volume": 1000 + idx,
            }
        )
    return values


class ScoringTests(unittest.TestCase):
    def test_calculate_price_metrics_has_trend_fields(self) -> None:
        metrics = calculate_price_metrics({"meta": {"currency": "HKD"}, "bars": _bars(20)})
        self.assertTrue(metrics["available"])
        self.assertTrue(metrics["above_sma50"])
        self.assertEqual(metrics["bars"], 260)
        self.assertEqual(metrics["currency"], "HKD")

    def test_score_monitor_degrades_when_core_price_missing(self) -> None:
        config = {
            "manual_financial_snapshot": {
                "group_revenue_yoy_pct": -10.9,
                "smart_ev_gross_margin_pct": 20.1,
                "smart_ev_ai_new_initiatives_gross_margin_pct": 25.2,
                "smart_ev_deliveries_yoy_pct": 6.6,
                "smart_ev_ai_new_initiatives_operating_loss_rmb_billion": 3.1,
                "share_buyback_program_hkd_billion": 20,
                "ai_investment_plan_usd_billion": 8.7,
            },
            "thresholds": {},
        }
        scores = score_monitor(
            config,
            {"available": False},
            {"available": False},
            [],
            [],
            [{"name": "yahoo_chart:1810.HK", "status": "missing"}],
        )
        self.assertLess(scores["confidence"], 60)
        self.assertGreater(scores["risk_score"], 40)

    def test_a_share_watchlist_metrics_include_position_pnl(self) -> None:
        watchlist = [
            {
                "code": "300503",
                "name": "昊志机电",
                "holding_snapshot": {"shares": 100, "cost": 50.0},
            }
        ]
        quote_payload = {"items": [{"代码": "300503", "最新价": 60.0, "涨跌幅(%)": 2.0, "昨收": 58.8, "状态": "成功"}]}
        history_payload = {
            "results": [
                {
                    "code": "sz300503",
                    "ok": True,
                    "source": "test",
                    "data": _bars(40, count=120),
                }
            ]
        }
        metrics = calculate_a_share_watchlist_metrics(watchlist, quote_payload, history_payload)
        self.assertEqual(metrics[0]["code"], "300503")
        self.assertEqual(metrics[0]["position_pnl_pct"], 20.0)
        self.assertGreater(metrics[0]["watch_score"], 0)


if __name__ == "__main__":
    unittest.main()
