from __future__ import annotations

import datetime as dt
import math
from typing import Any


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def finite_number(value: Any) -> float | None:
    """Parse provider numbers without turning missing values into zero."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def clean_dated_bars(bars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep one positive, finite close per ISO trading date, in date order."""
    by_date = {}
    for bar in bars:
        try:
            date = dt.date.fromisoformat(str(bar.get("date") or bar.get("time") or "")[:10]).isoformat()
        except ValueError:
            continue
        close = finite_number(bar.get("close"))
        if close is None or close <= 0:
            continue
        volume = finite_number(bar.get("volume"))
        by_date[date] = {**bar, "date": date, "close": close,
                         "volume": volume if volume is not None and volume >= 0 else None}
    return [by_date[date] for date in sorted(by_date)]


def calculate_price_metrics(chart_payload: dict[str, Any] | None) -> dict[str, Any]:
    if not chart_payload:
        return {"available": False, "reason": "missing chart payload"}
    latest_quote = chart_payload.get("latest_quote")
    if latest_quote:
        price = finite_number(latest_quote.get("price"))
        if price is None or price <= 0:
            return {"available": False, "history_available": False, "reason": "invalid latest quote"}
        return {
            "available": True,
            "history_available": False,
            "last_date": latest_quote.get("date") or latest_quote.get("time_text") or "latest",
            "last_close": price,
            "quote_time": latest_quote.get("quote_time"),
            "quote_time_text": latest_quote.get("time_text"),
            "quote_session": latest_quote.get("quote_session"),
            "date_basis": latest_quote.get("date_basis"),
            "currency": latest_quote.get("currency"),
            "regular_market_price": price,
            "regular_market_time": None,
            "bars": 0,
            "sma20": None,
            "sma50": None,
            "sma200": None,
            "high_52w_close": None,
            "low_52w_close": None,
            "drawdown_from_52w_high_pct": None,
            "distance_from_52w_low_pct": None,
            "price_position_52w": None,
            "return_20d_pct": None,
            "return_60d_pct": None,
            "last_volume": None,
            "avg_volume_65": None,
            "volume_ratio_65d": None,
            "above_sma20": None,
            "above_sma50": None,
            "above_sma200": None,
            "notes": ["latest_quote_only_no_history"],
        }
    bars = clean_dated_bars(chart_payload.get("bars") or [])
    closes = [bar["close"] for bar in bars]
    if len(closes) < 20:
        return {"available": False, "reason": "less than 20 usable bars"}
    last = closes[-1]
    window_start = dt.date.fromisoformat(bars[-1]["date"]) - dt.timedelta(days=365)
    year_closes = [bar["close"] for bar in bars if dt.date.fromisoformat(bar["date"]) >= window_start]
    high_52w = max(year_closes)
    low_52w = min(year_closes)
    sma20 = _mean(closes[-20:])
    sma50 = _mean(closes[-50:]) if len(closes) >= 50 else None
    sma200 = _mean(closes[-200:]) if len(closes) >= 200 else None
    volumes65 = [bar["volume"] for bar in bars[-65:]]
    avg_volume_65 = _mean(volumes65) if len(volumes65) == 65 and all(v is not None for v in volumes65) else None
    last_volume = bars[-1]["volume"]
    price_position_52w = (last - low_52w) / (high_52w - low_52w) if high_52w != low_52w else 0.5
    return {
        "available": True,
        "history_available": True,
        "last_date": bars[-1]["date"],
        "last_close": round(last, 4),
        "currency": (chart_payload.get("meta") or {}).get("currency"),
        "regular_market_price": (chart_payload.get("meta") or {}).get("regularMarketPrice"),
        "regular_market_time": (chart_payload.get("meta") or {}).get("regularMarketTime"),
        "bars": len(closes),
        "sma20": round(sma20, 4),
        "sma50": round(sma50, 4) if sma50 is not None else None,
        "sma200": round(sma200, 4) if sma200 is not None else None,
        "high_52w_close": round(high_52w, 4),
        "low_52w_close": round(low_52w, 4),
        "drawdown_from_52w_high_pct": round((last / high_52w - 1.0) * 100.0, 2),
        "distance_from_52w_low_pct": round((last / low_52w - 1.0) * 100.0, 2),
        "price_position_52w": round(price_position_52w, 4),
        "return_20d_pct": round((last / closes[-21] - 1.0) * 100.0, 2) if len(closes) >= 21 else None,
        "return_60d_pct": round((last / closes[-61] - 1.0) * 100.0, 2)
        if len(closes) >= 61
        else None,
        "last_volume": int(last_volume) if last_volume is not None else None,
        "avg_volume_65": int(avg_volume_65) if avg_volume_65 is not None else None,
        "volume_ratio_65d": round(last_volume / avg_volume_65, 2)
        if last_volume is not None and avg_volume_65
        else None,
        "above_sma20": last >= sma20,
        "above_sma50": last >= sma50 if sma50 is not None else None,
        "above_sma200": last >= sma200 if sma200 is not None else None,
    }


