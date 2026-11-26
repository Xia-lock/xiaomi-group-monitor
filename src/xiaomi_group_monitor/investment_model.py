from __future__ import annotations

import datetime as dt
import math
from statistics import mean
from typing import Any
from zoneinfo import ZoneInfo

from .scoring import clean_dated_bars, finite_number
from .trading_calendar import (hk_calendar_metadata, hk_completed_session, hk_sessions_between,
                               is_us_trading_day, us_calendar_metadata, us_completed_session,
                               us_sessions_between)


PILLAR_FIELDS = {
    "core_devices": ("smartphone_shipments_yoy_pct", "smartphone_asp_yoy_pct", "smartphone_gross_margin_pct", "premium_smartphone_mix_china_pct", "internet_services_gross_margin_pct"),
    "ecosystem_aiot": ("aiot_connected_devices_yoy_pct", "aiot_users_5plus_devices_yoy_pct", "mi_home_app_mau_yoy_pct", "ai_assistant_mau_yoy_pct", "iot_lifestyle_revenue_yoy_pct", "iot_lifestyle_gross_margin_pct", "wearable_bands_global_rank", "tws_global_rank"),
    "ev_manufacturing": ("smart_ev_deliveries_yoy_pct", "smart_ev_ai_new_initiatives_revenue_yoy_pct", "smart_ev_ai_new_initiatives_gross_margin_pct", "smart_ev_ai_new_initiatives_operating_loss_rmb_billion", "smart_ev_ai_new_initiatives_operating_loss_q1_rmb_billion", "smart_ev_deliveries"),
    "ai_cloud_models": ("rd_expense_yoy_pct", "ai_other_revenue_rmb_billion", "mimo_v25_weekly_tokens_trillion"),
    "vla_data_loop": ("robotics_1_pretraining_hours", "robotics_1_posttraining_hours", "robot_factory_best_task_success_pct", "robot_factory_other_task_success_floor_pct"),
    "supply_chain": ("smartphone_gross_margin_pct", "smart_ev_ai_new_initiatives_gross_margin_pct", "robot_factory_best_task_success_pct"),
}
RISK_FIELDS = ("group_revenue_yoy_pct", "smartphone_shipments_yoy_pct", "smartphone_gross_margin_pct",
               "smart_ev_ai_new_initiatives_gross_margin_pct", "smart_ev_ai_new_initiatives_operating_loss_rmb_billion")


