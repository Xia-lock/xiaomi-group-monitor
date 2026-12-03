from __future__ import annotations

import datetime as dt
import unittest

from xiaomi_group_monitor.outlook import build_outlook


def snapshot(events=None, *, distinct_support=False):
    days = []
    day = dt.date(2026, 10, 9)
    while len(days) < 65:
        if day.weekday() < 5:
            days.append(day.isoformat())
        day -= dt.timedelta(days=1)
    bars = [{"date": day, "close": 26, "open": 26, "high": 27, "low": 24, "volume": 1000}
            for day in reversed(days)]
    bars[-1]["low"] = 23.58
    if distinct_support:
        bars[-40]["low"] = 22
    return {
        "generated_at": "2026-10-10T06:00:00+00:00",
        "market_history": {"xiaomi": bars, "hstech": bars},
        "price_metrics": {"xiaomi": {"sma20": 26, "sma50": 27, "sma200": 30,
                                      "above_sma20": True, "above_sma50": False, "above_sma200": False}},
        "investment_model": {"cycle": {"phase": "测试阶段"}},
        "reviewed_evidence": {"events": events or []},
    }


def event(event_id, date):
    return {"id": event_id, "date": date}


class OutlookProgressTests(unittest.TestCase):
    def test_monthly_delivery_and_orders_supersede_first_delivery_summary(self):
        result = build_outlook(snapshot([
            event("xiaomi_pengcheng_first_customer_deliveries", "2026-09-12"),
            event("xiaomi_september_2026_deliveries", "2026-10-01"),
            event("xiaomi_pengcheng_first_month_orders", "2026-10-07"),
        ]))
        for text in (result["summary"], result["horizons"][2]["assessment"]):
            self.assertIn("交付超过4万辆", text)
            self.assertIn("澎程超过1万辆", text)
            self.assertIn("锁单超过7万辆", text)
            self.assertIn("锁单不等于交付或收入", text)
            self.assertNotIn("首批澎程交付已有媒体报道", text)
        self.assertIn("实际交付", result["horizons"][2]["upside_trigger"])

    def test_latest_month_is_shown_without_inventing_growth_between_lower_bounds(self):
        data=snapshot([event("xiaomi_october_2026_deliveries", "2026-11-01"),event("xiaomi_november_2026_deliveries", "2026-12-01")])
        data["generated_at"]="2026-12-03T07:00:00+00:00"
        result=build_outlook(data)
        text=result["horizons"][2]["assessment"]
        self.assertIn("11月全系汽车交付超过5万辆",text)
        self.assertIn("不能据此断言环比增长",text)
        self.assertNotIn("高于9月披露",text)

    def test_order_only_evidence_does_not_invent_monthly_deliveries(self):
        result = build_outlook(snapshot([event("xiaomi_pengcheng_first_month_orders", "2026-10-07")]))
        self.assertIn("锁单超过7万辆", result["summary"])
        self.assertNotIn("交付超过4万辆", result["summary"])

    def test_future_events_do_not_override_existing_observation(self):
        result = build_outlook(snapshot([
            event("xiaomi_pengcheng_first_customer_deliveries", "2026-09-12"),
            event("xiaomi_september_2026_deliveries", "2026-10-11"),
            event("xiaomi_pengcheng_first_month_orders", "2026-10-11"),
        ]))
        self.assertIn("2026-09-12首批澎程交付", result["summary"])
        self.assertNotIn("超过7万辆", result["summary"])
        self.assertNotIn("超过4万辆", result["summary"])

    def test_equal_support_is_one_threshold_not_a_second_downside_target(self):
        result = build_outlook(snapshot())
        condition = result["scenarios"][2]["condition"]
        self.assertEqual(condition.count("23.58"), 1)
        self.assertIn("重合", condition)
        self.assertNotIn("再向", condition)

    def test_distinct_support_retains_two_separate_thresholds(self):
        result = build_outlook(snapshot(distinct_support=True))
        condition = result["scenarios"][2]["condition"]
        self.assertIn("HK$23.58", condition)
        self.assertIn("HK$22.00", condition)
        self.assertIn("再向", condition)


if __name__ == "__main__":
    unittest.main()
