"""Manual public refreshes: disposable collection, explicit history, safe outputs."""
from __future__ import annotations

import copy
import datetime as dt
import json
import math
import re
import tempfile
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

from .cli import collect_snapshot
from .comparison_history import build_comparison_history
from .config import load_config
from .export_html import public_payload, render_share_html
from .investment_model import market_freshness
from .outlook import build_outlook
from .reference_changes import build_reference_changes
from .score_history import _validated_seed, build_score_history
from .storage import _replace_latest
from .trading_calendar import hk_completed_session


HK = ZoneInfo("Asia/Hong_Kong")


def _instant(value: str) -> dt.datetime:
    instant = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if instant.tzinfo is None:
        raise ValueError("Query time must include its timezone")
    return instant


def _positive(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def require_completed_hk_close(snapshot: dict, now: dt.datetime) -> str:
    """Reject stale, missing and intraday quotes even if a provider calls them current."""
    expected = hk_completed_session(now.astimezone(HK)).isoformat()
    freshness = market_freshness(snapshot.get("price_metrics") or {}, now)
    for asset in ("xiaomi", "hstech"):
        price = (snapshot.get("price_metrics") or {}).get(asset) or {}
        rows = (snapshot.get("market_history") or {}).get(asset) or []
        last = next((row for row in reversed(rows) if row.get("date") == expected), None)
        if (price.get("available") is not True or price.get("last_date") != expected
                or not _positive(price.get("last_close")) or not last or not _positive(last.get("close"))
                or not math.isclose(price["last_close"], last["close"], rel_tol=1e-7, abs_tol=1e-7)
                or freshness["markets"][asset]["status"] != "current"):
            raise ValueError(f"{asset}: 未取得 {expected} 完整且一致的香港收盘；原公开页面保持不变")
    snapshot.setdefault("investment_model", {})["market_freshness"] = freshness
    return expected


def _read_previous(root: Path) -> dict:
    payload = json.loads((root / "public/latest.json").read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("snapshot"), dict):
        raise ValueError("public/latest.json must use the public_payload wrapper")
    # Applying the same allowlist also rejects accidental future private additions.
    return public_payload(root, payload["snapshot"])["snapshot"]


def _seed_records(root: Path, previous: dict) -> list[dict]:
    embedded = (previous.get("score_history") or {}).get("records") or []
    path = root / "public/score-history.json"
    packet = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"schema_version": 1, "records": embedded}
    if not isinstance(packet, dict) or packet.get("schema_version") != 1 or not isinstance(packet.get("records"), list):
        raise ValueError("Public history seed format is invalid")
    records = [_validated_seed(record) for record in packet["records"]]
    by_id = {record["run_id"]: record for record in records}
    if len(by_id) != len(records):
        raise ValueError("Public history contains duplicate query IDs")
    if not records or previous.get("run_id") not in by_id:
        raise ValueError("Public history must include the current published query")
    for record in embedded:
        if by_id.get(record.get("run_id")) != record:
            raise ValueError("Published history and seed disagree; refusing to drop or rewrite queries")
    return records


def _freeze_evidence(previous: dict, stamp: str, market_date: str) -> dict:
    evidence = copy.deepcopy(previous.get("reviewed_evidence") or {})
    review = evidence.get("refresh_review") or {}
    if review:
        history = evidence.setdefault("review_history", [])
        if review not in history:
            history.append(copy.deepcopy(review))
    reviewed_at = evidence.get("reviewed_at") or "未记录"
    financial = previous.get("public_financial") or {}
    evidence["refresh_review"] = {
        "checked_at": stamp, "mode": "market_only",
        "comparison_date": (previous.get("price_metrics", {}).get("xiaomi") or {}).get("last_date"),
        "recent_events_since": review.get("recent_events_since", "2026-09-01"),
        "window_label": f"手动行情更新，完整港股收盘 {market_date}",
        "summary": f"本次重新采集行情并按现有规则计算评分。财务仍为 {financial.get('period', '原披露期')}，公司事件审阅仍截至 {reviewed_at}；未执行新的人工经营证据核验。新增RSS是自动线索，未审阅，不进入已核事件。",
        "analysis_sections": [
            {"title": "本次更新范围", "body": "行情、技术区间和估值相对空间随本次输入更新；财报、公司披露及量产门槛沿用原审阅。仓库接口活跃度是自动读取事实，不等于新模型发布、客户订单或收入。"},
            {"title": "原研究结论保留原日期", "body": f"最近经营证据审阅：{reviewed_at}。历史研究结论与全部已核事件仍保留；未重新审阅的观察项仅续列，不标成今日新增。"},
        ],
        "reviewed_sources": [],
        "limitations": ["手动行情更新不等于重新审阅全套新闻、财务或技术论证。", "新闻标题与价格同向不证明因果；评分未经收益预测校准。"],
    }
    notes = evidence.setdefault("metric_notes", {})
    notes["latest_xiaomi_close"] = f"本次自动采集并核对完整收盘日期：{market_date}；非人工多源复核。"
    notes["latest_hstech_close"] = f"本次自动采集并核对完整收盘日期：{market_date}；指数/代理以行情标签为准。"
    return evidence


