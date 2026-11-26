from __future__ import annotations

import datetime as dt
import email.utils
import html
import json
import math
import re
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .trading_calendar import (hk_calendar_metadata, hk_completed_session, is_hk_trading_day,
                               is_us_trading_day, us_calendar_metadata, us_completed_session,
                               us_sessions_between)


USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
)


@dataclass
class FetchResult:
    name: str
    status: str
    source_url: str
    fetched_at: str
    payload: Any = None
    error: str | None = None
    optional: bool = False
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "source_url": self.source_url,
            "fetched_at": self.fetched_at,
            "payload": self.payload,
            "error": self.error,
            "optional": self.optional,
            "notes": self.notes,
        }


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def http_get(url: str, timeout: int = 25) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, errors="replace")


def http_get_json(url: str, timeout: int = 25) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.load(response)
    except Exception:
        text = _curl_get(url, timeout=timeout)
        return json.loads(text)


def _curl_get(url: str, timeout: int = 25) -> str:
    curl = shutil.which("curl")
    if not curl:
        raise RuntimeError("curl fallback unavailable")
    completed = subprocess.run(
        [
            curl,
            "-L",
            "-s",
            "--compressed",
            "--max-time",
            str(timeout),
            "-A",
            USER_AGENT,
            url,
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout + 5,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or f"curl exited {completed.returncode}")
    if not completed.stdout.strip():
        raise RuntimeError("curl returned empty response")
    return completed.stdout


def fetch_yahoo_chart(
    symbol: str,
    lookback: str = "1y",
    interval: str = "1d",
    cache_dir: Path | None = None,
) -> FetchResult:
    """Keep the legacy API, selecting continuous histories by completed market date."""
    if symbol == "TSLA" and interval == "1d" and lookback == "1y":
        return _fetch_tsla_daily_history(symbol, lookback, interval, cache_dir)
    if symbol != "1810.HK" or interval != "1d" or lookback != "1y":
        return _fetch_yahoo_chart_legacy(symbol, lookback, interval, cache_dir)

    expected = _hk_expected_completed_date()
    calendar = hk_calendar_metadata(dt.datetime.now(ZoneInfo("Asia/Hong_Kong")).date(), dt.date.fromisoformat(expected))
    cached = _read_yahoo_cache(symbol, lookback, interval, cache_dir)
    tencent = _fetch_hk_stock_tencent_history(symbol, lookback, interval, None)
    _retain_completed_hk_bars(cached, expected)
    _retain_completed_hk_bars(tencent, expected)
    if tencent is not None:
        tencent.notes.append(f"calendar:{calendar['revision']};coverage:{calendar['coverage']}")
        tencent.notes.append(calendar["note"])
    # A complete, current daily series avoids waiting on known delayed providers.
    if tencent is not None and _history_last_date(tencent) >= expected:
        _write_yahoo_cache(symbol, lookback, interval, cache_dir, tencent.payload, tencent.source_url)
        return tencent

    # Do not let an older successful provider overwrite a newer cache.
    legacy = _fetch_yahoo_chart_legacy(symbol, lookback, interval, None)
    _retain_completed_hk_bars(legacy, expected)
    for item in (legacy, cached):
        if item is not None:
            item.notes.append(f"calendar:{calendar['revision']};coverage:{calendar['coverage']}")
            item.notes.append(calendar["note"])
    candidates = [item for item in (tencent, legacy, cached) if item is not None and _history_last_date(item)]
    if candidates:
        best = max(candidates, key=_history_last_date)
        # Preserve a live quote-only recovery if every historical series is stale.
        if _history_last_date(best) < expected and (legacy.payload or {}).get("latest_quote"):
            return legacy
        best.notes.append(f"history_date_selection:latest={_history_last_date(best)};expected={expected}")
        best.notes.append("selection_policy:latest_observed_trading_date_not_http_success")
        if _history_last_date(best) < expected:
            best.notes.append("history_behind_expected_session")
        if best.status != "ok_cached":
            _write_yahoo_cache(symbol, lookback, interval, cache_dir, best.payload, best.source_url)
        return best
    return legacy


def _fetch_tsla_daily_history(symbol: str, lookback: str, interval: str,
                              cache_dir: Path | None) -> FetchResult:
    as_of = dt.datetime.now(dt.timezone.utc)
    cutoff = us_completed_session(as_of).isoformat()
    tencent = _fetch_us_stock_tencent_history(symbol, lookback, interval, None, as_of=as_of)
    # A current, validated full series avoids the repeatedly unavailable Yahoo path.
    if tencent is not None and _history_last_date(tencent) == cutoff:
        _write_yahoo_cache(symbol, lookback, interval, cache_dir, tencent.payload, tencent.source_url)
        return tencent
    cached = _read_yahoo_cache(symbol, lookback, interval, cache_dir)
    legacy = _fetch_yahoo_chart_legacy(symbol, lookback, interval, None)
    for result in (legacy, cached):
        _retain_completed_us_bars(result, cutoff)
    candidates = [r for r in (tencent, legacy, cached) if r is not None and _history_last_date(r)]
    if not candidates:
        return legacy
    best = max(candidates, key=_history_last_date)
    if _history_last_date(best) < cutoff and (legacy.payload or {}).get("latest_quote"):
        return legacy
    best.notes.append(f"history_date_selection:latest={_history_last_date(best)};expected={cutoff}")
    best.notes.append("selection_policy:latest_completed_session_not_http_success")
    if _history_last_date(best) < cutoff:
        best.notes.append("history_behind_expected_session")
    if best.status != "ok_cached":
        _write_yahoo_cache(symbol, lookback, interval, cache_dir, best.payload, best.source_url)
    return best


def _clean_us_daily_bars(bars: list[Any], cutoff: str) -> list[dict[str, Any]]:
    """Validate dated regular-session OHLC and remove future, holiday and bad rows."""
    by_date = {}
    for bar in bars:
        if not isinstance(bar, dict):
            continue
        try:
            day = dt.date.fromisoformat(str(bar.get("date")))
        except (TypeError, ValueError):
            continue
        if day.isoformat() != bar.get("date") or day.isoformat() > cutoff or not is_us_trading_day(day):
            continue
        op, high, low, close = (_float_or_none(bar.get(key)) for key in ("open", "high", "low", "close"))
        if any(v is None or v <= 0 for v in (op, high, low, close)):
            continue
        if not low <= min(op, close) <= max(op, close) <= high:
            continue
        volume = _float_or_none(bar.get("volume"))
        if volume is not None and volume < 0:
            volume = None
        by_date[day.isoformat()] = {"date": day.isoformat(), "open": op, "high": high,
                                   "low": low, "close": close, "volume": volume}
    return [by_date[day] for day in sorted(by_date)]


def _retain_completed_us_bars(result: FetchResult | None, cutoff: str) -> None:
    if result is None or not isinstance(result.payload, dict) or not result.payload.get("bars"):
        return
    original = result.payload["bars"]
    bars = _clean_us_daily_bars(original, cutoff)
    result.payload = {**result.payload, "bars": bars, "meta": {**(result.payload.get("meta") or {})}}
    result.payload["meta"].update(history_as_of=bars[-1]["date"] if bars else None,
                                  regularMarketPrice=bars[-1]["close"] if bars else None,
                                  regularMarketTime=None)
    result.notes.append(f"completed_us_session_filter:excluded={len(original)-len(bars)};cutoff={cutoff}")


def _fetch_us_stock_tencent_history(symbol: str, lookback: str, interval: str,
                                    cache_dir: Path | None, *, as_of: dt.datetime | None = None) -> FetchResult | None:
    """TSLA only: the exchange-qualified identifier is essential for full history."""
    if symbol != "TSLA" or lookback != "1y" or interval != "1d":
        return None
    instant = as_of or dt.datetime.now(dt.timezone.utc)
    cutoff = us_completed_session(instant)
    code = "usTSLA.OQ"
    query = urllib.parse.urlencode({"param": f"{code},day,,,320,qfq"})
    url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?{query}"
    try:
        response = json.loads(_curl_get(url, timeout=12))
        data = (response.get("data") or {}).get(code) or {}
        # Read the actual returned field, rather than assuming requested adjustment.
        key = "qfqday" if data.get("qfqday") else "day"
        raw = data.get(key) or []
        parsed = [{"date": r[0], "open": r[1], "close": r[2], "high": r[3], "low": r[4], "volume": r[5]}
                  for r in raw if isinstance(r, list) and len(r) >= 6]
        bars = _clean_us_daily_bars(parsed, cutoff.isoformat())
        if len(bars) < 200:
            return None
        # A large count alone does not make an old block plus a new quote continuous.
        # Check only the year whose holiday schedule has been independently verified.
        verified = [b["date"] for b in bars if b["date"].startswith("2026-")]
        if verified:
            expected_dates = [d.isoformat() for d in us_sessions_between(
                dt.date.fromisoformat(verified[0]) - dt.timedelta(days=1),
                dt.date.fromisoformat(verified[-1]))]
            if verified != expected_dates:
                return None
        adjustment = "qfq" if key == "qfqday" else "unadjusted"
        calendar = us_calendar_metadata(instant.astimezone(ZoneInfo("America/New_York")).date(), cutoff,
                                        dt.date.fromisoformat(bars[0]["date"]))
        payload = {"meta": {"symbol": symbol, "currency": "USD", "regularMarketPrice": bars[-1]["close"],
                             "history_as_of": bars[-1]["date"], "adjustment": adjustment, "volume_unit": "shares"},
                   "bars": bars, "fallback": "tencent_us_stock_daily", "provider_bar_key": key,
                   "provider_symbol": code}
        _write_yahoo_cache(symbol, lookback, interval, cache_dir, payload, url)
        return FetchResult(name=f"yahoo_chart:{symbol}", status="ok_fallback", source_url=url,
                           fetched_at=utc_now(), payload=payload,
                           notes=["provider:tencent_fqkline", f"provider_symbol:{code}", f"returned_bar_key:{key}",
                                  f"adjust:{adjustment}", "volume_unit:shares", f"history_as_of:{bars[-1]['date']}",
                                  f"completed_us_session_cutoff:{cutoff.isoformat()}",
                                  f"rejected_or_duplicate_rows:{len(raw)-len(bars)}", "regular_daily_bars_exclude_afterhours",
                                  f"calendar:{calendar['revision']};coverage:{calendar['coverage']}", calendar["note"],
                                  "timeout_seconds:12_total_transfer;17_process_guard"])
    except Exception:
        return None


def _hk_expected_completed_date(as_of: dt.datetime | None = None) -> str:
    return hk_completed_session(as_of).isoformat()


def _retain_completed_hk_bars(result: FetchResult | None, cutoff: str) -> None:
    """Do not treat a late fetch, future bar, or unfinished session as a close."""
    if result is None or not isinstance(result.payload, dict) or not result.payload.get("bars"):
        return
    retained = []
    for bar in result.payload["bars"]:
        try:
            day = dt.date.fromisoformat(str(bar.get("date"))[:10])
        except (TypeError, ValueError, AttributeError):
            continue
        if day.isoformat() <= cutoff and is_hk_trading_day(day):
            retained.append(bar)
    if len(retained) == len(result.payload["bars"]):
        return
    excluded = len(result.payload["bars"]) - len(retained)
    retained.sort(key=lambda row: row["date"])
    result.payload = {**result.payload, "bars": retained,
                      "meta": {**(result.payload.get("meta") or {})}}
    result.payload["meta"].update(history_as_of=retained[-1]["date"] if retained else None,
                                  regularMarketPrice=retained[-1]["close"] if retained else None,
                                  regularMarketTime=None)
    result.notes.append(f"completed_session_filter:excluded={excluded};cutoff={cutoff}")


def _history_last_date(result: FetchResult) -> str:
    dates = []
    for bar in (result.payload or {}).get("bars") or []:
        try:
            dates.append(dt.date.fromisoformat(str(bar.get("date"))[:10]).isoformat())
        except ValueError:
            continue
    return max(dates, default="")


def _fetch_hk_stock_tencent_history(
    symbol: str,
    lookback: str,
    interval: str,
    cache_dir: Path | None,
) -> FetchResult | None:
    """Xiaomi OHLCV only. Tencent index row[5] has a different unit and is excluded."""
    if symbol != "1810.HK" or interval != "1d" or lookback != "1y":
        return None
    code = "hk01810"
    query = urllib.parse.urlencode({"param": f"{code},day,,,260,qfq"})
    url = f"https://web.ifzq.gtimg.cn/appstock/app/hkfqkline/get?{query}"
    try:
        # Curl enforces a total transfer bound; subprocess adds a five-second guard.
        response = json.loads(_curl_get(url, timeout=12))
        data = (response.get("data") or {}).get(code) or {}
        bar_key = "qfqday" if data.get("qfqday") else "day"
        rows = data.get(bar_key) or []
        by_date: dict[str, dict[str, Any]] = {}
        for row in rows:
            if not isinstance(row, list) or len(row) < 6:
                continue
            try:
                day = dt.date.fromisoformat(str(row[0])[:10]).isoformat()
            except ValueError:
                continue
            opening, close, high, low, volume = (_float_or_none(value) for value in row[1:6])
            if any(value is None or value <= 0 for value in (opening, close, high, low)):
                continue
            if not low <= min(opening, close) <= max(opening, close) <= high:
                continue
            if volume is not None and volume < 0:
                volume = None
            by_date[day] = {"date": day, "open": opening, "close": close, "high": high, "low": low, "volume": volume}
        bars = [by_date[day] for day in sorted(by_date)]
        if len(bars) < 60:
            return None
        adjustment = "qfq" if bar_key == "qfqday" else "unadjusted"
        payload = {
            "meta": {"currency": "HKD", "symbol": symbol, "regularMarketPrice": bars[-1]["close"],
                     "history_as_of": bars[-1]["date"], "adjustment": adjustment, "volume_unit": "shares"},
            "bars": bars, "fallback": "tencent_hk_stock_daily", "provider_bar_key": bar_key,
        }
        _write_yahoo_cache(symbol, lookback, interval, cache_dir, payload, url)
        return FetchResult(name=f"yahoo_chart:{symbol}", status="ok_fallback", source_url=url,
                           fetched_at=utc_now(), payload=payload,
                           notes=["provider:tencent_hkfqkline", "requested_adjust:qfq", f"returned_bar_key:{bar_key}",
                                  f"adjust:{adjustment}", "volume_unit:shares", f"history_as_of:{bars[-1]['date']}",
                                  "timeout_seconds:12_total_transfer;17_process_guard"])
    except Exception:
        return None


def _fetch_yahoo_chart_legacy(
    symbol: str,
    lookback: str = "1y",
    interval: str = "1d",
    cache_dir: Path | None = None,
) -> FetchResult:
    params = urllib.parse.urlencode({"range": lookback, "interval": interval})
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?{params}"
    last_error: Exception | None = None
    for attempt in range(1):
        try:
            data = http_get_json(url, timeout=15)
            chart = data.get("chart", {})
            if chart.get("error"):
                raise ValueError(str(chart["error"]))
            result = (chart.get("result") or [None])[0]
            if not result:
                raise ValueError("empty chart result")
            bars = _chart_to_bars(result)
            if not bars:
                raise ValueError("no usable OHLCV bars")
            payload = {"meta": result.get("meta", {}), "bars": bars}
            _write_yahoo_cache(symbol, lookback, interval, cache_dir, payload, url)
            return FetchResult(
                name=f"yahoo_chart:{symbol}",
                status="ok",
                source_url=url,
                fetched_at=utc_now(),
                payload=payload,
            )
        except Exception as exc:  # noqa: BLE001 - source failures are carried into report
            last_error = exc
            time.sleep(1.0 * (attempt + 1))
    spark = _fetch_yahoo_spark(symbol, lookback, interval, cache_dir, last_error)
    if spark is not None:
        return spark
    hk_sina = _fetch_hk_stock_sina_history(symbol, lookback, interval, cache_dir)
    if hk_sina is not None:
        hk_sina.notes.append(f"yahoo_chart_and_spark_failed:{repr(last_error)}")
        return hk_sina
    google_quote = _fetch_google_finance_quote(symbol, last_error)
    if google_quote is not None:
        return google_quote
    cached = _read_yahoo_cache(symbol, lookback, interval, cache_dir)
    if cached is not None:
        cached.notes.append(f"live_fetch_failed_used_cache: {repr(last_error)}")
        return cached
    return FetchResult(
        name=f"yahoo_chart:{symbol}",
        status="missing",
        source_url=url,
        fetched_at=utc_now(),
        error=repr(last_error),
    )


def _fetch_hk_stock_sina_history(
    symbol: str,
    lookback: str,
    interval: str,
    cache_dir: Path | None,
) -> FetchResult | None:
    if not symbol.endswith(".HK") or interval != "1d":
        return None
    code = symbol.split(".", 1)[0].zfill(5)
    source_url = f"https://stock.finance.sina.com.cn/hkstock/quotes/{code}.html"
    try:
        import akshare as ak  # type: ignore[import-not-found]

        frame = ak.stock_hk_daily(symbol=code, adjust="qfq")
        bars = []
        for record in frame.tail(260).to_dict(orient="records"):
            bars.append(
                {
                    "date": str(record.get("date")),
                    "open": _float_or_none(record.get("open")),
                    "high": _float_or_none(record.get("high")),
                    "low": _float_or_none(record.get("low")),
                    "close": _float_or_none(record.get("close")),
                    "volume": _float_or_none(record.get("volume")),
                }
            )
        bars = [bar for bar in bars if bar["date"] and bar["close"] is not None]
        if len(bars) < 60:
            return None
        payload = {
            "meta": {
                "currency": "HKD",
                "symbol": symbol,
                "regularMarketPrice": bars[-1]["close"],
            },
            "bars": bars,
            "fallback": "akshare_sina_hk_stock",
        }
        _write_yahoo_cache(symbol, lookback, interval, cache_dir, payload, source_url)
        return FetchResult(
            name=f"yahoo_chart:{symbol}",
            status="ok_fallback",
            source_url=source_url,
            fetched_at=utc_now(),
            payload=payload,
            notes=["provider:akshare_stock_hk_daily_sina", "adjust:qfq"],
        )
    except Exception:
        return None


def fetch_hstech_benchmark(
    primary_symbol: str = "^HSTECH",
    proxy_symbol: str = "3033.HK",
    cache_dir: Path | None = None,
) -> FetchResult:
    """Fetch HSTECH history, falling back to a liquid tracking ETF.

    The proxy is deliberately labelled so a proxy move is never presented as
    the official index close.
    """
    if primary_symbol == "^HSTECH":
        tencent = _fetch_hstech_tencent()
        _retain_completed_hk_bars(tencent, _hk_expected_completed_date())
        if tencent is not None and _history_last_date(tencent):
            return tencent
    primary = fetch_yahoo_chart(primary_symbol, cache_dir=cache_dir)
    _retain_completed_hk_bars(primary, _hk_expected_completed_date())
    if primary.status.startswith("ok") and primary.status != "ok_cached":
        primary.name = "hstech_benchmark"
        primary.notes.append(f"benchmark_symbol:{primary_symbol}")
        if primary.payload:
            primary.payload.setdefault("meta", {})["currency"] = "点"
        return primary
    sina = _fetch_hstech_sina(primary_symbol, cache_dir=cache_dir)
    _retain_completed_hk_bars(sina, _hk_expected_completed_date())
    if sina is not None and sina.status != "ok_cached":
        sina.notes.append(f"yahoo_primary_failed:{primary.error}")
        return sina
    proxy = fetch_yahoo_chart(proxy_symbol, cache_dir=cache_dir)
    _retain_completed_hk_bars(proxy, _hk_expected_completed_date())
    if proxy.status.startswith("ok"):
        return FetchResult(
            name="hstech_benchmark",
            status="ok_proxy",
            source_url=proxy.source_url,
            fetched_at=proxy.fetched_at,
            payload=proxy.payload,
            notes=[
                f"primary_failed:{primary.error}",
                f"proxy_symbol:{proxy_symbol}",
                f"proxy_source_status:{proxy.status}",
                *proxy.notes,
            ],
        )
    cached_candidates = [s for s in (primary, sina) if s is not None and s.status == "ok_cached"]
    if cached_candidates:
        cached = max(cached_candidates, key=lambda s: ((s.payload or {}).get("bars") or [{}])[-1].get("date", ""))
        cached.name = "hstech_benchmark"
        cached.payload.setdefault("meta", {})["currency"] = "点"
        return cached
    return FetchResult(
        name="hstech_benchmark",
        status="missing",
        source_url=primary.source_url,
        fetched_at=utc_now(),
        error=f"primary={primary.error}; proxy={proxy.error}",
        notes=[f"primary_symbol:{primary_symbol}", f"proxy_symbol:{proxy_symbol}"],
    )


def _fetch_hstech_tencent() -> FetchResult | None:
    """Continuous index history; Tencent column 5 is turnover, not share volume."""
    url = "https://web.ifzq.gtimg.cn/appstock/app/hkfqkline/get?param=hkHSTECH,day,,,260,qfq"
    try:
        data = http_get_json(url, timeout=10)
        rows = (data.get("data", {}).get("hkHSTECH", {}).get("day") or [])
        bars = []
        for row in rows:
            day = dt.date.fromisoformat(row[0]).isoformat()
            op, close, high, low = (float(row[i]) for i in (1, 2, 3, 4))
            if not (0 < low <= min(op, close) <= max(op, close) <= high):
                continue
            bars.append({"date": day, "open": op, "close": close, "high": high,
                         "low": low, "volume": None, "turnover_hkd": float(row[5])})
        bars = sorted({b["date"]: b for b in bars}.values(), key=lambda b: b["date"])
        if len(bars) < 60:
            return None
        return FetchResult(
            name="hstech_benchmark", status="ok_fallback", source_url=url,
            fetched_at=utc_now(),
            payload={"meta": {"symbol": "^HSTECH", "currency": "点",
                              "regularMarketPrice": bars[-1]["close"]},
                     "bars": bars, "fallback": "tencent_hk_index", "adjustment": "index_points"},
            notes=["provider:tencent_hkfqkline", "benchmark_symbol:^HSTECH",
                   "raw_column_5_is_turnover_hkd; share_volume_unavailable",
                   "continuous_daily_series_no_manual_splice"],
        )
    except Exception:
        return None


def _fetch_hstech_sina(symbol: str, cache_dir: Path | None) -> FetchResult | None:
    """Optional AkShare/Sina fallback for the official HSTECH index history."""
    cache_path = cache_dir / "hstech_sina.json" if cache_dir else None
    source_url = "https://finance.sina.com.cn/stock/hkstock/HSTECH/klc2_kl.js"
    try:
        import akshare as ak  # type: ignore[import-not-found]

        frame = ak.stock_hk_index_daily_sina(symbol=symbol.lstrip("^").upper())
        bars = []
        for record in frame.tail(260).to_dict(orient="records"):
            bars.append(
                {
                    "date": str(record.get("date")),
                    "open": _float_or_none(record.get("open")),
                    "high": _float_or_none(record.get("high")),
                    "low": _float_or_none(record.get("low")),
                    "close": _float_or_none(record.get("close")),
                    "volume": _float_or_none(record.get("volume")),
                }
            )
        bars = [bar for bar in bars if bar["date"] and bar["close"] is not None]
        if len(bars) < 60:
            raise ValueError(f"insufficient HSTECH bars: {len(bars)}")
        payload = {
            "meta": {
                "currency": "点",
                "symbol": "^HSTECH",
                "regularMarketPrice": bars[-1]["close"],
            },
            "bars": bars,
            "fallback": "akshare_sina_hk_index",
        }
        if cache_path is not None:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(
                json.dumps({"cached_at": utc_now(), "payload": payload}, ensure_ascii=False),
                encoding="utf-8",
            )
        return FetchResult(
            name="hstech_benchmark",
            status="ok_fallback",
            source_url=source_url,
            fetched_at=utc_now(),
            payload=payload,
            notes=["provider:akshare_stock_hk_index_daily_sina"],
        )
    except Exception as exc:  # noqa: BLE001
        if cache_path is not None and cache_path.exists():
            try:
                cached = json.loads(cache_path.read_text(encoding="utf-8"))
                return FetchResult(
                    name="hstech_benchmark",
                    status="ok_cached",
                    source_url=source_url,
                    fetched_at=cached.get("cached_at", utc_now()),
                    payload=cached["payload"],
                    notes=[f"sina_live_failed_used_cache:{repr(exc)}"],
                )
            except Exception:
                return None
        return None


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numeric):
        return None
    return numeric


