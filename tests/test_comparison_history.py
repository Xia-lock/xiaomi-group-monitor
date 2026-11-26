from __future__ import annotations

import copy
import json
import unittest

from xiaomi_group_monitor.comparison_history import build_comparison_history


def snapshot():
    return {
        "generated_at": "2026-10-11T10:00:00+08:00",
        "market_history": {
            "xiaomi": [{"date": "2026-10-08", "close": 23.66}, {"date": "2026-10-09", "close": 25.96}],
            "hstech": [{"date": "2026-10-08", "close": 4073.38}, {"date": "2026-10-09", "close": 4197.84}],
        },
        "source_statuses": [
            {"name": "yahoo_chart:1810.HK", "source_url": "https://example.com/stock", "fetched_at": "2026-10-11T00:00:00Z", "payload": {"meta": {"adjustment": "unadjusted", "symbol": "1810.HK"}}},
            {"name": "hstech_benchmark", "source_url": "https://example.com/index", "payload": {"adjustment": "index_points", "meta": {"symbol": "^HSTECH"}}},
        ],
        "score_history": {"records": []}, "reviewed_evidence": {"events": []},
    }


def query(run_id, generated_at, **extra):
    return {"run_id": run_id, "generated_at": generated_at, "long_thesis_score": 61.2, "price": 23.66, "market_date": "2026-10-08", **extra}