def _reference_rows(previous: dict, current: dict) -> dict:
    prepared = copy.deepcopy(previous)
    prepared["config"] = {"manual_financial_snapshot": previous.get("public_financial") or {},
                          "investment_model": previous.get("public_valuation_assumptions") or {}}
    generated = build_reference_changes(prepared, current)
    old = {(row.get("group"), row.get("label")): row for row in (previous.get("reference_changes") or {}).get("rows", [])}
    dynamic = {"评分", "行情", "技术与相对强弱", "估值"}
    as_of = (previous.get("reviewed_evidence") or {}).get("reviewed_at") or (previous.get("public_financial") or {}).get("as_of") or "原报告"
    result, seen = [], set()
    for row in [*generated["rows"], *old.values()]:
        key = (row.get("group"), row.get("label"))
        if key in seen:
            continue
        seen.add(key)
        if row.get("group") not in dynamic:
            row = copy.deepcopy(old.get(key, row))
            row["before"] = row.get("after")
            row["change"] = "沿用原观察，未新增核验"
            original_note = str(row.get("note") or "").split("；手动更新沿用：", 1)[0]
            row["note"] = f"{original_note}；手动更新沿用：{as_of}。"
        result.append(row)
    generated["rows"] = result
    return generated


def _retain_price_history(previous: dict, current: dict) -> None:
    for asset in ("xiaomi", "hstech"):
        old_proxy = (previous.get("investment_model", {}).get("cycle") or {}).get("is_proxy")
        new_proxy = (current.get("investment_model", {}).get("cycle") or {}).get("is_proxy")
        if asset == "hstech" and old_proxy != new_proxy:
            continue  # Never splice index points and ETF HKD into one price series.
        old_rows = (previous.get("market_history") or {}).get(asset) or []
        new_rows = (current.get("market_history") or {}).get(asset) or []
        dated = {row["date"]: row for row in old_rows if isinstance(row, dict) and isinstance(row.get("date"), str)}
        dated.update({row["date"]: row for row in new_rows if isinstance(row, dict) and isinstance(row.get("date"), str)})
        current.setdefault("market_history", {})[asset] = [dated[day] for day in sorted(dated)]