def _coverage(financial: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    missing = [key for key in fields if finite_number(financial.get(key)) is None]
    return {"available": not missing, "coverage_pct": round(100 * (len(fields) - len(missing)) / len(fields), 1), "missing_fields": missing}


def _missing_pillar(financial: dict[str, Any], name: str) -> dict[str, Any] | None:
    coverage = _coverage(financial, PILLAR_FIELDS[name])
    if not coverage["available"]:
        return {**coverage, "score": None, "notes": ["必要财务/运营字段缺失，暂停该模块评分", *coverage["missing_fields"]]}
    return None


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def build_deep_investment_model(
    config: dict[str, Any],
    price_metrics: dict[str, dict[str, Any]],
    chart_payloads: dict[str, dict[str, Any] | None],
    source_statuses: list[dict[str, Any]],
    repos: list[dict[str, Any]],
    classified_news: list[dict[str, Any]],
    hstech_source_status: str,
    fx_rate: float | None,
    fx_source_status: str,
    as_of: dt.datetime | None = None,
) -> dict[str, Any]:
    """Build the transparent Xiaomi deep-investment model.

    Financial inputs are deliberately sourced from the dated manual snapshot.
    Market-cycle inputs are refreshed on every run. The result separates
    business quality, optionality, risk and data confidence.
    """
    model_config = config.get("investment_model") or {}
    financial = dict(config.get("manual_financial_snapshot") or {})
    # Old archives used an explicit Q1 comparator. New quarters supply their
    # actual preceding quarter; never relabel the old Q1 value as Q2.
    if "smart_ev_ai_new_initiatives_operating_loss_prior_rmb_billion" in financial:
        financial["smart_ev_ai_new_initiatives_operating_loss_q1_rmb_billion"] = financial["smart_ev_ai_new_initiatives_operating_loss_prior_rmb_billion"]
    cycle = calculate_hstech_cycle(
        price_metrics.get("xiaomi") or {},
        price_metrics.get("hstech") or {},
        chart_payloads.get("xiaomi"),
        chart_payloads.get("hstech"),
        is_proxy=hstech_source_status == "ok_proxy",
    )

    pillars = {
        "hstech_cycle": {
            "score": cycle["score"],
            "notes": cycle["notes"],
            "available": cycle["score"] is not None,
        },
        "core_devices": _score_core_devices(financial),
        "ecosystem_aiot": _score_ecosystem_aiot(financial),
        "ev_manufacturing": _score_ev_manufacturing(financial),
        "ai_cloud_models": _score_ai_cloud_models(financial, repos, as_of=as_of),
        "vla_data_loop": _score_vla_data_loop(financial, repos),
        "supply_chain": _score_supply_chain(financial, classified_news),
        "tesla_v3_readthrough": _score_tesla_v3(model_config),
    }
    weights = model_config.get("weights") or {}
    for name, pillar in pillars.items():
        if name in PILLAR_FIELDS:
            pillar.update(_coverage(financial, PILLAR_FIELDS[name]))
        pillar.setdefault("available", pillar.get("score") is not None)
    valid_names = [name for name in pillars if pillars[name]["available"] and pillars[name].get("score") is not None]
    composite = sum(
        float(pillars[name]["score"]) * float(weights.get(name, 0.0))
        for name in valid_names
    )
    weight_total = sum(float(weights.get(name, 0.0)) for name in pillars)
    available_weight = sum(float(weights.get(name, 0.0)) for name in valid_names)
    composite = composite / weight_total if weight_total and available_weight == weight_total else None
    financial_fields = tuple(sorted({"group_revenue_yoy_pct", *(key for fields in PILLAR_FIELDS.values() for key in fields)}))
    financial_coverage = _coverage(financial, financial_fields)
    freshness = market_freshness(price_metrics, as_of)

    risk = _score_risk(financial, cycle, model_config)
    confidence = _score_confidence(
        source_statuses,
        cycle,
        fx_rate,
        fx_source_status,
        financial.get("as_of"),
        price_metrics=price_metrics,
        as_of=as_of,
    )
    confidence *= financial_coverage["coverage_pct"] / 100
    valuation = calculate_sotp(
        model_config,
        financial,
        fx_rate=fx_rate,
        current_price_hkd=(price_metrics.get("xiaomi") or {}).get("last_close"),
    )
    v3 = _v3_benchmark(model_config)
    alerts = _build_alerts(financial, cycle, model_config, v3)
    alerts.extend(_reviewed_monitor_alerts(config.get("reviewed_evidence") or {}, as_of))
    narrative_chain = _build_narrative_chain(financial)
    composite = round(clamp(composite), 1) if composite is not None else None
    risk_coverage = _coverage(financial, RISK_FIELDS)
    risk_score = round(clamp(risk), 1) if risk_coverage["available"] and isinstance(financial.get("cloud_standalone_revenue_verified"), bool) else None
    confidence_score = round(clamp(confidence, 0, 95), 1)
    return {
        "version": model_config.get("version", "2.0.0"),
        "model_as_of": model_config.get("as_of"),
        "financial_as_of": financial.get("as_of"),
        "composite_score": composite,
        "risk_score": risk_score,
        "confidence": confidence_score,
        "confidence_label": "数据可用性评分（非统计置信度）",
        "score_note": "启发式证据和风险评分，未经收益预测校准，不代表上涨概率或预期回报。",
        "financial_coverage": financial_coverage,
        "risk_coverage": risk_coverage,
        "pillar_weight_coverage_pct": round(100 * available_weight / weight_total, 1) if weight_total else 0,
        "market_freshness": freshness,
        "stance": _stance(composite, risk_score, confidence_score, cycle.get("phase")),
        "weights": weights,
        "pillars": pillars,
        "cycle": cycle,
        "valuation": valuation,
        "tesla_v3_benchmark": v3,
        "narrative_chain": narrative_chain,
        "alerts": alerts,
    }


def calculate_hstech_cycle(
    xiaomi_metrics: dict[str, Any],
    hstech_metrics: dict[str, Any],
    xiaomi_payload: dict[str, Any] | None,
    hstech_payload: dict[str, Any] | None,
    is_proxy: bool = False,
) -> dict[str, Any]:
    notes: list[str] = []
    if is_proxy:
        notes.append("恒科指数不可用，使用 3033.HK ETF 代理")
    if (not hstech_metrics.get("available") or not hstech_metrics.get("history_available")
            or any(hstech_metrics.get(key) is None for key in ("sma20", "sma50", "sma200", "return_20d_pct", "return_60d_pct"))):
        return {
            "phase": "数据不足",
            "score": None,
            "is_proxy": is_proxy,
            "aligned_days": 0,
            "xiaomi_relative_20d_pct": None,
            "xiaomi_relative_60d_pct": None,
            "beta_60d": None,
            "correlation_60d": None,
            "notes": [*notes, "缺少恒科完整200日历史/均线，暂停完整周期判定"],
        }

    h20 = _number(hstech_metrics.get("return_20d_pct"))
    h60 = _number(hstech_metrics.get("return_60d_pct"))
    drawdown = abs(_number(hstech_metrics.get("drawdown_from_52w_high_pct")))
    above20 = hstech_metrics.get("above_sma20") is True
    above50 = hstech_metrics.get("above_sma50") is True
    above200 = hstech_metrics.get("above_sma200") is True

    if above20 and above50 and above200 and h20 > 0:
        phase = "风险偏好扩张"
    elif above20 and h20 > 0 and not above200:
        phase = "修复反弹"
    elif not above20 and not above50 and h20 < 0 and drawdown >= 25:
        phase = "深度收缩"
    elif not above20 and h20 < 0:
        phase = "回撤/去估值"
    else:
        phase = "震荡过渡"

    score = 50.0
    score += 10 if above20 else -10
    score += 10 if above50 else -8
    score += 12 if above200 else -10
    score += max(-12, min(12, h20 * 0.8))
    if drawdown >= 30:
        score -= 8

    aligned = _aligned_closes(xiaomi_payload, hstech_payload)
    x20 = _period_return(aligned[0], 20)
    x60 = _period_return(aligned[0], 60)
    b20 = _period_return(aligned[1], 20)
    b60 = _period_return(aligned[1], 60)
    rel20 = x20 - b20 if x20 is not None and b20 is not None else None
    rel60 = x60 - b60 if x60 is not None and b60 is not None else None
    beta, correlation = _beta_and_correlation(aligned[0], aligned[1], 60)
    if rel20 is not None:
        if rel20 >= 5:
            notes.append("小米近20日显著跑赢恒科")
        elif rel20 <= -5:
            notes.append("小米近20日显著跑输恒科")
    notes.append(f"恒科阶段：{phase}")
    return {
        "phase": phase,
        "score": round(clamp(score), 1),
        "is_proxy": is_proxy,
        "aligned_days": len(aligned[0]),
        "hstech_return_20d_pct": _round_optional(h20),
        "hstech_return_60d_pct": _round_optional(h60),
        "hstech_drawdown_pct": _round_optional(-drawdown),
        "xiaomi_relative_20d_pct": _round_optional(rel20),
        "xiaomi_relative_60d_pct": _round_optional(rel60),
        "beta_60d": _round_optional(beta),
        "correlation_60d": _round_optional(correlation),
        "notes": notes,
    }


def calculate_sotp(
    model_config: dict[str, Any],
    financial: dict[str, Any],
    fx_rate: float | None,
    current_price_hkd: float | None,
) -> dict[str, Any]:
    valuation = model_config.get("valuation") or {}
    required = ("smartphone_revenue_rmb_billion", "iot_lifestyle_revenue_rmb_billion", "internet_services_revenue_rmb_billion", "smart_ev_revenue_rmb_billion", "ai_other_revenue_rmb_billion", "group_revenue_rmb_billion", "smartphone_aiot_revenue_rmb_billion", "cash_resources_rmb_billion", "total_borrowings_rmb_billion", "diluted_shares_billion")
    coverage = _coverage(financial, required)
    invalid = [key for key in required if finite_number(financial.get(key)) is not None and finite_number(financial.get(key)) < 0]
    if not coverage["available"] or invalid or _number(financial.get("diluted_shares_billion")) <= 0:
        return {**coverage, "available": False, "method": valuation.get("method"), "scenarios": {},
                "invalid_fields": invalid, "current_price_hkd": current_price_hkd, "warnings": ["缺少必要估值字段或有效股数，暂停SOTP计算；缺失值不按零处理。"]}
    fallback_fx = float(valuation.get("fx_fallback_hkd_per_rmb", 1.08))
    live_fx = finite_number(fx_rate)
    fx = live_fx if live_fx is not None and live_fx > 0 else fallback_fx
    shares = float(financial["diluted_shares_billion"])
    run_rate = {
        "smartphones": _number(financial.get("smartphone_revenue_rmb_billion")) * 4,
        "iot_lifestyle": _number(financial.get("iot_lifestyle_revenue_rmb_billion")) * 4,
        "internet_services": _number(financial.get("internet_services_revenue_rmb_billion")) * 4,
        "smart_ev": _number(financial.get("smart_ev_revenue_rmb_billion")) * 4,
        "ai_other": _number(financial.get("ai_other_revenue_rmb_billion")) * 4,
    }
    cash_resources = _number(financial["cash_resources_rmb_billion"])
    borrowings = _number(financial["total_borrowings_rmb_billion"])
    core_unmodeled = _number(financial["smartphone_aiot_revenue_rmb_billion"]) - sum(run_rate[key] / 4 for key in ("smartphones", "iot_lifestyle", "internet_services"))
    group_unmodeled = _number(financial["group_revenue_rmb_billion"]) - sum(run_rate.values()) / 4
    scenarios: dict[str, Any] = {}
    for name in ("bear", "base", "bull"):
        assumptions = (valuation.get("scenarios") or {}).get(name) or {}
        multiples = assumptions.get("multiples") or {}
        segment_values = {
            key: round(revenue * _number(multiples.get(key)), 1)
            for key, revenue in run_rate.items()
        }
        capital_bridge = cash_resources * _number(assumptions.get("capital_resource_haircut")) - borrowings
        equity_value = sum(segment_values.values()) + capital_bridge
        per_share_hkd = equity_value * fx / shares if shares else None
        comparison = None
        if per_share_hkd is not None and current_price_hkd:
            comparison = (per_share_hkd / float(current_price_hkd) - 1.0) * 100.0
        scenarios[name] = {
            "segment_values_rmb_billion": segment_values,
            "capital_bridge_rmb_billion": round(capital_bridge, 1),
            "equity_value_rmb_billion": round(equity_value, 1),
            "per_share_hkd": _round_optional(per_share_hkd),
            "vs_current_price_pct": _round_optional(comparison),
            "multiples": multiples,
        }
    return {
        "available": True,
        "coverage_pct": 100.0,
        "method": valuation.get("method"),
        "run_rate_revenue_rmb_billion": {k: round(v, 1) for k, v in run_rate.items()},
        "fx_hkd_per_rmb": round(fx, 5),
        "fx_is_fallback": live_fx is None or live_fx <= 0,
        "diluted_shares_billion": shares,
        "current_price_hkd": current_price_hkd,
        "scenarios": scenarios,
        "capital_bridge_method": "金融资源 × 情景资产折扣 − 全额借款；净负债保留负值",
        "revenue_reconciliation": {
            "group_quarter_revenue_rmb_billion": financial["group_revenue_rmb_billion"],
            "modeled_quarter_revenue_rmb_billion": round(sum(run_rate.values()) / 4, 3),
            "unmodeled_core_quarter_revenue_rmb_billion": round(core_unmodeled, 3),
            "unmodeled_group_quarter_revenue_rmb_billion": round(group_unmodeled, 3),
            "unmodeled_valuation_policy": "未分配收入暂不赋值，不隐含其价值为零；需来源拆分后纳入。",
        },
        "warnings": [*(valuation.get("warnings") or []),
                     "季度收入乘4为静态年化，忽略季节性、利润率及资本开支；各情景无概率含义。",
                     "稀释股数可能来自EPS加权平均股数，仅作为代理；未经期末在外股数与回购对账，每股价值仅供敏感度参考。",
                     f"未建模核心收入 {core_unmodeled:.3f}bn/季；集团收入对账剩余 {group_unmodeled:.3f}bn/季。"],
    }


def _score_core_devices(financial: dict[str, Any]) -> dict[str, Any]:
    if missing := _missing_pillar(financial, "core_devices"):
        return missing
    score = 50.0
    notes: list[str] = []
    shipment_yoy = _number(financial.get("smartphone_shipments_yoy_pct"))
    asp_yoy = _number(financial.get("smartphone_asp_yoy_pct"))
    phone_margin = _number(financial.get("smartphone_gross_margin_pct"))
    premium_mix = _number(financial.get("premium_smartphone_mix_china_pct"))
    internet_margin = _number(financial.get("internet_services_gross_margin_pct"))
    if shipment_yoy < -15:
        score -= 18
        notes.append(f"手机出货同比 {shipment_yoy:.1f}%，量承压")
    elif shipment_yoy > 0:
        score += 8
    if asp_yoy >= 15:
        score += 15
        notes.append(f"手机 ASP 同比 +{asp_yoy:.1f}%，高端化有效")
    if phone_margin < 10:
        score -= 12
        notes.append(f"手机毛利率仅 {phone_margin:.1f}%，零部件成本挤压")
    elif phone_margin >= 12:
        score += 8
    if premium_mix >= 30:
        score += 10
        notes.append(f"中国高端机占比 {premium_mix:.1f}%")
    if internet_margin >= 70:
        score += 12
        notes.append(f"互联网服务毛利率 {internet_margin:.1f}% 提供利润缓冲")
    return {"score": round(clamp(score), 1), "notes": notes}


def _score_ecosystem_aiot(financial: dict[str, Any]) -> dict[str, Any]:
    if missing := _missing_pillar(financial, "ecosystem_aiot"):
        return missing
    score = 45.0
    notes: list[str] = []
    device_yoy = _number(financial.get("aiot_connected_devices_yoy_pct"))
    multi_yoy = _number(financial.get("aiot_users_5plus_devices_yoy_pct"))
    home_yoy = _number(financial.get("mi_home_app_mau_yoy_pct"))
    assistant_yoy = _number(financial.get("ai_assistant_mau_yoy_pct"))
    revenue_yoy = _number(financial.get("iot_lifestyle_revenue_yoy_pct"))
    margin = _number(financial.get("iot_lifestyle_gross_margin_pct"))
    score += min(15, max(-10, device_yoy * 0.8))
    score += min(15, max(-10, multi_yoy * 0.7))
    score += min(8, max(-6, home_yoy * 0.6))
    score += min(8, max(-6, assistant_yoy * 0.5))
    if revenue_yoy < -10:
        score -= 12
        notes.append(f"IoT 收入同比 {revenue_yoy:.1f}%，连接增长尚未转成当期收入")
    if margin >= 20:
        score += 7
    notes.extend(
        [
            f"AIoT 设备同比 +{device_yoy:.1f}%",
            f"5台以上设备用户同比 +{multi_yoy:.1f}%",
            f"可穿戴全球第 {int(_number(financial.get('wearable_bands_global_rank')))}；TWS 全球第 {int(_number(financial.get('tws_global_rank')))}",
        ]
    )
    return {"score": round(clamp(score), 1), "notes": notes}


def _score_ev_manufacturing(financial: dict[str, Any]) -> dict[str, Any]:
    if missing := _missing_pillar(financial, "ev_manufacturing"):
        return missing
    score = 45.0
    notes: list[str] = []
    delivery_yoy = _number(financial.get("smart_ev_deliveries_yoy_pct"))
    revenue_yoy = _number(financial.get("smart_ev_ai_new_initiatives_revenue_yoy_pct"))
    margin = _number(financial.get("smart_ev_ai_new_initiatives_gross_margin_pct"))
    loss = _number(financial.get("smart_ev_ai_new_initiatives_operating_loss_rmb_billion"))
    prior_loss = _number(
        financial.get("smart_ev_ai_new_initiatives_operating_loss_q1_rmb_billion")
    )
    score += min(18, max(-12, delivery_yoy * 0.6))
    score += min(10, max(-8, revenue_yoy * 0.45))
    if margin >= 18:
        score += 10
    elif margin < 16:
        score -= 10
    if loss > 0:
        score -= min(12, loss * 3)
    if prior_loss and loss < prior_loss:
        score += 6
        notes.append(f"分部经营亏损由 {financial.get('smart_ev_comparison_period', '2026 Q1')} 的 {prior_loss:.1f}bn 收窄至 {loss:.1f}bn")
    elif prior_loss and loss > prior_loss:
        notes.append(f"分部经营亏损较 {financial.get('smart_ev_comparison_period', '2026 Q1')} 的 {prior_loss:.1f}bn 扩大至 {loss:.1f}bn")
    notes.extend(
        [
            f"EV 交付同比 {delivery_yoy:+.1f}% 至 {int(_number(financial.get('smart_ev_deliveries'))):,} 辆",
            f"EV/AI/新业务毛利率 {margin:.1f}%",
        ]
    )
    return {"score": round(clamp(score), 1), "notes": notes}


def _score_ai_cloud_models(financial: dict[str, Any], repos: list[dict[str, Any]], as_of: dt.datetime | None = None) -> dict[str, Any]:
    if missing := _missing_pillar(financial, "ai_cloud_models"):
        return missing
    score = 42.0
    notes: list[str] = []
    rd_yoy = _number(financial.get("rd_expense_yoy_pct"))
    ai_revenue = _number(financial.get("ai_other_revenue_rmb_billion"))
    token_usage = _number(financial.get("mimo_v25_weekly_tokens_trillion"))
    active = _active_repo_names(repos, 75, as_of=as_of)
    if rd_yoy >= 15:
        score += 10
    if ai_revenue > 0:
        score += 9
        notes.append(f"{financial.get('period', '原观察期')} AI/其他相关收入合计 {ai_revenue:.1f}bn，但口径并非纯模型收入")
    if token_usage >= 5:
        score += 10
        notes.append(f"MiMo-V2.5：2026年7月20–26日OpenRouter用量 {token_usage:.1f}T tokens（历史观察周）")
    if any("MiMo" in name or "miloco" in name for name in active):
        score += 10
        notes.append("MiMo/Miloco 开源仓库近期活跃")
    if not financial.get("cloud_standalone_revenue_verified"):
        score -= 9
        notes.append("未披露独立云收入、客户留存与云毛利，云叙事保持折价")
        score = min(score, 68.0)
    return {"score": round(clamp(score), 1), "notes": notes}


def _score_vla_data_loop(financial: dict[str, Any], repos: list[dict[str, Any]]) -> dict[str, Any]:
    if missing := _missing_pillar(financial, "vla_data_loop"):
        return missing
    score = 35.0
    notes: list[str] = []
    pretrain = _number(financial.get("robotics_1_pretraining_hours"))
    posttrain = _number(financial.get("robotics_1_posttraining_hours"))
    best = _number(financial.get("robot_factory_best_task_success_pct"))
    floor = _number(financial.get("robot_factory_other_task_success_floor_pct"))
    names = [str((repo.get("payload") or {}).get("full_name") or "") for repo in repos]
    if pretrain >= 100000:
        score += 15
    if posttrain >= 10000:
        score += 10
    if any(name.endswith("Xiaomi-Robotics-1") for name in names):
        score += 10
    if best >= 95 and floor >= 85:
        score += 14
        notes.append(f"公司披露自攻螺母双侧上料任务成功率 {best:.0f}%，两个新增任务各 {floor:.0f}%；缺样本分母、跨班次复现及干预统计")
    if not financial.get("robotics_external_revenue_verified"):
        score -= 12
        notes.append("尚无多站点部署、外部订单、单机成本或机器人收入")
    notes.append(f"XR-1 预训练 {int(pretrain):,}h，后训练 {int(posttrain):,}h")
    return {"score": round(clamp(score), 1), "notes": notes}


def _score_supply_chain(
    financial: dict[str, Any], classified_news: list[dict[str, Any]]
) -> dict[str, Any]:
    if missing := _missing_pillar(financial, "supply_chain"):
        return missing
    score = 45.0
    notes = [f"{financial.get('period', '原观察期')}手机毛利{_number(financial.get('smartphone_gross_margin_pct')):.1f}%，关键零部件成本承压；最新存储价格需分品类复核。供应链固定成本折价仍按既有模型保留，需另行复核才调整。"]
    score -= 12
    if _number(financial.get("robot_factory_best_task_success_pct")) >= 95:
        score += 10
        notes.append("小米汽车工厂已提供机器人任务验证场景")
    transfer_hits = [
        item for item in classified_news if (item.get("tags") or {}).get("technology_flow")
    ]
    if transfer_hits:
        notes.append(f"供应链/VLA 关键词命中 {len(transfer_hits)} 条，仅作检索线索，不计入评分；需订单或公告复核")
    score -= 8
    notes.append("未找到特斯拉到小米的直接技术转移或供应商订单证据")
    return {"score": round(clamp(score), 1), "notes": notes}


def _score_tesla_v3(model_config: dict[str, Any]) -> dict[str, Any]:
    benchmark = _v3_benchmark(model_config)
    return {
        "score": benchmark["score"],
        "notes": [benchmark["official_status_cn"], f"已验证 {benchmark['met_count']}/{benchmark['total_count']} 个里程碑"],
    }


def _v3_benchmark(model_config: dict[str, Any]) -> dict[str, Any]:
    raw = model_config.get("tesla_optimus_v3") or {}
    milestones = raw.get("milestones") or []
    met_count = sum(1 for item in milestones if item.get("met"))
    stage_scores = {
        "production_design_declared": 35,
        "public_final_v3_unveil": 45,
        "production_line_installing": 50,
        "initial_production_started": 65,
        "repeatable_factory_tasks": 78,
        "external_customer_deployment": 92,
    }
    score = 20
    for item in milestones:
        if item.get("met"):
            score = max(score, stage_scores.get(str(item.get("id")), score))
    if any(item.get("id") == "public_final_v3_unveil" and not item.get("met") for item in milestones):
        score -= 5
    return {
        "as_of": raw.get("as_of"),
        "official_stage": raw.get("official_stage"),
        "official_status_cn": raw.get("official_status_cn"),
        "score": round(clamp(score), 1),
        "met_count": met_count,
        "total_count": len(milestones),
        "milestones": milestones,
        "official_sources": raw.get("official_sources") or [],
    }


def _score_risk(
    financial: dict[str, Any], cycle: dict[str, Any], model_config: dict[str, Any]
) -> float:
    risk = 28.0
    thresholds = model_config.get("invalidation_thresholds") or {}
    if _number(financial.get("group_revenue_yoy_pct")) < 0:
        risk += 7
    if _number(financial.get("smartphone_shipments_yoy_pct")) < -15:
        risk += 12
    phone_margin = _number(financial.get("smartphone_gross_margin_pct"))
    if phone_margin <= _number(thresholds.get("smartphone_gross_margin_pct")) + 1:
        risk += 10
    ev_margin = _number(financial.get("smart_ev_ai_new_initiatives_gross_margin_pct"))
    if ev_margin < 20:
        risk += 6
    if _number(financial.get("smart_ev_ai_new_initiatives_operating_loss_rmb_billion")) > 2:
        risk += 6
    if cycle.get("phase") in {"回撤/去估值", "深度收缩"}:
        risk += 12
    if cycle.get("phase") == "数据不足":
        risk += 5
    if not financial.get("cloud_standalone_revenue_verified"):
        risk += 3
    return clamp(risk)


def _score_confidence(
    sources: list[dict[str, Any]],
    cycle: dict[str, Any],
    fx_rate: float | None,
    fx_source_status: str,
    financial_as_of: str | None,
    price_metrics: dict[str, dict[str, Any]] | None = None,
    as_of: dt.datetime | None = None,
) -> float:
    score = 92.0
    score -= sum(10 for item in sources if item.get("status") == "missing")
    score -= sum(1.5 for item in sources if item.get("status") == "optional_missing")
    score -= sum(3 for item in sources if item.get("status") == "ok_cached")
    score -= sum(5 for item in sources if item.get("status") == "ok_latest_only")
    score -= sum(2 for item in sources if item.get("status") == "ok_proxy")
    if cycle.get("aligned_days", 0) < 60:
        score -= 10
    if fx_rate is None or fx_source_status != "ok":
        score -= 4
    age = _age_days(financial_as_of, as_of)
    if age is None:
        score = min(score, 40)
    elif age < 0:
        score = min(score, 30)
    elif age > 150:
        score -= 12
    elif age > 100:
        score -= 6
    if price_metrics is not None:
        freshness = market_freshness(price_metrics, as_of)
        for name, market in freshness["markets"].items():
            if market["status"] in {"missing", "unverifiable", "future"}:
                score = min(score, 40 if name in {"xiaomi", "hstech"} else 65)
            elif market["status"] == "stale":
                score -= min(30, 10 + 5 * market["weekday_lag"])
                if name in {"xiaomi", "hstech"}:
                    score = min(score, 44)
    return score


def market_freshness(price_metrics: dict[str, dict[str, Any]], as_of: dt.datetime | None = None) -> dict[str, Any]:
    """Compare completed sessions using verified HK/US 2026 equity calendars."""
    now = as_of or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.timezone.utc)
    markets = {}
    for name in ("xiaomi", "hstech", "tesla"):
        local = now.astimezone(ZoneInfo("America/New_York" if name == "tesla" else "Asia/Hong_Kong"))
        expected = us_completed_session(local) if name == "tesla" else hk_completed_session(local)
        metrics = price_metrics.get(name) or {}
        raw_date = metrics.get("last_date")
        try:
            quote_date = dt.date.fromisoformat(str(raw_date)[:10])
        except ValueError:
            quote_date = None
        record = {"quote_date": quote_date.isoformat() if quote_date else raw_date,
                  "expected_last_completed_weekday": expected.isoformat(),
                  "expected_last_completed_session": expected.isoformat(), "weekday_lag": None,
                  "session_lag": None}
        calendar_metadata = us_calendar_metadata if name == "tesla" else hk_calendar_metadata
        record["calendar"] = calendar_metadata(local.date(), expected, *([quote_date] if quote_date else []))
        if not metrics or metrics.get("available") is False:
            record["status"] = "missing"
        elif quote_date is None:
            record["status"] = "unverifiable"
        elif quote_date > local.date():
            record["status"] = "future"
        elif name == "tesla" and (quote_date > expected or not is_us_trading_day(quote_date)):
            record.update(status="unverifiable", note="报价日期不是截至查询时已完成的美股交易日")
        else:
            sessions_between = us_sessions_between if name == "tesla" else hk_sessions_between
            lag = len(sessions_between(quote_date, expected))
            record.update(status="stale" if lag else "current", weekday_lag=lag, session_lag=lag)
        markets[name] = record
    return {"as_of": now.isoformat(), "markets": markets,
            "core_current": all(markets[key]["status"] == "current" for key in ("xiaomi", "hstech")),
            "calendar_note": hk_calendar_metadata(now.astimezone(ZoneInfo("Asia/Hong_Kong")).date())["note"]
            + " " + us_calendar_metadata(now.astimezone(ZoneInfo("America/New_York")).date())["note"]
            + " weekday_lag保留兼容名，值为各市场预计交易日滞后。"}


