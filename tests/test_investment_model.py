from __future__ import annotations

import datetime as dt
import json
import unittest
from pathlib import Path

from xiaomi_group_monitor.investment_model import (
    build_deep_investment_model,
    calculate_hstech_cycle,
    calculate_sotp,
)
from xiaomi_group_monitor.scoring import calculate_price_metrics


ROOT = Path(__file__).resolve().parents[1]


def _payload(start: float, step: float, count: int = 260, currency: str = "HKD") -> dict:
    start_date = dt.date(2025, 1, 1)
    bars = []
    for index in range(count):
        close = start + step * index
        bars.append(
            {
                "date": (start_date + dt.timedelta(days=index)).isoformat(),
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": 1_000_000 + index,
            }
        )
    return {"meta": {"currency": currency}, "bars": bars}


class InvestmentModelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.model_config = json.loads(
            (ROOT / "config" / "investment_model_v2.json").read_text(encoding="utf-8")
        )
        self.financial = json.loads(
            (ROOT / "config" / "watchlist.json").read_text(encoding="utf-8")
        )["manual_financial_snapshot"]

    def test_hstech_cycle_calculates_relative_strength_and_beta(self) -> None:
        xiaomi = _payload(20, 0.12)
        hstech = _payload(4000, 4.0)
        cycle = calculate_hstech_cycle(
            calculate_price_metrics(xiaomi),
            calculate_price_metrics(hstech),
            xiaomi,
            hstech,
        )
        self.assertEqual(cycle["phase"], "风险偏好扩张")
        self.assertGreaterEqual(cycle["aligned_days"], 250)
        self.assertIsNotNone(cycle["beta_60d"])
        self.assertIsNotNone(cycle["xiaomi_relative_20d_pct"])

    def test_sotp_scenarios_are_ordered_and_transparent(self) -> None:
        result = calculate_sotp(
            self.model_config,
            self.financial,
            fx_rate=1.08,
            current_price_hkd=28.0,
        )
        scenarios = result["scenarios"]
        self.assertLess(scenarios["bear"]["per_share_hkd"], scenarios["base"]["per_share_hkd"])
        self.assertLess(scenarios["base"]["per_share_hkd"], scenarios["bull"]["per_share_hkd"])
        self.assertIn("ai_other", scenarios["base"]["segment_values_rmb_billion"])
        self.assertFalse(result["fx_is_fallback"])

    def test_deep_model_keeps_cloud_and_v3_evidence_gates(self) -> None:
        xiaomi = _payload(20, 0.12)
        hstech = _payload(4000, 4.0)
        tesla = _payload(200, 0.2, currency="USD")
        config = {
            "manual_financial_snapshot": self.financial,
            "investment_model": self.model_config,
        }
        result = build_deep_investment_model(
            config=config,
            price_metrics={
                "xiaomi": calculate_price_metrics(xiaomi),
                "hstech": calculate_price_metrics(hstech),
                "tesla": calculate_price_metrics(tesla),
            },
            chart_payloads={"xiaomi": xiaomi, "hstech": hstech, "tesla": tesla},
            source_statuses=[{"name": "test", "status": "ok"}],
            repos=[],
            classified_news=[],
            hstech_source_status="ok",
            fx_rate=1.08,
            fx_source_status="ok",
        )
        self.assertEqual(len(result["pillars"]), 8)
        self.assertLess(result["pillars"]["ai_cloud_models"]["score"], 70)
        self.assertLess(result["tesla_v3_benchmark"]["met_count"], result["tesla_v3_benchmark"]["total_count"])
        self.assertTrue(any(item["level"] == "gap" for item in result["alerts"]))


if __name__ == "__main__":
    unittest.main()