def fetch_cny_hkd_rate(cache_dir: Path | None = None) -> FetchResult:
    """Fetch HKD per CNY for the valuation bridge with a dated cache fallback."""
    url = "https://open.er-api.com/v6/latest/CNY"
    cache_path = cache_dir / "fx_cny_hkd.json" if cache_dir else None
    try:
        data = http_get_json(url, timeout=15)
        rate = float((data.get("rates") or {})["HKD"])
        payload = {
            "base": "CNY",
            "quote": "HKD",
            "rate": rate,
            "provider_time": data.get("time_last_update_utc"),
        }
        if cache_path is not None:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(
                json.dumps({"cached_at": utc_now(), "payload": payload}, ensure_ascii=False),
                encoding="utf-8",
            )
        return FetchResult(
            name="fx:CNYHKD",
            status="ok",
            source_url=url,
            fetched_at=utc_now(),
            payload=payload,
        )
    except Exception as exc:  # noqa: BLE001
        if cache_path is not None and cache_path.exists():
            try:
                cached = json.loads(cache_path.read_text(encoding="utf-8"))
                return FetchResult(
                    name="fx:CNYHKD",
                    status="ok_cached",
                    source_url=url,
                    fetched_at=cached.get("cached_at", utc_now()),
                    payload=cached["payload"],
                    notes=[f"live_fetch_failed_used_cache:{repr(exc)}"],
                )
            except Exception:
                pass
        return FetchResult(
            name="fx:CNYHKD",
            status="optional_missing",
            source_url=url,
            fetched_at=utc_now(),
            error=repr(exc),
            optional=True,
        )