def _reviewed_monitor_alerts(evidence: dict[str, Any], as_of: dt.datetime | None = None) -> list[dict[str, str]]:
    """Surface reviewed qualitative risks without inventing numeric penalties."""
    now = as_of or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.timezone.utc)
    cutoff = now.astimezone(ZoneInfo("Asia/Hong_Kong")).date().isoformat()
    reviewed_at = str(evidence.get("reviewed_at") or "")
    if not reviewed_at:
        return []
    try:
        if len(reviewed_at) == 10:
            # Legacy date-only reviews retain their established day-level semantics.
            if dt.date.fromisoformat(reviewed_at).isoformat() > cutoff:
                return []
        else:
            reviewed_time = dt.datetime.fromisoformat(reviewed_at.replace("Z", "+00:00"))
            if reviewed_time.tzinfo is None or reviewed_time > now:
                return []
    except ValueError:
        return []
    event_ids = {event.get("id") for event in evidence.get("events", [])}
    results = []
    for item in evidence.get("monitor_alerts", []):
        if item.get("event_id") not in event_ids or not item.get("date") or item["date"] > cutoff:
            continue
        if item.get("level") not in {"watch", "risk", "gap", "confirm"}:
            continue
        results.append({key: str(item.get(key) or "") for key in ("level", "title", "detail", "event_id", "date")})
    return results


