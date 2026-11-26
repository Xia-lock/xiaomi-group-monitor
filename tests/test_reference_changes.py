import copy
import json
from pathlib import Path
import unittest

from xiaomi_group_monitor.export_html import public_payload
from xiaomi_group_monitor.reference_changes import build_reference_changes


ROOT = Path(__file__).resolve().parents[1]
WEIGHTS = {
    "hstech_cycle": 0.10, "core_devices": 0.18, "ecosystem_aiot": 0.14,
    "ev_manufacturing": 0.18, "ai_cloud_models": 0.14, "vla_data_loop": 0.14,
    "supply_chain": 0.06, "tesla_v3_readthrough": 0.06,
}


def snapshot(day="2026-11-06"):
    return {
        "outlook": {"today": {"market_date": day}, "technical": {}},
        "investment_model": {"weights": dict(WEIGHTS), "valuation": {}, "cycle": {}},
        "price_metrics": {"xiaomi": {"last_date": day}},
        "config": {"manual_financial_snapshot": {"period": "2026 Q2"}},
        "scores": {"modules": {key: {"score": 50} for key in WEIGHTS}},
    }


def lookup(comparison, group, label):
    rows = [row for row in comparison["rows"] if (row["group"], row["label"]) == (group, label)]
    if len(rows) != 1:
        raise AssertionError(f"Expected one row, got {len(rows)}: {group}/{label}")
    return rows[0]


