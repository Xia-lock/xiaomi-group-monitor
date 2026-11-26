from __future__ import annotations
import json
import math
import re
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone
from html import escape
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo
from .comparison_history import build_comparison_history
from .score_history import build_score_history
from .storage import archive_artifact, _replace_latest


ASSET_PATHS = ("/index.html", "/styles.css", "/comparison.js", "/app.js", "/share-export.js")
CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'"
NOTICE = "完整公开研究数据与全部查询记录均已包含，筛选仅决定初始视图，接收方可重新筛选；自动新闻与已核验事件仍分别标注。不含私有持仓、本地配置或原始错误响应。离线文件不自动联网；点击公开来源链接才会打开网页。"
DEFAULT_SHARE_VIEW_STATE = {"schema_version": 1, "scoreHistoryFilters": {"range": "all", "basis": "comparable", "frequency": "all"}}


def _schema(root: Path) -> dict:
    source = (root / "web/share-export.js").read_text(encoding="utf-8")
    match = re.search(r"/\* SHARE_SCHEMA_START \*/\s*(.*?)\s*/\* SHARE_SCHEMA_END \*/", source, re.S)
    if not match:
        raise ValueError("Offline share allowlist is missing")
    return json.loads(match.group(1))


def _safe_url(value) -> str:
    if not isinstance(value, str):
        return ""
    try:
        url = urlsplit(value)
        host = url.hostname or ""
        if url.scheme.lower() not in {"http", "https"} or not host or url.username or url.password:
            return ""
        if (host.lower() in {"localhost", "::1"} or host.lower().endswith((".local", ".localhost"))
                or re.match(r"^(127\.|0\.|10\.|192\.168\.|169\.254\.|172\.(?:1[6-9]|2\d|3[01])\.)", host)):
            return ""
        allowed = {"id", "product_id", "cfrom", "symbol", "ticker", "page", "lang", "locale", "q", "p"}
        query = urlencode([(k, v) for k, v in parse_qsl(url.query, keep_blank_values=True)
                           if k.lower() in allowed or (k == "contentid" and host == "www.capitalfutures.com.tw"
                               and url.path == "/zh-tw/financial/breakingnewsarticle" and re.fullmatch(r"c[0-9]{11}", v))
                           or (k == "param" and host == "web.ifzq.gtimg.cn"
                               and url.path == "/appstock/app/hkfqkline/get"
                               and re.fullmatch(r"hk(?:\d{5}|HSTECH),day,\d{0,8},\d{0,8},\d{1,4},(?:qfq|hfq)?", v))
                           or (k == "param" and host == "web.ifzq.gtimg.cn"
                               and url.path in {"/appstock/app/fqkline/get", "/appstock/app/usfqkline/get"}
                               and v == "usTSLA.OQ,day,,,320,qfq")])
        return urlunsplit((url.scheme.lower(), url.netloc, url.path or "/", query, ""))
    except ValueError:
        return ""


def _scalar(value):
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value if math.isfinite(value) else None
    if not isinstance(value, str):
        return None
    value = re.sub(r"(?:file://|/(?:Users|home|private|tmp|var)/|[A-Za-z]:\\)[^\s<>\"']+", "[本地路径已移除]", value)
    value = re.sub(r"\b(?:Bearer\s+\S+|(?:api[_-]?key|access[_-]?token|password|secret|authorization)\s*[:=]\s*\S+)", "[敏感信息已移除]", value, flags=re.I)
    return re.sub(r"https?://[^\s<>\"']+", lambda match: _safe_url(match.group()), value)


def _project(value, name: str, schema: dict):
    if name == "scalar":
        return _scalar(value)
    if name == "url":
        return _safe_url(value)
    if value is None:
        return None
    if not isinstance(value, dict):
        return {}
    spec, result = schema[name], {}
    for key in spec.get("fields", "").split():
        if key in value:
            result[key] = _scalar(value[key])
    for key in spec.get("urls", "").split():
        if key in value:
            result[key] = _safe_url(value[key])
    for key, child in spec.get("objects", {}).items():
        if key in value:
            result[key] = _project(value[key], child, schema)
    for key, child in spec.get("arrays", {}).items():
        if isinstance(value.get(key), list):
            result[key] = [_project(item, child, schema) for item in value[key]]
    return result


def public_payload(root: Path, snapshot: dict) -> dict:
    """Project reviewed public fields; unknown/nested additions are excluded by default."""
    prepared = dict(snapshot)
    config = snapshot.get("config") or {}
    prepared["public_financial"] = snapshot.get("public_financial") or config.get("manual_financial_snapshot") or {}
    prepared["public_valuation_assumptions"] = snapshot.get("public_valuation_assumptions") or config.get("investment_model") or {}
    prepared["source_statuses"] = [source for source in snapshot.get("source_statuses", [])
                                   if not str(source.get("name", "")).startswith("a_share")]
    clean = _project(prepared, "Snapshot", _schema(root))
    counts = Counter(source.get("status", "missing") for source in clean.get("source_statuses", []))
    return {"snapshot": clean, "source_counts": dict(counts)}