def _build_alerts(
    financial: dict[str, Any],
    cycle: dict[str, Any],
    model_config: dict[str, Any],
    v3: dict[str, Any],
) -> list[dict[str, str]]:
    thresholds = model_config.get("invalidation_thresholds") or {}
    alerts: list[dict[str, str]] = []
    fields = tuple(sorted({field for required in PILLAR_FIELDS.values() for field in required}))
    coverage = _coverage(financial, fields)
    if not coverage["available"]:
        alerts.append({"level": "gap", "title": "财务与运营字段不足", "detail": "相关模块及完整综合分暂停；缺少：" + ", ".join(coverage["missing_fields"])})
    if not _coverage(financial, RISK_FIELDS)["available"]:
        return alerts
    cash_flow = finite_number(financial.get("operating_cash_flow_rmb_billion"))
    if cash_flow is not None and cash_flow < 0:
        alerts.append({"level": "risk", "title": "单季经营现金流转为净流出", "detail": f"{financial.get('period', '本期')}经营现金流 {cash_flow:.4f}bn人民币；需检查库存、应付款与资金占用。此项尚未纳入既有风险分公式，不能只靠分数判断风险。"})
    phone_margin = _number(financial.get("smartphone_gross_margin_pct"))
    if phone_margin <= _number(thresholds.get("smartphone_gross_margin_pct")) + 1:
        alerts.append({"level": "watch", "title": "手机毛利接近失效线", "detail": f"当前 {phone_margin:.1f}%，失效线 {_number(thresholds.get('smartphone_gross_margin_pct')):.1f}%"})
    if _number(financial.get("smartphone_shipments_yoy_pct")) < -15:
        detail = "ASP 提升，但出货量同比大幅下降。"
        if finite_number(financial.get("premium_smartphone_mix_china_pct")) is None:
            detail += "本期同口径高端手机占自身销量比例未披露。"
        alerts.append({"level": "watch", "title": "手机量价背离", "detail": detail})
    if _number(financial.get("aiot_connected_devices_yoy_pct")) >= 15:
        alerts.append({"level": "confirm", "title": "AIoT 连接层继续扩张", "detail": "设备数和多设备用户双位数增长，数据入口仍在扩大。"})
    if _number(financial.get("smart_ev_deliveries_yoy_pct")) >= 20:
        alerts.append({"level": "confirm", "title": "汽车交付同比增长", "detail": f"交付同比 {_number(financial.get('smart_ev_deliveries_yoy_pct')):.1f}%；交付增长不等于利润改善，分部亏损及毛利另行判断。"})
    if cycle.get("phase") in {"回撤/去估值", "深度收缩"}:
        alerts.append({"level": "risk", "title": "恒科处于收缩阶段", "detail": "系统性去估值会压制小米叙事溢价。"})
    if v3.get("met_count", 0) < v3.get("total_count", 0):
        alerts.append({"level": "watch", "title": "Optimus V3 发布与量产的新证据待核验", "detail": str(v3.get("official_status_cn") or "-")})
    if not financial.get("cloud_standalone_revenue_verified"):
        alerts.append({"level": "gap", "title": "云与大模型商业化口径不足", "detail": "AI 收入仍与其他业务合并披露，不能按独立云业务估值。"})
    return alerts