def _fetch_yahoo_spark(
    symbol: str,
    lookback: str,
    interval: str,
    cache_dir: Path | None,
    chart_error: Exception | None,
) -> FetchResult | None:
    params = urllib.parse.urlencode({"symbols": symbol, "range": lookback, "interval": interval})
    url = f"https://query1.finance.yahoo.com/v8/finance/spark?{params}"
    try:
        data = http_get_json(url, timeout=15)
        result = data.get(symbol)
        if not result:
            return None
        bars = _spark_to_bars(result)
        if not bars:
            return None
        payload = {
            "meta": {
                "currency": _currency_for_symbol(symbol),
                "symbol": symbol,
                "regularMarketPrice": bars[-1]["close"],
            },
            "bars": bars,
            "fallback": "yahoo_spark",
        }
        _write_yahoo_cache(symbol, lookback, interval, cache_dir, payload, url)
        return FetchResult(
            name=f"yahoo_chart:{symbol}",
            status="ok_fallback",
            source_url=url,
            fetched_at=utc_now(),
            payload=payload,
            notes=[f"chart_failed_used_spark: {repr(chart_error)}"],
        )
    except Exception:
        return None


def _fetch_google_finance_quote(symbol: str, chart_error: Exception | None) -> FetchResult | None:
    quote_ref = _google_finance_ref(symbol)
    if quote_ref is None:
        return None
    url, currency, label, price_pattern = quote_ref
    try:
        text = http_get(url, timeout=15)
        match = re.search(
            rf"{re.escape(label)}.{{0,5000}}?jsname=\"Pdsbrc\"[^>]*>\s*<span>({price_pattern})</span>",
            text,
            flags=re.S,
        )
        if not match:
            match = re.search(
                rf'<span jsname="Pdsbrc"[^>]*>\s*<span>({price_pattern})</span>',
                text,
            )
        if not match:
            return None
        price_text = html.unescape(match.group(1))
        price = _parse_price(price_text)
        if price is None:
            return None
        time_match = re.search(r'class="jZZ2de">([^<]+)</div>', text)
        fetched_at = utc_now()
        time_text = html.unescape(time_match.group(1)) if time_match else ""
        quote_time = parse_google_finance_time(time_text, dt.datetime.fromisoformat(fetched_at))
        return FetchResult(
            name=f"yahoo_chart:{symbol}",
            status="ok_latest_only",
            source_url=url,
            fetched_at=fetched_at,
            payload={
                "latest_quote": {
                    "symbol": symbol,
                    "price": price,
                    "price_text": price_text,
                    "currency": currency,
                    "time_text": time_text,
                    **quote_time,
                },
                "fallback": "google_finance_latest",
            },
            notes=[f"chart_and_spark_failed_used_google_finance: {repr(chart_error)}"],
        )
    except Exception:
        return None


