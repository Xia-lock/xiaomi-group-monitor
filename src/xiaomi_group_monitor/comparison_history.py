"""A flat retrospective comparison contract; no fetching or historical re-scoring."""
from __future__ import annotations

import bisect
import datetime as dt
import math
from typing import Any
from urllib.parse import urlsplit
from .trading_calendar import (
    HK, HK_CLOSE_CHECKPOINT as CLOSE_CHECKPOINT, hk_calendar_metadata,
    hk_completed_session, hk_sessions_between, is_hk_trading_day,
)
from .snapshot_time import assessment_time


def _date(value: Any) -> dt.date | None:
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        return None


def _instant(value: Any) -> dt.datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone(HK) if parsed.tzinfo is not None else None
    except ValueError:
        return None


def _positive(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
        return number if math.isfinite(number) and number > 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _completed_cutoff(instant: dt.datetime) -> dt.date:
    return hk_completed_session(instant)


def _weekdays_between(start: dt.date, end: dt.date) -> list[str]:
    # Legacy field name retained; known HK holidays no longer count as missing bars.
    return [day.isoformat() for day in hk_sessions_between(start, end - dt.timedelta(days=1))]


def _url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
        return value if parsed.scheme in {"http", "https"} and parsed.netloc and not parsed.username and not parsed.password else None
    except ValueError:
        return None


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _texts(value: Any) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def _source(snapshot: dict, asset: str) -> dict:
    name = "yahoo_chart:1810.HK" if asset == "xiaomi" else "hstech_benchmark"
    source = next((s for s in snapshot.get("source_statuses", []) if isinstance(s, dict) and s.get("name") == name), {})
    payload = source.get("payload") or {}
    meta = payload.get("meta") or {}
    return {
        "name": source.get("name"), "source_url": _url(source.get("source_url")),
        "fetched_at": _text(source.get("fetched_at")),
        "adjustment": _text(meta.get("adjustment") or payload.get("adjustment")),
        "symbol": _text(meta.get("symbol")), "is_proxy": source.get("status") == "ok_proxy",
    }


def _series(snapshot: dict, asset: str, cutoff: dt.date | None, warnings: list[str]) -> dict[str, float | None]:
    rows = (snapshot.get("market_history") or {}).get(asset) or []
    result: dict[str, float | None] = {}
    conflicts: set[str] = set()
    invalid = future = 0
    for row in rows:
        day = _date(row.get("date")) if isinstance(row, dict) else None
        if day is None or not is_hk_trading_day(day):
            invalid += 1
            continue
        if cutoff is not None and day > cutoff:
            future += 1
            continue
        key = day.isoformat()
        close = _positive(row.get("close"))
        if key in result and result[key] != close:
            conflicts.add(key)
        result[key] = close
    for day in conflicts:
        result[day] = None
    if invalid:
        warnings.append(f"{asset} 排除 {invalid} 条无效日期、周末或已核验休市日日线。")
    if future:
        warnings.append(f"{asset} 排除 {future} 条晚于快照完整收盘截点的日线。")
    if conflicts:
        warnings.append(f"{asset} 有 {len(conflicts)} 个日期存在冲突收盘，保留空值并断线。")
    return result


def _event(event: dict, as_of: dt.datetime | None, index: int) -> dict:
    date = _date(event.get("date"))
    occurred = _instant(event.get("occurred_at"))
    if date is None and occurred is not None:
        date = occurred.date()
    discovered_raw = _text(event.get("discovered_at"))
    discovered = _instant(discovered_raw)
    discovered_day = discovered.date() if discovered is not None else _date(discovered_raw)
    published_raw = _text(event.get("published_at"))
    published = _instant(published_raw)
    publication_day = _date(event.get("publication_date")) or (published.date() if published is not None else _date(published_raw))
    knowledge = "discovery_unknown"
    if as_of is not None and ((date is not None and date > as_of.date()) or (discovered is not None and discovered > as_of) or (discovered_day is not None and discovered_day > as_of.date()) or (published is not None and published > as_of)):
        knowledge = "future"
    elif discovered_day is not None and date is not None and discovered_day > date:
        knowledge = "discovered_later"
    elif discovered is not None and as_of is not None and discovered <= as_of:
        knowledge = "known_by_snapshot"
    elif discovered_day is not None:
        knowledge = "discovery_day_only"
    urls = []
    for field in ("supporting_source_urls", "supporting_sources", "supporting_source"):
        values = event.get(field)
        if not isinstance(values, list):
            values = [values]
        for item in values:
            link = _url(item.get("url") if isinstance(item, dict) else item)
            if link and link not in urls:
                urls.append(link)
    return {
        "id": _text(event.get("id")) or f"reviewed-event-{index}",
        "date": date.isoformat() if date else None,
        "occurred_at": occurred.isoformat() if occurred is not None else None,
        "published_at": published_raw, "publication_date": publication_day.isoformat() if publication_day else None,
        "discovered_at": discovered_raw,
        "date_precision": "timestamp" if occurred is not None else "day" if date is not None else "unknown",
        "discovery_precision": "timestamp" if discovered is not None else "day" if discovered_day else "unknown",
        "title": _text(event.get("title")), "summary": _text(event.get("summary")),
        "investment_implication": _text(event.get("investment_implication")),
        "source_url": _url(event.get("source_url")), "supporting_source_urls": urls,
        "source_type": _text(event.get("source_type")), "verification_status": _text(event.get("verification_status")),
        "knowledge_status": knowledge, "retrospective": True,
    }


def build_comparison_history(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Project source-backed daily prices and archived scores into a safe timeline.

    16:10 HKT is an explicit conservative completion checkpoint, not a claimed
    exchange timestamp. No same-day close is matched before that checkpoint.
    Current historical price revisions are distinct from archived score inputs.
    """
    warnings: list[str] = []
    as_of = _instant(snapshot.get("generated_at"))
    assessment = assessment_time(snapshot).astimezone(HK) if as_of is not None else None
    cutoff = _completed_cutoff(assessment) if assessment is not None else None
    if as_of is None:
        warnings.append("快照缺少带时区的生成时间，无法核验全局行情截点；查询配对仍逐条检查时间。")
    prices = {asset: _series(snapshot, asset, cutoff, warnings) for asset in ("xiaomi", "hstech")}
    dates = sorted(set(prices["xiaomi"]) | set(prices["hstech"]))
    sessions = []
    segment = {"xiaomi": 0, "hstech": 0}
    prior_valid = {"xiaomi": False, "hstech": False}
    previous_day = None
    for date in dates:
        day = dt.date.fromisoformat(date)
        gap = _weekdays_between(previous_day, day) if previous_day is not None else []
        row = {"date": date, "close_at": dt.datetime.combine(day, CLOSE_CHECKPOINT, HK).isoformat(),
               "close_at_basis": "conservative_16:10_HKT", "gap_before_weekdays": gap}
        for asset in prices:
            close = prices[asset].get(date)
            if close is not None and (not prior_valid[asset] or gap):
                segment[asset] += 1
            row[f"{asset}_close"] = close
            row[f"{asset}_segment_id"] = f"{asset}-{segment[asset]}" if close is not None else None
            prior_valid[asset] = close is not None
        sessions.append(row)
        previous_day = day
    source = {asset: _source(snapshot, asset) for asset in prices}
    for asset in prices:
        if not prices[asset]:
            warnings.append(f"{asset} 缺少连续日线，不以单次报价补成历史曲线。")
        if not source[asset]["source_url"]:
            warnings.append(f"{asset} 历史仅能追溯到当前快照，缺少可公开的来源链接。")
    queries = []
    markers = []
    records = (snapshot.get("score_history") or {}).get("records") or []
    for record in records:
        if not isinstance(record, dict):
            continue
        query_at = _instant(record.get("generated_at"))
        query = {"run_id": _text(record.get("run_id")), "generated_at": _text(record.get("generated_at")),
                 "assessment_as_of": _text(record.get("assessment_as_of")),
                 "report_kind": _text(record.get("report_kind")),
                 "query_date_hkt": query_at.date().isoformat() if query_at else None,
                 "completed_session_cutoff": None, "price_date": None, "lag_calendar_days": None,
                 "lag_weekdays": None, "xiaomi_close": None, "hstech_close": None,
                 "alignment_status": "invalid_query_time", "recorded_market_date": _text(record.get("market_date")),
                 "recorded_price": _positive(record.get("price"))}
        if query_at is not None:
            record_assessment = assessment_time(record).astimezone(HK)
            query_cutoff = _completed_cutoff(record_assessment)
            query["completed_session_cutoff"] = query_cutoff.isoformat()
            pos = bisect.bisect_right(dates, query_cutoff.isoformat()) - 1
            query["alignment_status"] = "before_history" if pos < 0 else "matched"
            if as_of is not None and query_at > as_of:
                query["alignment_status"] = "future_query"
                pos = -1
            if pos >= 0:
                price_day = dt.date.fromisoformat(dates[pos])
                query.update(price_date=dates[pos], lag_calendar_days=(query_at.date() - price_day).days,
                             lag_weekdays=len(_weekdays_between(price_day, query_cutoff + dt.timedelta(days=1))))
                for asset in prices:
                    query[f"{asset}_close"] = prices[asset].get(dates[pos])
                if query["xiaomi_close"] is None or query["hstech_close"] is None:
                    query["alignment_status"] = "missing_pair"
        queries.append(query)
        if record.get("break_before") or record.get("version_changed") or record.get("metric_breaks"):
            changes = _texts(record.get("change_notes"))
            reasons = _texts(record.get("break_reasons"))
            marker = {
                "id": f"model-{record.get('run_id', len(markers))}", "run_id": _text(record.get("run_id")),
                "generated_at": _text(record.get("generated_at")), "date": query["query_date_hkt"],
                "model_version": _text(record.get("model_version")),
                "title": "；".join(changes) or ("历史评分起点" if reasons == ["首个历史记录"] else "评分口径或测量调整"),
                "change_notes": changes, "break_reasons": reasons,
                "metric_breaks": _texts(record.get("metric_breaks")),
                "measurement_change_notes": _texts(record.get("measurement_change_notes")),
                "comparable_group_id": _text(record.get("comparable_group_id")), "segment_id": _text(record.get("segment_id")),
            }
            markers.append(marker)
    queries.sort(key=lambda row: (_instant(row["generated_at"]) or dt.datetime.min.replace(tzinfo=HK), row["run_id"] or ""))
    markers.sort(key=lambda row: (_instant(row["generated_at"]) or dt.datetime.min.replace(tzinfo=HK), row["id"]))
    events = [_event(event, as_of, i) for i, event in enumerate((snapshot.get("reviewed_evidence") or {}).get("events") or []) if isinstance(event, dict)]
    events.sort(key=lambda event: (event["date"] or "9999", event["id"]))
    calendar = hk_calendar_metadata(*([as_of.date()] if as_of else []),
                                    *(dt.date.fromisoformat(day) for day in dates),
                                    *(_instant(row["generated_at"]).date() for row in queries if _instant(row["generated_at"]) is not None))
    return {
        "schema_version": 1, "as_of": snapshot.get("generated_at"), "assessment_as_of": snapshot.get("assessment_as_of"), "market_timezone": "Asia/Hong_Kong",
        "calendar": calendar,
        "market_sessions": sessions, "price_sources": source, "query_points": queries,
        "events": events, "model_markers": markers, "warnings": warnings,
        "notes": [
            "这是历史回顾，不是预测回测；评分保持查询时的留存值，价格来自当前快照中的连续历史，可能因复权或数据修订而变化。",
            "查询参考价仅匹配查询时已完成的最近观测收盘；与当时实际评分输入的 recorded_market_date / recorded_price 分开，不声明当时已取得该价格。",
            "完整收盘保守按香港时间16:10判断；close_at为对齐检查点，不是数据商提供的真实撮合时刻。" + calendar["note"],
            "缺值不填0、不前向补价；已核验2026港股休市日不作为缺行情断线，其他预计交易日间隔保守断线。未覆盖年份可能包含假日，不直接判为数据丢失；gap_before_weekdays/lag_weekdays为兼容旧字段名。",
            "只有日期的新闻不代表盘前已知；published_at是刊发时间，discovered_at是本系统发现/补录时间，缺失不臆造。补录事件不倒填历史评分，也不证明当日涨跌因果。",
            "模型标记对应首次留存该版本或口径的查询时点，不等于代码部署时间；仅数据可用性口径变化不代表投资判断变化。",
            "如将价格归一到100，应使用当前可见范围内首个两者同时有效的收盘；评分仍为原始0–100分，不与价格归一收益混为同一指标。",
        ],
    }