def _build_narrative_chain(financial: dict[str, Any]) -> list[dict[str, Any]]:
    chain = [
        {
            "layer": "手表/可穿戴",
            "evidence_level": 2,
            "status": "入口已验证，货币化待拆分",
            "kpi": f"手环/手表全球第 {int(_number(financial.get('wearable_bands_global_rank')) or 0)}；IoT 毛利率 {_number(financial.get('iot_lifestyle_gross_margin_pct')):.1f}%",
            "next_proof": "可穿戴收入、活跃设备、健康订阅或服务 ARPU 独立披露",
        },
        {
            "layer": "手机",
            "evidence_level": 3,
            "status": "高端化成立，利润承压",
            "kpi": f"ASP RMB {int(_number(financial.get('smartphone_asp_rmb'))):,}；出货同比 {_number(financial.get('smartphone_shipments_yoy_pct')):.1f}%；毛利 {_number(financial.get('smartphone_gross_margin_pct')):.1f}%",
            "next_proof": "出货止跌且毛利回到双位数",
        },
        {
            "layer": "汽车",
            "evidence_level": 4,
            "status": "规模化与工厂场景已验证",
            "kpi": f"{financial.get('period', '原观察期')} 交付 {int(_number(financial.get('smart_ev_deliveries'))):,}；分部毛利 {_number(financial.get('smart_ev_ai_new_initiatives_gross_margin_pct')):.1f}%",
            "next_proof": "亏损持续收窄、产能利用率和智驾付费率披露",
        },
        {
            "layer": "AIoT/全屋",
            "evidence_level": 3,
            "status": "连接与多设备密度增长",
            "kpi": f"连接设备 {_number(financial.get('aiot_connected_devices_million')):.1f}m；5台以上用户 {_number(financial.get('aiot_users_5plus_devices_million')):.1f}m",
            "next_proof": "Miloco/HyperOS 带动留存、服务收入或硬件连带率",
        },
        {
            "layer": "云/大模型",
            "evidence_level": 2,
            "status": "能力已发布，独立商业化未验证",
            "kpi": f"MiMo：7月20–26日OpenRouter {_number(financial.get('mimo_v25_weekly_tokens_trillion')):.1f}T tokens；{financial.get('period', '原观察期')} AI/其他相关收入 {_number(financial.get('ai_other_revenue_rmb_billion')):.1f}bn",
            "next_proof": "独立云收入、外部客户、续费率、推理毛利和算力利用率",
        },
        {
            "layer": "VLA 数据链",
            "evidence_level": 3,
            "status": "数据规模和单厂任务已验证",
            "kpi": f"预训练 {int(_number(financial.get('robotics_1_pretraining_hours'))):,}h；自攻螺母双侧上料任务成功率 {_number(financial.get('robot_factory_best_task_success_pct')):.0f}%（公司披露）",
            "next_proof": "跨工厂、跨本体、长时运行、故障率、成本和外部订单",
        },
        {
            "layer": "供应链/制造",
            "evidence_level": 2,
            "status": "制造能力存在，特斯拉外溢未证实",
            "kpi": f"汽车工厂提供真实任务；{financial.get('period', '原观察期')}手机毛利{_number(financial.get('smartphone_gross_margin_pct')):.1f}%，当前采购价与成本传导待验证",
            "next_proof": "供应商订单、BOM 降本、良率、量产节拍或直接合作公告",
        },
    ]
    names = ("ecosystem_aiot", "core_devices", "ev_manufacturing", "ecosystem_aiot", "ai_cloud_models", "vla_data_loop", "supply_chain")
    for item, name in zip(chain, names):
        coverage = _coverage(financial, PILLAR_FIELDS[name])
        item.update(coverage)
        if not coverage["available"]:
            item.update(evidence_level=None, status="必要字段不足，暂停证据分级", kpi="未验证/缺失")
    return chain