def publish_public(root: Path, snapshot: dict, repository: str) -> dict:
    """Publish an already-reviewed snapshot; no fetch, score change or remote writes."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("Repository must be OWNER/REPO")
    payload = public_payload(root, snapshot)
    clean = payload["snapshot"]
    records = [_validated_seed(record) for record in (clean.get("score_history") or {}).get("records", [])]
    if not records or clean.get("run_id") not in {record["run_id"] for record in records}:
        raise ValueError("The public report must include its original query history")
    stamp = _instant(clean["generated_at"])
    run_id = clean["run_id"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", run_id):
        raise ValueError("Invalid public run ID")
    day = stamp.astimezone(HK).date().isoformat()
    filename = f"xiaomi-share-{day}-{stamp.astimezone(dt.timezone.utc).strftime('%H%M%S')}-{run_id[:8]}.html"
    html = render_share_html(root, clean)
    nav = (f'<nav aria-label="公开报告操作" style="padding:10px 24px;background:#fff;border-bottom:1px solid #dde7e5;font-size:14px">'
           f'<a href="https://github.com/{escape(repository)}/actions/workflows/refresh-public.yml" target="_blank" rel="noopener noreferrer">手动更新行情（仓库维护者）</a>'
           f' · <a href="https://github.com/{escape(repository)}" target="_blank" rel="noopener noreferrer">查看公开模型与运行记录</a>'
           f' · <a href="{escape(filename)}" download>下载本次离线报告</a>'
           '<span style="display:block;margin-top:5px;color:#526b65">公开页面展示最近成功结果；手动更新完成后重新打开本页。失败不会用缺失行情覆盖上版。没有定时更新。</span></nav>')
    index = re.sub(r"<body([^>]*)>", lambda m: m.group() + nav, html, count=1, flags=re.I)
    contents = {
        root / "public/latest.json": json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        root / "public/score-history.json": json.dumps({"schema_version": 1, "records": records}, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        root / "docs" / filename: html,
        root / "docs/index.html": index,
    }
    # Render and validate the whole bundle before touching any publication file.
    for path, text in contents.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        _replace_latest(path, text)
    return {"run_id": run_id, "market_date": (clean.get("price_metrics", {}).get("xiaomi") or {}).get("last_date"),
            "queries": len(records), "share": filename, "files": [str(path.relative_to(root)) for path in contents]}


def refresh_public(root: Path, repository: str, *, collector=None, now: dt.datetime | None = None) -> dict:
    previous = _read_previous(root)
    seeds = _seed_records(root, previous)
    config = copy.deepcopy(load_config(root))
    reviewed_inputs = public_payload(root, {"config": config})["snapshot"]
    for field in ("public_financial", "public_valuation_assumptions"):
        if reviewed_inputs.get(field, {}) != previous.get(field, {}):
            raise ValueError("Financial or valuation inputs changed; publish a human-reviewed report before market-only refresh")
    model_config = config.get("investment_model") or {}
    model = previous.get("investment_model") or {}
    if model_config.get("version", "2.0.0") != model.get("version") or model_config.get("weights", {}) != model.get("weights", {}):
        raise ValueError("Scoring rules changed; publish a human-reviewed report before market-only refresh")
    config.pop("a_share_watchlist", None)
    config.pop("reviewed_evidence", None)
    with tempfile.TemporaryDirectory(prefix="xiaomi-public-refresh-") as temporary:
        work = Path(temporary)
        (work / "config").mkdir()
        (work / "config/watchlist.json").write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
        (work / "config/reviewed_events_public.json").write_text(json.dumps(previous.get("reviewed_evidence") or {}, ensure_ascii=False), encoding="utf-8")
        current = (collector or collect_snapshot)(work, core_only=True)
        if current.get("run_id") in {record["run_id"] for record in seeds}:
            raise ValueError("A manual refresh requires a new query ID")
        finished = now or dt.datetime.now(dt.timezone.utc)
        if finished.tzinfo is None:
            raise ValueError("Refresh time must be timezone-aware")
        current["generated_at"] = finished.astimezone(dt.timezone.utc).isoformat(timespec="seconds")
        current["run_date"] = finished.astimezone(HK).date().isoformat()
        current.pop("assessment_as_of", None)
        current["report_kind"] = "market_only_refresh"
        market_date = require_completed_hk_close(current, finished)
        current["reviewed_evidence"] = _freeze_evidence(previous, current["generated_at"], market_date)
        current.setdefault("config", {})["reviewed_evidence"] = current["reviewed_evidence"]
        for item in current.get("classified_news", []):
            item["source"] = str(item.get("source") or "RSS") + " · 自动线索（未审阅）"
        _retain_price_history(previous, current)
        current["outlook"] = build_outlook(current)
        current["reference_changes"] = _reference_rows(previous, current)
        current["score_history"] = build_score_history(work, current, seed_records=seeds)
        current["comparison_history"] = build_comparison_history(current)
        current["comparison_history"]["notes"].append("公共手动更新保留此前公开历史价格；本轮同日价格优先，不填补缺失值。不同基准类型不拼接，旧价格不冒充旧评分的当时输入。")
        return publish_public(root, current, repository)