class ComparisonHistoryTests(unittest.TestCase):
    def test_morning_and_auction_boundary_never_use_later_same_day_close(self):
        data = snapshot()
        data["score_history"]["records"] = [query("morning", "2026-10-09T01:00:00Z"), query("auction", "2026-10-09T16:09:59+08:00"), query("closed", "2026-10-09T16:10:00+08:00")]
        points = build_comparison_history(data)["query_points"]
        self.assertEqual([p["price_date"] for p in points], ["2026-10-08", "2026-10-08", "2026-10-09"])
        self.assertEqual([p["xiaomi_close"] for p in points], [23.66, 23.66, 25.96])
        self.assertEqual(points[2]["recorded_market_date"], "2026-10-08")
        self.assertEqual(points[2]["recorded_price"], 23.66)

    def test_weekend_uses_friday_and_records_calendar_lag(self):
        data = snapshot()
        data["score_history"]["records"] = [query("weekend", "2026-10-11T01:00:00+08:00")]
        point = build_comparison_history(data)["query_points"][0]
        self.assertEqual(point["price_date"], "2026-10-09")
        self.assertEqual(point["completed_session_cutoff"], "2026-10-09")
        self.assertEqual(point["lag_calendar_days"], 2)
        self.assertEqual(point["lag_weekdays"], 0)

    def test_snapshot_before_close_excludes_later_bar_and_future_query(self):
        data = snapshot()
        data["generated_at"] = "2026-10-09T10:00:00+08:00"
        data["score_history"]["records"] = [query("future", "2026-10-10T00:00:00+08:00")]
        result = build_comparison_history(data)
        self.assertEqual([s["date"] for s in result["market_sessions"]], ["2026-10-08"])
        self.assertEqual(result["query_points"][0]["alignment_status"], "future_query")
        self.assertIsNone(result["query_points"][0]["price_date"])

    def test_missing_one_price_remains_null_and_next_valid_point_new_segment(self):
        data = snapshot()
        data["market_history"]["xiaomi"].insert(0, {"date": "2026-10-07", "close": 23.94})
        data["market_history"]["hstech"].insert(0, {"date": "2026-10-07", "close": 4194.49})
        data["market_history"]["xiaomi"].pop(1)
        data["score_history"]["records"] = [query("missing", "2026-10-08T17:00:00+08:00")]
        result = build_comparison_history(data)
        rows = result["market_sessions"]
        self.assertIsNone(rows[1]["xiaomi_close"])
        self.assertIsNone(rows[1]["xiaomi_segment_id"])
        self.assertNotEqual(rows[0]["xiaomi_segment_id"], rows[2]["xiaomi_segment_id"])
        self.assertEqual(rows[0]["hstech_segment_id"], rows[2]["hstech_segment_id"])
        point = result["query_points"][0]
        self.assertEqual(point["price_date"], "2026-10-08")
        self.assertEqual(point["alignment_status"], "missing_pair")
        self.assertIsNone(point["xiaomi_close"])

    def test_unobserved_weekday_breaks_both_series_without_synthetic_rows(self):
        data = snapshot()
        for asset in data["market_history"]:
            data["market_history"][asset][0]["date"] = "2026-10-07"
        rows = build_comparison_history(data)["market_sessions"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["gap_before_weekdays"], ["2026-10-08"])
        self.assertNotEqual(rows[0]["xiaomi_segment_id"], rows[1]["xiaomi_segment_id"])

    def test_invalid_close_and_conflicting_duplicates_not_repaired_or_zero_filled(self):
        data = snapshot()
        data["market_history"]["xiaomi"] += [{"date": "2026-10-09", "close": 99}, {"date": "2026-10-07", "close": float("nan")}, {"date": "2026-10-06", "close": 0}, {"date": "bad", "close": 20}]
        result = build_comparison_history(data)
        rows = {r["date"]: r for r in result["market_sessions"]}
        self.assertIsNone(rows["2026-10-09"]["xiaomi_close"])
        self.assertIsNone(rows["2026-10-07"]["xiaomi_close"])
        self.assertIsNone(rows["2026-10-06"]["xiaomi_close"])
        json.dumps(result, allow_nan=False)
        self.assertEqual(len(result["warnings"]), 2)

    def test_before_history_or_ambiguous_query_time_does_not_backfill(self):
        data = snapshot()
        data["score_history"]["records"] = [query("early", "2026-10-01T17:00:00+08:00"), query("naive", "2026-10-09T17:00:00")]
        points = {p["run_id"]: p for p in build_comparison_history(data)["query_points"]}
        self.assertEqual(points["early"]["alignment_status"], "before_history")
        self.assertEqual(points["naive"]["alignment_status"], "invalid_query_time")
        self.assertTrue(all(p["price_date"] is None for p in points.values()))

    def test_events_keep_occurrence_discovery_and_publication_separate(self):
        data = snapshot()
        data["reviewed_evidence"]["events"] = [
            {"id": "late", "date": "2026-10-07", "discovered_at": "2026-10-11", "published_at": "2026-10-08T17:58:00+08:00", "title": "Late addition", "source_url": "https://example.com/news"},
            {"id": "day", "date": "2026-10-09", "title": "Day only", "observed_date": "2026-10-09"},
            {"id": "future", "date": "2026-10-12", "title": "Planned"},
        ]
        events = {e["id"]: e for e in build_comparison_history(data)["events"]}
        self.assertEqual(events["late"]["date"], "2026-10-07")
        self.assertEqual(events["late"]["discovered_at"], "2026-10-11")
        self.assertEqual(events["late"]["knowledge_status"], "discovered_later")
        self.assertEqual(events["late"]["date_precision"], "day")
        self.assertIsNone(events["late"]["occurred_at"])
        self.assertIsNone(events["day"]["discovered_at"])
        self.assertEqual(events["day"]["knowledge_status"], "discovery_unknown")
        self.assertEqual(events["future"]["knowledge_status"], "future")

    def test_same_day_discovery_without_time_not_claimed_known_by_query(self):
        data = snapshot()
        data["reviewed_evidence"]["events"] = [{"id": "day", "date": "2026-10-11", "discovered_at": "2026-10-11"}, {"id": "exact", "occurred_at": "2026-10-09T18:00:00+08:00", "discovered_at": "2026-10-09T19:00:00+08:00"}]
        events = {e["id"]: e for e in build_comparison_history(data)["events"]}
        self.assertEqual(events["day"]["knowledge_status"], "discovery_day_only")
        self.assertEqual(events["exact"]["knowledge_status"], "known_by_snapshot")
        self.assertEqual(events["exact"]["date_precision"], "timestamp")

    def test_model_markers_preserve_change_time_and_only_measurement_break(self):
        data = snapshot()
        data["score_history"]["records"] = [query("version", "2026-10-10T16:49:32Z", version_changed=True, model_version="2.1.3", change_notes=["2.1.2 → 2.1.3"], metric_breaks=["confidence"], measurement_change_notes=["Date parsing only"], comparable_group_id="same", segment_id="segment-4")]
        marker = build_comparison_history(data)["model_markers"][0]
        self.assertEqual(marker["generated_at"], "2026-10-10T16:49:32Z")
        self.assertEqual(marker["date"], "2026-10-11")
        self.assertEqual(marker["metric_breaks"], ["confidence"])

    def test_no_input_mutation_raw_score_recalculation_or_private_payload(self):
        data = snapshot()
        data["config"] = {"private": "private-config"}
        data["a_share_watchlist"] = [{"name": "private-holding"}]
        data["source_statuses"][0]["error"] = "/Users/private/error"
        data["score_history"]["records"] = [query("one", "2026-10-11T01:00:00+08:00", long_thesis_score=None)]
        data["reviewed_evidence"]["events"] = [{"date": "2026-10-09", "source_url": "javascript:alert(1)", "access_note": "private-access", "supporting_sources": ["https://example.com/public", "file:///private/file"]}]
        before = copy.deepcopy(data)
        result = build_comparison_history(data)
        self.assertEqual(data, before)
        text = json.dumps(result)
        self.assertNotIn("private", text)
        self.assertNotIn("javascript:", text)
        self.assertEqual(result["events"][0]["supporting_source_urls"], ["https://example.com/public"])

    def test_missing_history_stays_empty_and_proxy_identity_is_explicit(self):
        data = snapshot()
        data["market_history"] = {}
        data["source_statuses"][1]["status"] = "ok_proxy"
        data["source_statuses"][1]["payload"]["meta"]["symbol"] = "3033.HK"
        data["price_metrics"] = {"xiaomi": {"last_close": 25.96}}
        result = build_comparison_history(data)
        self.assertEqual(result["market_sessions"], [])
        self.assertTrue(result["price_sources"]["hstech"]["is_proxy"])
        self.assertEqual(result["price_sources"]["hstech"]["symbol"], "3033.HK")
        self.assertEqual(len(result["warnings"]), 2)


if __name__ == "__main__":
    unittest.main()