def _stance(composite: float | None, risk: float | None, confidence: float, phase: str | None) -> str:
    if composite is None:
        return "必要输入未齐：完整综合分暂停，已核经营与市场风险分别判断"
    if confidence < 45 or risk is None:
        return "数据覆盖不足：核实缺失来源、财务字段及实际行情日期"
    if risk >= 70:
        return "高风险验证期：基本面或恒科周期正在压制叙事溢价"
    if composite >= 68 and risk < 58:
        return "证据偏强：核心业务与AI期权共振，继续监测兑现质量"
    if composite >= 58:
        if phase in {"回撤/去估值", "深度收缩"}:
            return "业务证据尚可，但恒科收缩：等待周期与盈利验证共振"
        return "深度观察：技术与生态成立，商业化仍需分阶段验证"
    return "中性偏谨慎：叙事广，但利润、周期或量产证据尚未闭环"


def _active_repo_names(repos: list[dict[str, Any]], days: int, as_of: dt.datetime | None = None) -> list[str]:
    now = as_of or dt.datetime.now(dt.timezone.utc)
    active: list[str] = []
    for repo in repos:
        payload = repo.get("payload") or {}
        pushed = payload.get("pushed_at")
        if not pushed:
            continue
        try:
            parsed = dt.datetime.fromisoformat(str(pushed).replace("Z", "+00:00"))
        except ValueError:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        if 0 <= (now - parsed).total_seconds() <= days * 86400:
            active.append(str(payload.get("full_name") or ""))
    return active