def parse_google_finance_time(text: str, as_of: dt.datetime) -> dict[str, Any]:
    """Normalize a displayed market timestamp, retaining its year inference.

    Google often omits the year. Only a past timestamp in this year, or a
    December timestamp at a January rollover, is accepted; opaque strings
    remain unknown. This supplies a quote timestamp, never historical bars.
    """
    normalized = " ".join(text.split())
    match = re.search(
        r"\b([A-Za-z]{3}) (\d{1,2}), (?:(\d{4}),? )?"
        r"(\d{1,2}):(\d{2})(?::(\d{2}))? (AM|PM) GMT([+-]\d{1,2})(?::(\d{2}))?\b",
        normalized,
    )
    if not match:
        return {}
    months = {name: i + 1 for i, name in enumerate(
        ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    )}
    month_name, day, year_text, hour_text, minute, second, am_pm, offset_hour, offset_minute = match.groups()
    month = months.get(month_name)
    hour = int(hour_text)
    if month is None or not 1 <= hour <= 12:
        return {}
    offset = int(offset_hour) * 60 + (-1 if offset_hour.startswith("-") else 1) * int(offset_minute or 0)
    if abs(offset) > 14 * 60 or int(offset_minute or 0) >= 60:
        return {}
    zone = dt.timezone(dt.timedelta(minutes=offset))
    now = as_of if as_of.tzinfo else as_of.replace(tzinfo=dt.timezone.utc)
    local = now.astimezone(zone)
    year = int(year_text) if year_text else local.year
    if not year_text and local.month == 1 and month == 12:
        year -= 1
    try:
        stamp = dt.datetime(year, month, int(day), hour % 12 + (12 if am_pm == "PM" else 0),
                            int(minute), int(second or 0), tzinfo=zone)
    except ValueError:
        return {}
    if stamp > local + dt.timedelta(minutes=5):
        return {}
    return {
        "date": stamp.date().isoformat(),
        "quote_time": stamp.isoformat(),
        "quote_session": "regular_closed" if normalized.startswith("Closed:") else "timestamp_only",
        "date_basis": "displayed_year" if year_text else "displayed_month_day_with_fetch_year_rollover",
    }


