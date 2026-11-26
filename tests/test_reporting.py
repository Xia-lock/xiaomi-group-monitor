from __future__ import annotations

import unittest

from xiaomi_group_monitor.reporting import render_daily_report


class ReportingTests(unittest.TestCase):
    def test_report_contains_risk_disclaimer(self) -> None:
        snapshot = {
            "run_date": "2026-08-03",
            "generated_at": "2026-08-03T10:00:00+00:00",
            "config": {
                "manual_financial_snapshot": {
                    "period": "2026 Q1",
                    "as_of": "2026-05-26",
                    "group_revenue_rmb_billion": 99.1,
                    "group_revenue_yoy_pct": -10.9,
                    "smart_ev_ai_new_initiatives_revenue_rmb_billion": 19.9,
                    "smart_ev_ai_new_initiatives_revenue_yoy_pct": 6.9,
                    "smart_ev_deliveries": 80856,
                    "smart_ev_gross_margin_pct": 20.1,
                    "smart_ev_ai_new_initiatives_gross_margin_pct": 25.2,
                    "smart_ev_ai_new_initiatives_operating_loss_rmb_billion": 3.1,
                    "share_buyback_program_hkd_billion": 20.0,
                    "ai_investment_plan_usd_billion": 8.7,
                    "source_urls": [],
                }
            },
            "scores": {
                "stance": "深度观察",
                "long_thesis_score": 61.0,
                "risk_score": 58.0,
                "confidence": 78.0,
                "modules": {
                    key: {"score": 50, "notes": []}
                    for key in [
                        "valuation_window",
                        "fundamentals",
                        "robotics_signal",
                        "tesla_readthrough",
                        "technology_flow",
                        "risk",
                    ]
                },
            },
            "price_metrics": {"xiaomi": {"available": False}, "tesla": {"available": False}},
            "a_share_watchlist": [
                {
                    "name": "昊志机电",
                    "code": "300503",
                    "latest_price": 60.0,
                    "change_pct": 1.2,
                    "risk_level": "震荡观察",
                }
            ],
            "classified_news": [],
            "github_repos": [],
            "source_statuses": [],
        }
        report = render_daily_report(snapshot)
        self.assertIn("不构成投资建议", report)
        self.assertIn("长期持有验证条件", report)
        self.assertIn("A股观察池", report)


if __name__ == "__main__":
    unittest.main()