def _aligned_closes(
    first_payload: dict[str, Any] | None, second_payload: dict[str, Any] | None
) -> tuple[list[float], list[float]]:
    first = {
        str(bar.get("date")): float(bar["close"])
        for bar in clean_dated_bars((first_payload or {}).get("bars") or [])
        if bar.get("date") and bar.get("close") is not None
    }
    second = {
        str(bar.get("date")): float(bar["close"])
        for bar in clean_dated_bars((second_payload or {}).get("bars") or [])
        if bar.get("date") and bar.get("close") is not None
    }
    dates = sorted(set(first).intersection(second))
    return [first[date] for date in dates], [second[date] for date in dates]


def _period_return(values: list[float], days: int) -> float | None:
    if len(values) < days + 1 or values[-days - 1] <= 0:
        return None
    return (values[-1] / values[-days - 1] - 1.0) * 100.0


def _beta_and_correlation(
    first_closes: list[float], second_closes: list[float], days: int
) -> tuple[float | None, float | None]:
    count = min(len(first_closes), len(second_closes), days + 1)
    if count < days + 1:
        return None, None
    first = first_closes[-count:]
    second = second_closes[-count:]
    first_returns = [first[i] / first[i - 1] - 1.0 for i in range(1, len(first)) if first[i - 1]]
    second_returns = [second[i] / second[i - 1] - 1.0 for i in range(1, len(second)) if second[i - 1]]
    count = min(len(first_returns), len(second_returns))
    if count < 20:
        return None, None
    x = first_returns[-count:]
    y = second_returns[-count:]
    mx, my = mean(x), mean(y)
    covariance = sum((a - mx) * (b - my) for a, b in zip(x, y)) / count
    variance_y = sum((b - my) ** 2 for b in y) / count
    variance_x = sum((a - mx) ** 2 for a in x) / count
    beta = covariance / variance_y if variance_y else None
    denominator = math.sqrt(variance_x * variance_y)
    correlation = covariance / denominator if denominator else None
    return beta, correlation


def _number(value: Any) -> float:
    # Only use after required-field guards or for optional descriptive values.
    return finite_number(value) or 0.0


def _round_optional(value: float | None, digits: int = 2) -> float | None:
    return round(value, digits) if value is not None and math.isfinite(value) else None


def _age_days(value: str | None, as_of: dt.datetime | None = None) -> int | None:
    if not value:
        return None
    try:
        parsed = dt.date.fromisoformat(value[:10])
    except ValueError:
        return None
    return ((as_of or dt.datetime.now(dt.timezone.utc)).date() - parsed).days