def _mean(values: list[float]) -> float:
    return sum(values) / len(values)


def keyword_hits(text: str, keywords: list[str]) -> list[str]:
    lowered = text.lower()
    return [kw for kw in keywords if kw.lower() in lowered]


def classify_news(news_results: list[dict[str, Any]], keywords: dict[str, list[str]],
                  as_of: dt.datetime | None = None, max_age_days: int = 30) -> list[dict[str, Any]]:
    classified: list[dict[str, Any]] = []
    now = as_of or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.timezone.utc)
    for result in news_results:
        for item in ((result.get("payload") or {}).get("items") or []):
            published = _parse_iso(item.get("published_at"))
            if not published or not dt.timedelta(0) <= now - published <= dt.timedelta(days=max_age_days):
                continue
            text = f"{item.get('title', '')} {item.get('source', '')}"
            tags = {
                name: keyword_hits(text, terms)
                for name, terms in keywords.items()
            }
            if any(tags.values()):
                enriched = dict(item)
                enriched["tags"] = tags
                classified.append(enriched)
    return sorted(_dedupe_news(classified), key=lambda item: _parse_iso(item["published_at"]), reverse=True)


def calculate_a_share_watchlist_metrics(
    watchlist: list[dict[str, Any]],
    quote_payload: dict[str, Any] | None,
    history_payload: dict[str, Any] | None,
    sector_payload: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    quotes = _a_share_quotes_by_code(quote_payload)
    histories = _a_share_history_by_code(history_payload)
    sectors = _a_share_sector_by_code(sector_payload)
    metrics = []
    for stock in watchlist:
        code = stock["code"]
        quote = quotes.get(code, {})
        history = histories.get(code, {})
        sector = sectors.get(code, {})
        bars = history.get("data") or []
        price_metrics = _a_share_price_metrics(bars)
        latest_price = finite_number(quote.get("最新价"))
        if latest_price is not None and latest_price <= 0:
            latest_price = None
        if latest_price is not None:
            price_metrics["last_close"] = latest_price
        holding = stock.get("holding_snapshot") or {}
        cost = finite_number(holding.get("cost"))
        position_pnl_pct = None
        position_market_value = None
        if latest_price is not None and cost:
            position_pnl_pct = round((float(latest_price) / float(cost) - 1.0) * 100.0, 2)
            shares = finite_number(holding.get("shares"))
            if shares is not None:
                position_market_value = round(latest_price * shares, 2)
        score, risk_level, notes = _a_share_stock_score(price_metrics, position_pnl_pct)
        metrics.append(
            {
                "code": code,
                "name": stock.get("name") or sector.get("name") or code,
                "market": stock.get("market"),
                "role": stock.get("role"),
                "theme_tags": stock.get("theme_tags", []),
                "quote_status": (quote.get("状态") or "成功") if latest_price is not None else "缺失/无效",
                "latest_price": latest_price,
                "change_pct": finite_number(quote.get("涨跌幅(%)")),
                "previous_close": finite_number(quote.get("昨收")),
                "industry": sector.get("industry"),
                "source": history.get("source"),
                "history_rows": len(bars),
                "last_date": price_metrics.get("last_date"),
                "high_120d": price_metrics.get("high_120d"),
                "low_120d": price_metrics.get("low_120d"),
                "drawdown_from_120d_high_pct": price_metrics.get("drawdown_from_120d_high_pct"),
                "distance_from_120d_low_pct": price_metrics.get("distance_from_120d_low_pct"),
                "sma20": price_metrics.get("sma20"),
                "sma50": price_metrics.get("sma50"),
                "sma120": price_metrics.get("sma120"),
                "return_20d_pct": price_metrics.get("return_20d_pct"),
                "return_60d_pct": price_metrics.get("return_60d_pct"),
                "volume_ratio_20d": price_metrics.get("volume_ratio_20d"),
                "above_sma20": price_metrics.get("above_sma20"),
                "above_sma50": price_metrics.get("above_sma50"),
                "above_sma120": price_metrics.get("above_sma120"),
                "holding_snapshot": holding,
                "position_pnl_pct": position_pnl_pct,
                "position_market_value": position_market_value,
                "watch_score": score,
                "risk_level": risk_level,
                "notes": notes,
            }
        )
    return metrics


def _a_share_quotes_by_code(payload: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    items = (payload or {}).get("items") or []
    return {str(item.get("代码"))[-6:]: item for item in items if item.get("代码")}


def _a_share_history_by_code(payload: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    results = (payload or {}).get("results") or []
    normalized = {}
    for result in results:
        code = str(result.get("code") or "")[-6:]
        if code:
            normalized[code] = result
    return normalized


def _a_share_sector_by_code(payload: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    items = (payload or {}).get("data") or []
    return {str(item.get("code"))[-6:]: item for item in items if item.get("code") and not item.get("error")}


def _a_share_price_metrics(bars: list[dict[str, Any]]) -> dict[str, Any]:
    bars = clean_dated_bars(bars)
    closes = [bar["close"] for bar in bars]
    if len(closes) < 20:
        return {"history_available": False}
    last = closes[-1]
    high = max(closes[-120:])
    low = min(closes[-120:])
    sma20 = _mean(closes[-20:])
    sma50 = _mean(closes[-50:]) if len(closes) >= 50 else None
    sma120 = _mean(closes[-120:]) if len(closes) >= 120 else None
    volumes = [bar["volume"] for bar in bars[-20:]]
    avg_volume_20 = _mean(volumes) if all(v is not None for v in volumes) else None
    last_volume = bars[-1]["volume"]
    return {
        "history_available": True,
        "last_date": bars[-1].get("time") or bars[-1].get("date"),
        "last_close": round(last, 4),
        "high_120d": round(high, 4),
        "low_120d": round(low, 4),
        "drawdown_from_120d_high_pct": round((last / high - 1.0) * 100.0, 2),
        "distance_from_120d_low_pct": round((last / low - 1.0) * 100.0, 2),
        "sma20": round(sma20, 4),
        "sma50": round(sma50, 4) if sma50 is not None else None,
        "sma120": round(sma120, 4) if sma120 is not None else None,
        "return_20d_pct": round((last / closes[-21] - 1.0) * 100.0, 2) if len(closes) >= 21 else None,
        "return_60d_pct": round((last / closes[-61] - 1.0) * 100.0, 2)
        if len(closes) >= 61
        else None,
        "volume_ratio_20d": round(last_volume / avg_volume_20, 2)
        if last_volume is not None and avg_volume_20
        else None,
        "above_sma20": last >= sma20,
        "above_sma50": last >= sma50 if sma50 is not None else None,
        "above_sma120": last >= sma120 if sma120 is not None else None,
    }


def _a_share_stock_score(
    price_metrics: dict[str, Any], position_pnl_pct: float | None
) -> tuple[float, str, list[str]]:
    if not price_metrics.get("history_available"):
        return 35.0, "数据不足", ["history_missing"]
    score = 50.0
    notes = []
    if price_metrics.get("above_sma20"):
        score += 10
        notes.append("above_sma20")
    else:
        score -= 8
        notes.append("below_sma20")
    if price_metrics.get("above_sma50"):
        score += 12
        notes.append("above_sma50")
    elif price_metrics.get("above_sma50") is False:
        score -= 10
        notes.append("below_sma50")
    if price_metrics.get("above_sma120"):
        score += 10
        notes.append("above_sma120")
    elif price_metrics.get("above_sma120") is False:
        score -= 8
        notes.append("below_sma120")
    drawdown = abs(float(price_metrics.get("drawdown_from_120d_high_pct") or 0))
    if drawdown > 35:
        score -= 12
        notes.append("deep_120d_drawdown")
    elif drawdown < 15:
        score += 5
    if (price_metrics.get("return_20d_pct") or 0) < -12:
        score -= 10
        notes.append("weak_20d_return")
    if (price_metrics.get("volume_ratio_20d") or 0) > 1.6:
        notes.append("volume_spike")
        score += 4 if price_metrics.get("above_sma20") else -4
    if position_pnl_pct is not None:
        if position_pnl_pct < -15:
            score -= 10
            notes.append("position_loss_pressure")
        elif position_pnl_pct > 20:
            score += 4
            notes.append("position_profit_buffer")
    score = round(clamp(score), 1)
    if score >= 68:
        risk_level = "趋势修复"
    elif score >= 52:
        risk_level = "震荡观察"
    elif score >= 40:
        risk_level = "风险观察"
    else:
        risk_level = "防守优先"
    return score, risk_level, notes


def _dedupe_news(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen = set()
    unique = []
    for item in items:
        key = (item.get("title"), item.get("source"))
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def score_monitor(
    config: dict[str, Any],
    xiaomi_price: dict[str, Any],
    tesla_price: dict[str, Any],
    repos: list[dict[str, Any]],
    classified_news: list[dict[str, Any]],
    source_statuses: list[dict[str, Any]],
) -> dict[str, Any]:
    thresholds = config.get("thresholds") or {}
    financial = config.get("manual_financial_snapshot") or {}

    valuation = _score_valuation_window(xiaomi_price, thresholds)
    fundamentals = _score_fundamentals(financial)
    robotics = _score_robotics(config, repos, classified_news)
    tesla = _score_tesla_readthrough(config, tesla_price, classified_news)
    transfer = _score_technology_flow(config, repos, classified_news)
    risk = _score_risk(financial, xiaomi_price, tesla_price, classified_news, source_statuses)

    long_thesis = clamp(
        valuation["score"] * 0.20
        + fundamentals["score"] * 0.25
        + robotics["score"] * 0.25
        + tesla["score"] * 0.15
        + transfer["score"] * 0.15
    )
    confidence = _score_confidence(source_statuses, xiaomi_price, tesla_price)

    stance = _stance(long_thesis, risk["score"], confidence)
    return {
        "long_thesis_score": round(long_thesis, 1),
        "risk_score": round(risk["score"], 1),
        "confidence": round(confidence, 1),
        "stance": stance,
        "modules": {
            "valuation_window": valuation,
            "fundamentals": fundamentals,
            "robotics_signal": robotics,
            "tesla_readthrough": tesla,
            "technology_flow": transfer,
            "risk": risk,
        },
    }


def _score_valuation_window(price: dict[str, Any], thresholds: dict[str, Any]) -> dict[str, Any]:
    if not price.get("available"):
        return {"score": 0.0, "notes": ["price_missing"]}
    if not price.get("history_available", False):
        return {"score": 35.0, "notes": ["latest_price_only_no_valuation_range"]}
    position = float(price["price_position_52w"])
    drawdown = abs(float(price["drawdown_from_52w_high_pct"]))
    volume_ratio = price.get("volume_ratio_65d") or 1.0
    score = (1.0 - position) * 55.0
    if drawdown >= float(thresholds.get("valuation_watch_drawdown_pct", 35)):
        score += 18
    if price.get("above_sma20"):
        score += 8
    if price.get("above_sma50"):
        score += 10
    if price.get("above_sma200"):
        score += 10
    else:
        score -= 8
    if (price.get("return_20d_pct") or 0) < -12:
        score -= 8
    if volume_ratio and volume_ratio > float(thresholds.get("volume_spike_ratio", 1.8)):
        score += 4 if price.get("above_sma20") else -6
    notes = []
    if drawdown >= 50:
        notes.append("deep_drawdown_from_52w_high")
    if not price.get("above_sma200"):
        notes.append("below_200d_trend")
    return {"score": round(clamp(score), 1), "notes": notes}


def _score_fundamentals(financial: dict[str, Any]) -> dict[str, Any]:
    score = 50.0
    notes = []
    ev_margin = financial.get("smart_ev_gross_margin_pct")
    segment_margin = financial.get("smart_ev_ai_new_initiatives_gross_margin_pct")
    revenue_yoy = financial.get("group_revenue_yoy_pct")
    ev_delivery_yoy = financial.get("smart_ev_deliveries_yoy_pct")
    op_loss = financial.get("smart_ev_ai_new_initiatives_operating_loss_rmb_billion")
    buyback = financial.get("share_buyback_program_hkd_billion")
    ai_plan = financial.get("ai_investment_plan_usd_billion")

    if ev_margin is not None and ev_margin >= 18:
        score += 12
        notes.append("ev_gross_margin_above_watchline")
    if segment_margin is not None and segment_margin >= 24:
        score += 8
        notes.append("new_initiatives_segment_margin_high")
    if ev_delivery_yoy is not None and ev_delivery_yoy > 0:
        score += 8
    if revenue_yoy is not None and revenue_yoy < 0:
        score -= min(18, abs(float(revenue_yoy)))
        notes.append("group_revenue_declined_yoy")
    if op_loss is not None and op_loss > 2.0:
        score -= min(14, float(op_loss) * 3)
        notes.append("new_initiatives_operating_loss_material")
    if buyback is not None and buyback >= 10:
        score += 6
        notes.append("large_buyback_support")
    if ai_plan is not None and ai_plan >= 5:
        score += 8
        notes.append("large_ai_investment_plan")
    return {"score": round(clamp(score), 1), "notes": notes}


def _score_robotics(
    config: dict[str, Any], repos: list[dict[str, Any]], news: list[dict[str, Any]]
) -> dict[str, Any]:
    threshold_days = int((config.get("thresholds") or {}).get("robotics_repo_recent_days", 45))
    now = dt.datetime.now(dt.timezone.utc)
    recent_repos = 0
    total_stars = 0
    repo_notes = []
    for repo in repos:
        payload = repo.get("payload") or {}
        total_stars += int(payload.get("stargazers_count") or 0)
        pushed_at = _parse_iso(payload.get("pushed_at"))
        if pushed_at and (now - pushed_at).days <= threshold_days:
            recent_repos += 1
            repo_notes.append(f"{payload.get('full_name')} pushed {payload.get('pushed_at')}")
    xiaomi_robot_news = [
        item
        for item in news
        if item.get("tags", {}).get("xiaomi_capability")
        or "xiaomi" in item.get("title", "").lower()
        or "小米" in item.get("title", "")
    ]
    score = 40 + min(24, recent_repos * 8) + min(16, total_stars / 120) + min(14, len(xiaomi_robot_news) * 2)
    notes = repo_notes[:4]
    if not recent_repos:
        notes.append("no_recent_robotics_repo_push")
    return {
        "score": round(clamp(score), 1),
        "recent_repo_count": recent_repos,
        "total_tracked_repo_stars": total_stars,
        "matched_news_count": len(xiaomi_robot_news),
        "notes": notes,
    }


def _score_tesla_readthrough(
    config: dict[str, Any], tesla_price: dict[str, Any], news: list[dict[str, Any]]
) -> dict[str, Any]:
    score = 45.0
    notes = []
    if tesla_price.get("available"):
        if not tesla_price.get("history_available", False):
            notes.append("TSLA_latest_price_only")
        elif tesla_price.get("above_sma50"):
            score += 8
        else:
            score -= 7
            notes.append("TSLA_below_50d")
        if not tesla_price.get("history_available", False):
            pass
        elif tesla_price.get("above_sma200"):
            score += 10
        else:
            score -= 10
            notes.append("TSLA_below_200d")
        if tesla_price.get("drawdown_from_52w_high_pct") is not None:
            drawdown = abs(float(tesla_price.get("drawdown_from_52w_high_pct", 0)))
            if drawdown > 30:
                score -= 8
                notes.append("TSLA_large_drawdown")
    else:
        notes.append("TSLA_price_missing")
    tesla_hits = [item for item in news if item.get("tags", {}).get("tesla_success")]
    risk_hits = [item for item in tesla_hits if item.get("tags", {}).get("risk")]
    score += min(24, len(tesla_hits) * 3)
    score -= min(18, len(risk_hits) * 4)
    return {
        "score": round(clamp(score), 1),
        "matched_news_count": len(tesla_hits),
        "risk_news_count": len(risk_hits),
        "notes": notes,
    }


def _score_technology_flow(
    config: dict[str, Any], repos: list[dict[str, Any]], news: list[dict[str, Any]]
) -> dict[str, Any]:
    transfer_hits = [item for item in news if item.get("tags", {}).get("technology_flow")]
    xiaomi_repos = [
        repo for repo in repos if (repo.get("payload") or {}).get("full_name", "").startswith("Xiaomi")
    ]
    recent_xiaomi_repos = [
        repo for repo in xiaomi_repos if _is_recent((repo.get("payload") or {}).get("pushed_at"), 60)
    ]
    score = 38 + min(25, len(recent_xiaomi_repos) * 7)
    notes = []
    if transfer_hits:
        notes.append("keyword_hits_are_unverified_leads_not_scoring_evidence")
    if recent_xiaomi_repos:
        notes.append("xiaomi_robotics_repos_active")
    if not transfer_hits:
        notes.append("no_direct_tesla_to_xiaomi_transfer_evidence")
    return {
        "score": round(clamp(score), 1),
        "matched_news_count": len(transfer_hits),
        "recent_xiaomi_repo_count": len(recent_xiaomi_repos),
        "notes": notes,
    }


def _score_risk(
    financial: dict[str, Any],
    xiaomi_price: dict[str, Any],
    tesla_price: dict[str, Any],
    news: list[dict[str, Any]],
    source_statuses: list[dict[str, Any]],
) -> dict[str, Any]:
    score = 35.0
    notes = []
    risk_hits = [item for item in news if item.get("tags", {}).get("risk")]
    score += min(24, len(risk_hits) * 4)
    if financial.get("group_revenue_yoy_pct", 0) < 0:
        score += 8
        notes.append("group_revenue_pressure")
    if financial.get("smart_ev_ai_new_initiatives_operating_loss_rmb_billion", 0) > 2:
        score += 8
        notes.append("new_initiatives_loss_pressure")
    if (
        xiaomi_price.get("available")
        and xiaomi_price.get("history_available", False)
        and not xiaomi_price.get("above_sma200")
    ):
        score += 8
        notes.append("xiaomi_below_200d")
    if (
        tesla_price.get("available")
        and tesla_price.get("history_available", False)
        and not tesla_price.get("above_sma200")
    ):
        score += 5
        notes.append("tesla_readthrough_weak")
    missing_core = [s for s in source_statuses if s["status"] == "missing"]
    if missing_core:
        score += min(12, len(missing_core) * 4)
        notes.append("core_data_missing")
    return {
        "score": round(clamp(score), 1),
        "matched_news_count": len(risk_hits),
        "notes": notes,
    }


def _score_confidence(
    source_statuses: list[dict[str, Any]], xiaomi_price: dict[str, Any], tesla_price: dict[str, Any]
) -> float:
    score = 78.0
    missing_core = [s for s in source_statuses if s["status"] == "missing"]
    optional_missing = [s for s in source_statuses if s["status"] == "optional_missing"]
    cached = [s for s in source_statuses if s["status"] == "ok_cached"]
    fallback = [s for s in source_statuses if s["status"] == "ok_fallback"]
    latest_only = [s for s in source_statuses if s["status"] == "ok_latest_only"]
    score -= len(missing_core) * 12
    score -= len(optional_missing) * 3
    score -= len(cached) * 4
    score -= len(fallback) * 2
    score -= len(latest_only) * 8
    if not xiaomi_price.get("available"):
        score -= 18
    if not tesla_price.get("available"):
        score -= 12
    return clamp(score, 10, 95)


def _stance(long_score: float, risk_score: float, confidence: float) -> str:
    if confidence < 45:
        return "数据不足：先修复行情/新闻源，再判断长期仓位"
    if long_score >= 66 and risk_score < 58:
        return "长期跟踪偏积极：可纳入核心观察池，等待财务和机器人验证"
    if long_score >= 58 and risk_score < 70:
        return "深度观察：逻辑成立但仍需分阶段验证"
    if risk_score >= 70:
        return "风险观察：先看风险释放和趋势修复"
    return "中性观察：故事不弱，但证据还不够"


def _parse_iso(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=dt.timezone.utc)
    except (ValueError, TypeError):
        return None


def _is_recent(value: str | None, days: int) -> bool:
    parsed = _parse_iso(value)
    if not parsed:
        return False
    return 0 <= (dt.datetime.now(dt.timezone.utc) - parsed).total_seconds() <= days * 86400
