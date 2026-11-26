"""Read original query-time scores; never re-score or rewrite historical runs."""
from __future__ import annotations

import datetime as dt
import copy
import hashlib
import json
import math
import re
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from typing import Any


# These releases changed evidence/copy or input parsing, not core scoring rules. New versions
# remain separate unless their equivalence has explicitly been established.
EQUIVALENT_RULE_VERSIONS = {version: "2.1.1-2.1.3" for version in ("2.1.1", "2.1.2", "2.1.3")}
LEGACY_MODULES = {"fundamentals", "risk", "robotics_signal", "technology_flow", "tesla_readthrough", "valuation_window"}


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) else None


def _timestamp(value: Any) -> dt.datetime | None:
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        # Historical collector timestamps were UTC. Do not silently reinterpret
        # naive timestamps in the machine's current timezone.
        return parsed.replace(tzinfo=parsed.tzinfo or dt.timezone.utc).astimezone(dt.timezone.utc)
    except (TypeError, ValueError):
        return None


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def _record(snapshot: dict[str, Any], provenance: str) -> dict[str, Any] | None:
    timestamp = _timestamp(snapshot.get("generated_at"))
    if not snapshot.get("run_id") or timestamp is None:
        return None
    scores = snapshot.get("scores") or {}
    model = snapshot.get("investment_model") or {}
    config = snapshot.get("config") or {}
    model_config = config.get("investment_model") or {}
    financial = config.get("manual_financial_snapshot") or {}
    modules = scores.get("modules") if "modules" in scores else model.get("pillars")
    modules = modules if isinstance(modules, dict) else {}
    pillars = {
        str(key): {"score": _number(value.get("score") if isinstance(value, dict) else value),
                   "available": value.get("available") if isinstance(value, dict) and isinstance(value.get("available"), bool) else None}
        for key, value in modules.items()
    }
    is_deep = bool(model) or "hstech_cycle" in pillars
    is_legacy = not is_deep and LEGACY_MODULES.issubset(pillars)
    version = str(model.get("version") or model_config.get("version") or "v2-unversioned") if is_deep else "legacy-unversioned" if is_legacy else "unknown"
    family = "deep-v2" if is_deep else "legacy-six-module" if is_legacy else "unknown"
    guarded = "financial_coverage" in model and "market_freshness" in model
    basis = ("v2 深度模型：财务覆盖与行情日期校验" if guarded else "v2 深度模型：早期评分口径") if is_deep else "旧版六模块：未保存算法版本" if is_legacy else "评分口径未保存"
    period = str(financial.get("period") or "").strip() or None
    financial_as_of = financial.get("as_of") or model.get("financial_as_of")
    rules = {
        "family": family,
        "rule_version": EQUIVALENT_RULE_VERSIONS.get(version, version),
        "weights": model.get("weights", model_config.get("weights")),
        "thresholds": config.get("thresholds"),
        "invalidation_thresholds": model_config.get("invalidation_thresholds"),
        "pillar_keys": sorted(pillars),
        "financial_coverage_guard": "financial_coverage" in model,
        "market_freshness_guard": "market_freshness" in model,
        "explicit_basis": model.get("scoring_basis", model_config.get("scoring_basis", snapshot.get("scoring_basis"))),
    }
    methodology_key = _digest(rules)
    measurement = model_config.get("score_history_metadata") or {}
    measurement_revision = measurement.get("measurement_revision") or ("google-quote-date-v1" if version == "2.1.3" else None)
    measurement_notes = measurement.get("measurement_change_notes") or (["报价日期解析已修复；数据可用性分的变化不代表投资判断转强。"] if version == "2.1.3" else [])
    # Missing method/period cannot establish comparability across observations.
    group = _digest([methodology_key, re.sub(r"\s+", "", period or ""), financial_as_of,
                     snapshot["run_id"] if family == "unknown" or period is None else None])
    metrics = (snapshot.get("price_metrics") or {}).get("xiaomi") or {}
    freshness = model.get("market_freshness") or {}
    sources = [s for s in snapshot.get("source_statuses", []) if isinstance(s, dict) and not str(s.get("name", "")).startswith("a_share")]
    markets = {
        asset: {"status": detail.get("status"), "quote_date": detail.get("quote_date")}
        for asset, detail in (freshness.get("markets") or {}).items()
        if asset in {"xiaomi", "hstech", "tesla"} and isinstance(detail, dict)
    }
    price = _number(metrics.get("last_close"))
    def score(key: str, model_key: str) -> float | None:
        # An explicit historical null is authoritative, not a fallback trigger.
        return _number(scores[key] if key in scores else model.get(model_key))
    return {
        "run_id": str(snapshot["run_id"]), "generated_at": timestamp.isoformat(),
        "run_date": snapshot.get("run_date") or timestamp.astimezone(dt.timezone(dt.timedelta(hours=8))).date().isoformat(),
        "assessment_as_of": snapshot.get("assessment_as_of"),
        "report_kind": snapshot.get("report_kind"),
        "model_version": version, "scoring_basis": basis, "methodology_key": methodology_key,
        "financial_period": period, "financial_as_of": financial_as_of,
        "long_thesis_score": score("long_thesis_score", "composite_score"),
        "risk_score": score("risk_score", "risk_score"), "confidence": score("confidence", "confidence"),
        "pillars": pillars, "market_date": metrics.get("last_date"),
        "price": price if price is not None and price > 0 else None,
        "source_health": {"counts": dict(Counter(str(s.get("status", "unknown")) for s in sources)),
                          "core_current": freshness.get("core_current") if isinstance(freshness.get("core_current"), bool) else None,
                          "markets": markets},
        "provenance": provenance, "comparable_group_id": group,
        "measurement_revision": measurement_revision,
        "measurement_change_notes": [str(note) for note in measurement_notes],
        "measurement_break_metrics": [key for key in measurement.get("measurement_break_metrics", ["confidence"] if version == "2.1.3" else []) if key in {"confidence", "long_thesis_score", "risk_score"}],
    }