def _json(value) -> str:
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def _display_time(value) -> str:
    """Show a reader-facing Beijing time without changing the source timestamp."""
    if not value:
        return "未记录"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return "时间缺少时区"
        return parsed.astimezone(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M:%S（北京时间）")
    except (TypeError, ValueError):
        return "时间格式未识别"


def render_share_html(root: Path, snapshot: dict, view_state: dict | None = None,
                      exported_at: str | None = None) -> str:
    """Package the existing renderer and whole public snapshot without network dependencies."""
    assets = {name: (root / "web" / name.lstrip("/")).read_text(encoding="utf-8") for name in ASSET_PATHS}
    payload = public_payload(root, snapshot)
    state = _project(DEFAULT_SHARE_VIEW_STATE if view_state is None else view_state, "ViewState", _schema(root))
    state["schema_version"] = 1
    exported_at = exported_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    metadata = {"schema_version": 1, "exported_at": exported_at,
                "data_generated_at": payload["snapshot"].get("generated_at"),
                "assessment_as_of": payload["snapshot"].get("assessment_as_of"),
                "report_kind": payload["snapshot"].get("report_kind"), "full_dataset": True, "notice": NOTICE}
    boot = (f"<script>window.XIAOMI_SNAPSHOT_PAYLOAD={_json(payload)};"
            f"window.XIAOMI_VIEW_STATE={_json(state)};"
            f"window.XIAOMI_SHARE_METADATA={_json(metadata)};"
            f"window.XIAOMI_SHARE_ASSETS={_json(assets)};</script>")
    html = assets["/index.html"]
    css = re.sub(r"</style", r"<\\/style", assets["/styles.css"], flags=re.I)
    html, replaced = re.subn(r'<link\s+rel=[\"\']stylesheet[\"\']\s+href=[\"\']/styles\.css[\"\']\s*/?\s*>',
                             lambda _: f"<style>{css}</style>", html, count=1, flags=re.I)
    if replaced != 1:
        raise ValueError("Report stylesheet template changed")
    for name in (path for path in ASSET_PATHS if path.endswith(".js")):
        tag = f'<script src="{name}"></script>'
        if tag not in html:
            raise ValueError(f"Required report asset missing: {name}")
        js = re.sub(r"</script", r"<\\/script", assets[name], flags=re.I)
        html = html.replace(tag, f'{boot if name == "/comparison.js" else ""}<script>{js}</script>', 1)
    html = re.sub(r"<head([^>]*)>", lambda match: f'{match.group()}<meta http-equiv="Content-Security-Policy" content="{CSP}">', html, count=1, flags=re.I)
    assessment_notice = (f'延期收盘复盘（非当日实时判断） · 行情/评估截点 {escape(_display_time(metadata["assessment_as_of"]))}<br>'
                         if metadata["report_kind"] == "retrospective_close_review" else "")
    observed = payload["snapshot"].get("price_metrics") or {}
    market_notice = "行情日期：" + " · ".join(label + " " + escape(str((observed.get(asset) or {}).get("last_date") or "未取得")) for asset, label in (("xiaomi", "小米"), ("hstech", "恒科"), ("tesla", "Tesla（美东）"))) + "<br>" if observed else ""
    notice = (f'<aside role="note" style="padding:12px 24px;background:#eef6f5;color:#183934;font-size:13px">{assessment_notice}{market_notice}'
              f'离线分享快照 · 数据生成 {escape(_display_time(metadata["data_generated_at"]))} · 导出 {escape(_display_time(exported_at))}'
              f'<br>{NOTICE}</aside>')
    html = re.sub(r"<body([^>]*)>", lambda match: match.group() + notice, html, count=1, flags=re.I)
    external_script = any(re.search(r"\bsrc\s*=", match.group(1), flags=re.I)
                          for match in re.finditer(r"<script\b([^>]*)>[\s\S]*?</script\s*>", html, flags=re.I))
    markup = re.sub(r"<(script|style)\b[^>]*>[\s\S]*?</\1\s*>", "", html, flags=re.I)
    if external_script or re.search(r'<(?:script|iframe|img|video|audio|source)\b[^>]*\bsrc\s*=|<link\b', markup, flags=re.I):
        raise ValueError("Unbundled resource in report template")
    return html


def export_html(root: Path, snapshot: dict) -> Path:
    """Keep the dated/latest archive contract; generated reports are shareable offline."""
    prepared = dict(snapshot)
    prepared["score_history"] = build_score_history(root, snapshot)
    prepared["comparison_history"] = build_comparison_history(prepared)
    html = render_share_html(root, prepared)
    run_date = str(snapshot.get("run_date", ""))
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", run_date):
        raise ValueError("A valid report date is required")
    folder = root / "output/html"
    folder.mkdir(parents=True, exist_ok=True)
    target = archive_artifact(folder / f"xiaomi-outlook-{run_date}.html", snapshot, html)
    _replace_latest(folder / "latest.html", html)
    _replace_latest(root / "web/result.html", html)
    return target