class ReferenceChangesTests(unittest.TestCase):
    def test_public_values_dates_and_units_use_each_reference_not_query_time(self):
        before, after = snapshot("2026-10-23"), snapshot("2026-11-06")
        after["generated_at"] = "2026-11-07T20:00:00Z"
        before["price_metrics"]["xiaomi"]["last_close"] = 25
        after["price_metrics"]["xiaomi"]["last_close"] = 30
        before["price_metrics"]["tesla"] = {"last_date": "2026-10-22", "last_close": 250}
        after["price_metrics"]["tesla"] = {"last_date": "2026-11-05", "last_close": 240}
        before["outlook"]["today"]["change_pct"], after["outlook"]["today"]["change_pct"] = 1, 2.25
        before["scores"]["modules"]["core_devices"]["score"] = 45
        after["investment_model"]["weights"]["core_devices"] = 0.185
        result = build_reference_changes(before, after)
        self.assertEqual((result["previous_date"], result["current_date"]), ("2026-10-23", "2026-11-06"))
        quote = lookup(result, "行情", "小米收盘")
        self.assertEqual((quote["before"], quote["after"], quote["unit"]), ("25", "30", "港元"))
        self.assertIn("+5 港元", quote["change"])
        self.assertIn("+20.00%", quote["change"])
        us_quote = lookup(result, "行情", "Tesla收盘")
        self.assertIn("2026-10-22", us_quote["note"])
        self.assertIn("2026-11-05", us_quote["note"])
        self.assertEqual(us_quote["unit"], "美元")
        self.assertIn("-10 美元", us_quote["change"])
        change = lookup(result, "行情", "当日涨幅")
        self.assertEqual((change["unit"], change["change"]), ("%", "+1.25 个百分点"))
        device = lookup(result, "评分", "手机/核心设备")
        self.assertEqual((device["unit"], device["change"]), ("分", "+5 分"))
        self.assertIn("18.5%", device["note"])

    def test_missing_or_non_numeric_never_becomes_zero_and_zero_base_is_not_a_return(self):
        before, after = snapshot(), snapshot()
        before["scores"].update(long_thesis_score=None, risk_score=False, confidence=float("nan"))
        after["scores"].update(long_thesis_score=0, risk_score="0", confidence=float("inf"))
        before["price_metrics"]["xiaomi"]["last_close"] = 0
        after["price_metrics"]["xiaomi"]["last_close"] = 2
        result = build_reference_changes(before, after)
        for label, last in (("综合评分", "0"), ("风险观察分", "未取得"), ("数据覆盖分", "未取得")):
            row = lookup(result, "评分", label)
            self.assertEqual((row["before"], row["after"], row["change"]), ("未取得", last, "不可比"))
        self.assertEqual(lookup(result, "行情", "小米收盘")["change"], "+2 港元")
        json.dumps(result, allow_nan=False)

    def test_legacy_missing_invalid_or_zero_weight_is_safe_and_distinguishable(self):
        before, after = {}, snapshot()
        for invalid in (None, "0.18", False, float("nan"), float("inf")):
            with self.subTest(weight=invalid):
                after["investment_model"]["weights"]["core_devices"] = invalid
                note = lookup(build_reference_changes(before, after), "评分", "手机/核心设备")["note"]
                self.assertNotIn("0%", note)
                self.assertRegex(note, r"未|缺|待|未知")
        after["investment_model"]["weights"]["core_devices"] = 0
        self.assertIn("0%", lookup(build_reference_changes(before, after), "评分", "手机/核心设备")["note"])
        no_data = build_reference_changes({}, {})
        self.assertTrue(all(row["change"] == "不可比" for row in no_data["rows"]))

    def test_high_precision_inputs_and_explicit_allowlist_survive_python_share_projection(self):
        before, after = snapshot("2026-10-23"), snapshot()
        for data, shares, cash, fx, atr in ((before, 25.123451, 101.2345, 1.10112, 0.971),
                                            (after, 25.123456, 101.2347, 1.10114, 0.975)):
            data["config"]["manual_financial_snapshot"].update(
                diluted_shares_billion=shares, cash_resources_rmb_billion=cash,
                smart_ev_deliveries=104199, private_account_balance="ONLY_PRIVATE_CONFIG")
            data["investment_model"]["valuation"]["fx_hkd_per_rmb"] = fx
            data["outlook"]["technical"]["atr14"] = atr
            data["scores"]["modules"]["not_a_pillar"] = {"score": "ONLY_PRIVATE_PILLAR"}
            data["unexpected"] = {"holdings": "ONLY_PRIVATE_POSITION"}
        original = copy.deepcopy(after)
        result = build_reference_changes(before, after)
        self.assertEqual(after, original)
        shares = lookup(result, "财务与经营底稿", "加权平均摊薄股数")
        self.assertEqual((shares["before"], shares["after"], shares["unit"], shares["change"]),
                         ("25.123451", "25.123456", "十亿股", "+0.000005 十亿股"))
        cash = lookup(result, "财务与经营底稿", "现金资源（非可分配净现金）")
        self.assertEqual((cash["after"], cash["change"]), ("101.2347", "+0.0002 十亿元人民币"))
        self.assertEqual(lookup(result, "估值", "人民币兑港元")["change"], "+0.00002 港元/人民币")
        self.assertEqual(lookup(result, "技术与相对强弱", "ATR(14)")["change"], "+0.004 港元")
        delivery = lookup(result, "财务与经营底稿", "季度汽车交付")
        self.assertEqual((delivery["after"], delivery["unit"], delivery["change"]), ("104,199", "辆", "未变"))
        self.assertIn("2026 Q2", delivery["note"])
        self.assertNotIn("ONLY_PRIVATE", json.dumps(result, ensure_ascii=False))
        result["internal"] = "ONLY_PRIVATE_REFERENCE"
        shares["source_response"] = {"credentials": "ONLY_PRIVATE_RESPONSE"}
        after["reference_changes"] = result
        safe = public_payload(ROOT, after)["snapshot"]["reference_changes"]
        self.assertNotIn("ONLY_PRIVATE", json.dumps(safe, ensure_ascii=False))
        self.assertEqual(len(safe["rows"]), len(result["rows"]))
        self.assertEqual(lookup(safe, "财务与经营底稿", "加权平均摊薄股数")["after"], "25.123456")


if __name__ == "__main__":
    unittest.main()