def _validated_seed(record: Any) -> dict[str, Any]:
    """Accept saved public records, not snapshots or re-created score inputs."""
    scalar_fields = set("run_id generated_at run_date assessment_as_of report_kind model_version scoring_basis methodology_key financial_period financial_as_of long_thesis_score risk_score confidence market_date price provenance comparable_group_id measurement_revision reconciled_conflict segment_id break_before version_changed".split())
    array_fields = set("measurement_change_notes measurement_break_metrics break_reasons change_notes metric_breaks".split())
    object_fields = {"pillars", "source_health", "metric_segment_ids"}
    required = {"run_id", "generated_at", "model_version", "methodology_key", "financial_period", "financial_as_of", "comparable_group_id", "segment_id", "measurement_revision", "measurement_break_metrics", "metric_segment_ids", "long_thesis_score", "risk_score", "confidence"}
    if not isinstance(record, dict) or not required.issubset(record) or set(record) - scalar_fields - array_fields - object_fields:
        raise ValueError("Public score seed has missing or unknown fields")
    try:
        instant = dt.datetime.fromisoformat(record["generated_at"].replace("Z", "+00:00"))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Public score seed timestamp is invalid") from None
    if instant.tzinfo is None or not isinstance(record["run_id"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", record["run_id"]):
        raise ValueError("Public score seed requires an ID and timezone-aware timestamp")
    if not isinstance(record["segment_id"], str) or not re.fullmatch(r"segment-\d+", record["segment_id"]):
        raise ValueError("Public score seed segment is invalid")
    for key in scalar_fields & record.keys():
        value = record[key]
        if value is not None and not isinstance(value, (str, bool, int, float)):
            raise ValueError("Public score seed contains nested private fields")
        if isinstance(value, (int, float)) and not math.isfinite(value):
            raise ValueError("Public score seed contains a non-finite number")
    for key in ("long_thesis_score", "risk_score", "confidence"):
        value = record[key]
        if value is not None and (type(value) not in (int, float) or not 0 <= value <= 100):
            raise ValueError("Public score seed score is invalid")
    for key in array_fields & record.keys():
        if not isinstance(record[key], list) or any(not isinstance(v, str) for v in record[key]):
            raise ValueError("Public score seed notes must be strings")
    metric_keys = {"long_thesis_score", "risk_score", "confidence"}
    if not isinstance(record["metric_segment_ids"], dict) or set(record["metric_segment_ids"]) != metric_keys or any(not isinstance(v, str) for v in record["metric_segment_ids"].values()):
        raise ValueError("Public score seed metric segments are invalid")
    pillars = record.get("pillars", {})
    if not isinstance(pillars, dict):
        raise ValueError("Public score seed pillars are invalid")
    for key, item in pillars.items():
        if key not in LEGACY_MODULES | {"hstech_cycle", "core_devices", "ecosystem_aiot", "ev_manufacturing", "ai_cloud_models", "vla_data_loop", "supply_chain", "tesla_v3_readthrough"} or not isinstance(item, dict) or set(item) - {"score", "available"}:
            raise ValueError("Public score seed has an unknown pillar field")
        if item.get("score") is not None and (type(item["score"]) not in (int, float) or not math.isfinite(item["score"]) or not 0 <= item["score"] <= 100):
            raise ValueError("Public score seed pillar score is invalid")
        if item.get("available") is not None and not isinstance(item["available"], bool):
            raise ValueError("Public score seed pillar availability is invalid")
    health = record.get("source_health", {})
    if not isinstance(health, dict) or set(health) - {"counts", "core_current", "markets"}:
        raise ValueError("Public score seed source health is invalid")
    if health.get("core_current") is not None and not isinstance(health["core_current"], bool):
        raise ValueError("Public score seed core status is invalid")
    if not isinstance(health.get("counts", {}), dict) or any(k not in {"ok", "ok_fallback", "ok_cached", "ok_latest_only", "ok_proxy", "missing", "error", "optional_missing", "stale", "partial"} or type(v) is not int or v < 0 for k, v in health.get("counts", {}).items()):
        raise ValueError("Public score seed source counts are invalid")
    if not isinstance(health.get("markets", {}), dict):
        raise ValueError("Public score seed markets are invalid")
    for asset, item in health.get("markets", {}).items():
        if asset not in {"xiaomi", "hstech", "tesla"} or not isinstance(item, dict) or set(item) - {"status", "quote_date"} or any(v is not None and not isinstance(v, str) for v in item.values()):
            raise ValueError("Public score seed market detail is invalid")
    return copy.deepcopy(record)


def build_score_history(root: Path, current_snapshot: dict[str, Any] | None = None,
                        *, seed_records: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Merge SQLite < dated JSON < versioned run JSON < current snapshot.

    Same-day runs retain their IDs. Snapshot history fields are deliberately never
    traversed, so stored exports cannot recursively amplify subsequent exports.
    An old snapshot is an as-of view and cannot see future database runs.
    """
    records: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []
    cutoff = _timestamp((current_snapshot or {}).get("generated_at"))
    skipped = Counter()
    seed_ids = set()
    for item in seed_records or []:
        record = _validated_seed(item)
        if cutoff is not None and _timestamp(record["generated_at"]) > cutoff:
            raise ValueError("Public score seed is later than the new query")
        if record["run_id"] in seed_ids:
            raise ValueError("Public score seed contains duplicate query IDs")
        records[record["run_id"]] = record
        seed_ids.add(record["run_id"])

    def add(snapshot: Any, provenance: str) -> None:
        if not isinstance(snapshot, dict):
            skipped["invalid"] += 1
            return
        try:
            record = _record(snapshot, provenance)
        except (TypeError, ValueError, AttributeError):
            record = None
        if record is None:
            skipped["invalid"] += 1
            return
        if cutoff is not None and _timestamp(record["generated_at"]) > cutoff:
            skipped["future"] += 1
            return
        previous = records.get(record["run_id"])
        fields = ("long_thesis_score", "risk_score", "confidence", "model_version", "pillars")
        record["reconciled_conflict"] = bool(previous and (previous.get("reconciled_conflict") or any(previous[k] != record[k] for k in fields)))
        records[record["run_id"]] = record
        seed_ids.discard(record["run_id"])

    db = root / "data" / "monitor.db"
    if db.exists():
        try:
            with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as conn:
                conn.row_factory = sqlite3.Row
                for row in conn.execute("SELECT run_id, generated_at, run_date, long_thesis_score, risk_score, confidence, payload_json FROM runs"):
                    try:
                        snapshot = json.loads(row["payload_json"])
                        if not isinstance(snapshot, dict):
                            raise ValueError("not a snapshot")
                    except (ValueError, TypeError):
                        snapshot = {key: row[key] for key in ("run_id", "generated_at", "run_date")}
                        snapshot["scores"] = {key: row[key] for key in ("long_thesis_score", "risk_score", "confidence")}
                        skipped["damaged_payload"] += 1
                    add(snapshot, "sqlite")
        except sqlite3.Error:
            warnings.append("SQLite 历史不可读，使用可读取的运行版本/日期归档与当前快照；未归档的旧查询可能缺失。")
    elif not seed_records:
        warnings.append("未找到 SQLite 历史，使用运行版本/日期归档与当前快照；未版本归档的旧查询可能缺失。")
    json_folder = root / "output" / "json"
    paths = [*sorted(json_folder.glob("????-??-??-xiaomi-monitor.json")),
             *sorted((json_folder / "runs").glob("????-??-??/*-r??????.json"))]
    for path in paths:
        try:
            add(json.loads(path.read_text(encoding="utf-8")), "dated_json")
        except (OSError, ValueError, TypeError):
            skipped["invalid"] += 1
    if current_snapshot is not None:
        add(current_snapshot, "current_snapshot")
    result = sorted(records.values(), key=lambda item: (_timestamp(item["generated_at"]), item["run_id"]))
    previous = None
    segment = 0
    for record in result:
        if record["run_id"] in seed_ids:
            # A public export already contains the reviewed break/measurement
            # boundaries. Preserve those, scores and timestamps byte-for-byte.
            segment = max(segment, int(record["segment_id"].split("-")[1]))
            previous = record
            continue
        reasons = []
        changes = []
        if previous is None:
            reasons.append("首个历史记录")
        else:
            if record["model_version"] != previous["model_version"]:
                changes.append(f"模型版本 {previous['model_version']} → {record['model_version']}")
            if record["methodology_key"] != previous["methodology_key"]:
                reasons.append("评分版本、权重或校验口径变化")
            if (record["financial_period"], record["financial_as_of"]) != (previous["financial_period"], previous["financial_as_of"]):
                reasons.append("财务观察期或发布日期变化")
            if record["comparable_group_id"] != previous["comparable_group_id"] and not reasons:
                reasons.append("缺少可比评分口径或财务期")
        if reasons:
            segment += 1
        record.update(segment_id=f"segment-{segment}", break_before=bool(reasons), break_reasons=reasons,
                      version_changed=bool(changes), change_notes=changes)
        measurement_changed = previous is not None and record["measurement_revision"] != previous["measurement_revision"]
        record["metric_breaks"] = sorted(set(record["measurement_break_metrics"] + previous["measurement_break_metrics"])) if measurement_changed else []
        # Persistent per-metric segments survive daily-last/window filtering that
        # may omit the first point carrying a measurement transition marker.
        record["metric_segment_ids"] = {
            key: f"segment-{segment}" + (f":{record['measurement_revision']}" if key in record["measurement_break_metrics"] else "")
            for key in ("long_thesis_score", "risk_score", "confidence")
        }
        previous = record
    if skipped["invalid"]:
        warnings.append(f"跳过 {skipped['invalid']} 个损坏或缺少运行标识/时间的存档。")
    if skipped["damaged_payload"]:
        warnings.append(f"{skipped['damaged_payload']} 个数据库明细损坏，仅保留原评分列并隔离未知口径。")
    if skipped["future"]:
        warnings.append("已排除当前快照生成时点之后的运行，避免历史视图混入未来记录。")
    return {
        "schema_version": 1, "records": result, "record_count": len(result),
        "day_count": len({r["run_date"] for r in result}), "warnings": warnings,
        "notes": [
            "保留历次查询的原始留存评分，不按今天的模型重算，不是股票价格回测或收益曲线。",
            "按运行 ID 去重：当前快照优先，其次最新运行版本归档、日期归档、SQLite及显式公开历史种子；同日不同运行全部保留，同一运行审阅修订不新增查询。",
            "缺失分数为 null，真实 0 分仍为 0；不可比口径断线，不能把版本切换当作观点变化。",
            "2.1.1–2.1.3 已确认核心与风险评分规则相同；2.1.3 报价日期解析修复单独切断数据可用性分的比较。其他版本按记录的规则与财务期分段。",
            "数据可用性评分不是上涨概率；历史低分可能来自行情或来源失效。未保存完整算法指纹的旧记录不保证严格可比。",
            "新归档按真实生成时间和运行 ID 留存版本，日期文件保留首次内容；启用版本归档前已被覆盖且未另存的更早内容无法恢复。",
        ],
    }