def _google_finance_ref(symbol: str) -> tuple[str, str, str, str] | None:
    if symbol == "1810.HK":
        return "https://www.google.com/finance/quote/1810:HKG", "HKD", "Xiaomi Corp", r"HK\$[^<]+"
    if symbol.upper() == "TSLA":
        return "https://www.google.com/finance/quote/TSLA:NASDAQ", "USD", "Tesla Inc", r"\$[0-9][^<]+"
    return None


def _parse_price(value: str) -> float | None:
    cleaned = value.replace("HK$", "").replace("$", "").replace(",", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


def _spark_to_bars(result: dict[str, Any]) -> list[dict[str, Any]]:
    timestamps = result.get("timestamp") or []
    closes = result.get("close") or []
    bars: list[dict[str, Any]] = []
    for idx, ts in enumerate(timestamps):
        close = _safe_idx(closes, idx)
        if close is None:
            continue
        bars.append(
            {
                "date": dt.datetime.fromtimestamp(ts, dt.timezone.utc).date().isoformat(),
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": None,
            }
        )
    return bars


def _currency_for_symbol(symbol: str) -> str | None:
    if symbol.endswith(".HK"):
        return "HKD"
    if symbol.upper() in {"TSLA"}:
        return "USD"
    return None


def _yahoo_cache_path(symbol: str, lookback: str, interval: str, cache_dir: Path | None) -> Path | None:
    if cache_dir is None:
        return None
    safe_symbol = re.sub(r"[^A-Za-z0-9_.-]+", "_", symbol)
    return cache_dir / f"yahoo_chart_{safe_symbol}_{lookback}_{interval}.json"


def _write_yahoo_cache(
    symbol: str,
    lookback: str,
    interval: str,
    cache_dir: Path | None,
    payload: dict[str, Any],
    source_url: str,
) -> None:
    cache_path = _yahoo_cache_path(symbol, lookback, interval, cache_dir)
    if cache_path is None:
        return
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_payload = {"cached_at": utc_now(), "source_url": source_url, "payload": payload}
    cache_path.write_text(json.dumps(cache_payload, ensure_ascii=False), encoding="utf-8")


def _read_yahoo_cache(
    symbol: str, lookback: str, interval: str, cache_dir: Path | None
) -> FetchResult | None:
    cache_path = _yahoo_cache_path(symbol, lookback, interval, cache_dir)
    if cache_path is None or not cache_path.exists():
        return None
    try:
        cache_payload = json.loads(cache_path.read_text(encoding="utf-8"))
        payload = cache_payload["payload"]
        bars = payload.get("bars") or []
        if not bars:
            return None
        return FetchResult(
            name=f"yahoo_chart:{symbol}",
            status="ok_cached",
            source_url=cache_payload.get("source_url", str(cache_path)),
            fetched_at=cache_payload.get("cached_at", utc_now()),
            payload=payload,
            notes=[f"cache_path:{cache_path}"],
        )
    except Exception:
        return None


def _chart_to_bars(result: dict[str, Any]) -> list[dict[str, Any]]:
    timestamps = result.get("timestamp") or []
    quote = ((result.get("indicators") or {}).get("quote") or [{}])[0]
    bars: list[dict[str, Any]] = []
    for idx, ts in enumerate(timestamps):
        close = _safe_idx(quote.get("close"), idx)
        if close is None:
            continue
        bars.append(
            {
                "date": dt.datetime.fromtimestamp(ts, dt.timezone.utc).date().isoformat(),
                "open": _safe_idx(quote.get("open"), idx),
                "high": _safe_idx(quote.get("high"), idx),
                "low": _safe_idx(quote.get("low"), idx),
                "close": close,
                "volume": _safe_idx(quote.get("volume"), idx),
            }
        )
    return bars


def _safe_idx(values: Any, idx: int) -> Any:
    if not isinstance(values, list) or idx >= len(values):
        return None
    return values[idx]


def fetch_google_news_rss(name: str, query: str, limit: int = 8) -> FetchResult:
    params = urllib.parse.urlencode(
        {"q": query, "hl": "zh-CN", "gl": "CN", "ceid": "CN:zh-Hans"}
    )
    url = f"https://news.google.com/rss/search?{params}"
    try:
        text = http_get(url)
        root = ET.fromstring(text)
        items = []
        for item in root.findall("./channel/item")[:limit]:
            pub_raw = _text(item, "pubDate")
            items.append(
                {
                    "title": html.unescape(_text(item, "title")),
                    "link": _text(item, "link"),
                    "source": _text(item, "source"),
                    "published_at": _parse_rss_date(pub_raw),
                }
            )
        return FetchResult(
            name=f"google_news:{name}",
            status="ok",
            source_url=url,
            fetched_at=utc_now(),
            payload={"query": query, "items": items},
            notes=[] if items else ["empty_feed"],
        )
    except Exception as exc:  # noqa: BLE001
        return FetchResult(
            name=f"google_news:{name}",
            status="optional_missing",
            source_url=url,
            fetched_at=utc_now(),
            error=repr(exc),
            optional=True,
        )


def _text(item: ET.Element, tag: str) -> str:
    found = item.find(tag)
    return (found.text or "").strip() if found is not None else ""


def _parse_rss_date(value: str) -> str:
    if not value:
        return ""
    try:
        parsed = email.utils.parsedate_to_datetime(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc).replace(microsecond=0).isoformat()
    except Exception:  # noqa: BLE001
        return value


def fetch_github_repo(repo: str) -> FetchResult:
    url = f"https://api.github.com/repos/{repo}"
    try:
        data = http_get_json(url)
        payload = {
            "full_name": data.get("full_name", repo),
            "description": data.get("description"),
            "stargazers_count": data.get("stargazers_count"),
            "forks_count": data.get("forks_count"),
            "open_issues_count": data.get("open_issues_count"),
            "pushed_at": data.get("pushed_at"),
            "updated_at": data.get("updated_at"),
            "html_url": data.get("html_url", f"https://github.com/{repo}"),
            "license": (data.get("license") or {}).get("spdx_id"),
        }
        return FetchResult(
            name=f"github_repo:{repo}",
            status="ok",
            source_url=url,
            fetched_at=utc_now(),
            payload=payload,
        )
    except Exception as exc:  # noqa: BLE001
        return FetchResult(
            name=f"github_repo:{repo}",
            status="optional_missing",
            source_url=url,
            fetched_at=utc_now(),
            error=repr(exc),
            optional=True,
        )


def fetch_official_url(name: str, url: str, optional: bool = False) -> FetchResult:
    try:
        text = http_get(url, timeout=10)
        title = _html_title(text)
        return FetchResult(
            name=f"official_url:{name}",
            status="ok",
            source_url=url,
            fetched_at=utc_now(),
            payload={"title": title, "bytes": len(text)},
            optional=optional,
        )
    except Exception as exc:  # noqa: BLE001
        return FetchResult(
            name=f"official_url:{name}",
            status="optional_missing" if optional else "missing",
            source_url=url,
            fetched_at=utc_now(),
            error=repr(exc),
            optional=optional,
        )


def fetch_a_share_quotes(stocks: list[dict[str, Any]], skill_dir: Path | None = None) -> FetchResult:
    codes = [stock["code"] for stock in stocks]
    source = "a-share-data/scripts/fetch_realtime.py"
    if not codes:
        return FetchResult(
            name="a_share_quotes",
            status="ok",
            source_url=source,
            fetched_at=utc_now(),
            payload={"items": []},
        )
    script = _a_share_script_path("fetch_realtime.py", skill_dir)
    try:
        payload = _run_json_command(
            [
                "python3",
                str(script),
                "--multi-quote",
                ",".join(codes),
                "--json",
            ],
            timeout=30,
        )
        items = payload if isinstance(payload, list) else []
        status = "ok" if all(item.get("状态") == "成功" for item in items) else "ok_partial"
        return FetchResult(
            name="a_share_quotes",
            status=status,
            source_url=str(script),
            fetched_at=utc_now(),
            payload={"items": items},
            notes=[] if status == "ok" else ["partial_quote_failure"],
        )
    except Exception as exc:  # noqa: BLE001
        return FetchResult(
            name="a_share_quotes",
            status="missing",
            source_url=str(script),
            fetched_at=utc_now(),
            error=repr(exc),
        )


def fetch_a_share_history(
    stocks: list[dict[str, Any]], count: int = 120, skill_dir: Path | None = None
) -> FetchResult:
    codes = [stock["code"] for stock in stocks]
    source = "a-share-data/scripts/fetch_history.py"
    if not codes:
        return FetchResult(
            name="a_share_history",
            status="ok",
            source_url=source,
            fetched_at=utc_now(),
            payload={"meta": {"requested": 0, "success": 0}, "results": []},
        )
    script = _a_share_script_path("fetch_history.py", skill_dir)
    try:
        payload = _run_json_command(
            [
                "python3",
                str(script),
                "--kline-batch",
                ",".join(codes),
                "--count",
                str(count),
                "--workers",
                "6",
                "--retries",
                "1",
                "--json",
            ],
            timeout=35,
        )
        meta = payload.get("meta", {}) if isinstance(payload, dict) else {}
        status = "ok" if meta.get("fail", 0) == 0 else "ok_partial"
        return FetchResult(
            name="a_share_history",
            status=status,
            source_url=str(script),
            fetched_at=utc_now(),
            payload=payload,
            notes=[] if status == "ok" else [f"fail_count:{meta.get('fail')}"],
        )
    except Exception as exc:  # noqa: BLE001
        return FetchResult(
            name="a_share_history",
            status="missing",
            source_url=str(script),
            fetched_at=utc_now(),
            error=repr(exc),
        )


def fetch_a_share_sector_info(stocks: list[dict[str, Any]], skill_dir: Path | None = None) -> FetchResult:
    codes = [stock["code"] for stock in stocks]
    script = _a_share_script_path("fetch_sector_info.py", skill_dir)
    try:
        payload = _run_json_command(
            [
                "python3",
                str(script),
                "--workers",
                "6",
                "--no-concepts",
                "--timeout",
                "15",
                "--json",
                *codes,
            ],
            timeout=25,
        )
        items = payload.get("data", []) if isinstance(payload, dict) else []
        success = [item for item in items if not item.get("error")]
        status = "ok" if len(success) == len(codes) else "optional_missing"
        return FetchResult(
            name="a_share_sector_info",
            status=status,
            source_url=str(script),
            fetched_at=utc_now(),
            payload=payload,
            optional=True,
            notes=[] if status == "ok" else ["sector_info_partial_or_unavailable"],
        )
    except Exception as exc:  # noqa: BLE001
        return FetchResult(
            name="a_share_sector_info",
            status="optional_missing",
            source_url=str(script),
            fetched_at=utc_now(),
            error=repr(exc),
            optional=True,
        )


def _a_share_script_path(script_name: str, skill_dir: Path | None = None) -> Path:
    base = skill_dir or Path.home() / ".codex/skills/a-share-data"
    return base / "scripts" / script_name


def _run_json_command(command: list[str], timeout: int) -> Any:
    completed = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if completed.returncode != 0 and not completed.stdout.strip():
        raise RuntimeError(completed.stderr.strip() or f"command exited {completed.returncode}")
    text = completed.stdout.strip()
    if not text:
        raise RuntimeError(completed.stderr.strip() or "empty command output")
    return json.loads(text)


def _html_title(text: str) -> str:
    match = re.search(r"<title[^>]*>(.*?)</title>", text, flags=re.I | re.S)
    if not match:
        return ""
    return re.sub(r"\s+", " ", html.unescape(match.group(1))).strip()
