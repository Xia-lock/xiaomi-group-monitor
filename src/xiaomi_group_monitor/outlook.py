"""Dated, conditional price outlook from observed daily bars, not price forecasts."""
from __future__ import annotations

import datetime as dt
import math
from statistics import mean
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo
from typing import Any
from .snapshot_time import assessment_time

from .trading_calendar import (
    hk_calendar_metadata, hk_completed_session, hk_holiday_name,
    is_hk_trading_day, next_hk_trading_day,
)


def clean_bars(rows: list[dict]) -> list[dict]:
    by_date = {}
    for row in rows:
        try:
            day = dt.date.fromisoformat(str(row.get("date"))[:10])
            close = float(row["close"])
            if close <= 0 or not math.isfinite(close):
                continue
        except (ValueError, TypeError, KeyError):
            continue
        by_date[day.isoformat()] = {**row, "date": day.isoformat(), "close": close}
    return [by_date[d] for d in sorted(by_date)]


def build_outlook(snapshot: dict[str, Any]) -> dict[str, Any]:
    as_of = assessment_time(snapshot).isoformat()
    now = dt.datetime.fromisoformat(as_of).astimezone(ZoneInfo("Asia/Hong_Kong"))
    history = snapshot.get("market_history", {})
    expected = hk_completed_session(now)
    bars = [bar for bar in clean_bars(history.get("xiaomi", [])) if bar["date"] <= expected.isoformat()]
    benchmark = [bar for bar in clean_bars(history.get("hstech", [])) if bar["date"] <= expected.isoformat()]
    next_session = next_hk_trading_day(now.date())
    calendar = hk_calendar_metadata(now.date(), expected, next_session)
    limits = [
        "走势判断为条件情景；评分是未回测校准的研究规则，不是上涨概率。",
        "技术位来自最近20/60个交易日高低点与均线，可能被跳空突破；RSI/ATR使用14日Wilder平滑。",
        f"财务观察期为{((snapshot.get('config') or {}).get('manual_financial_snapshot') or snapshot.get('public_financial') or {}).get('period', '未取得')}；发布会、监管新闻和当日涨跌的同时出现不构成因果证据。",
        calendar["note"],
    ]
    if len(bars) < 21:
        return {"as_of": as_of, "summary": "小米历史行情不足，暂不能生成连续走势判断。", "today": {}, "technical": {}, "horizons": [], "scenarios": [], "limitations": limits}
    last, prev = bars[-1], bars[-2]
    closes = [row["close"] for row in bars]
    change = (last["close"] / prev["close"] - 1) * 100
    day = last["date"]
    is_current = day == expected.isoformat()
    holiday = hk_holiday_name(now.date())
    pre_open = is_hk_trading_day(now.date()) and now.time() < dt.time(9, 30)
    label = (
        f"香港假期休市（{holiday}）：最近交易日收盘；下次交易日 {next_session}" if holiday and is_current
        else "周末复盘：最近交易日收盘" if now.weekday() >= 5 and is_current
        else "周末复盘／周一开盘前：最近交易日收盘" if now.weekday() == 0 and pre_open and is_current
        else "最近交易日收盘（今日尚未开盘）" if pre_open and is_current
        else "已完成交易日收盘" if is_current
        else "行情滞后；当日走势待补全"
    )
    if snapshot.get("report_kind") == "retrospective_close_review":
        label = f"延期复盘：评估截至{expected}完整收盘；实际生成时间另列，非当时已作出的判断"
        limits.insert(0, "本次为事后补做的指定收盘复盘；不纳入评估截点之后的价格和消息，不用于检验历史预测命中率。")
    metrics = snapshot.get("price_metrics", {}).get("xiaomi", {})
    prior_volumes = [float(r["volume"]) for r in bars[-21:-1] if r.get("volume") is not None]
    ratio = last.get("volume") / mean(prior_volumes) if len(prior_volumes) == 20 and mean(prior_volumes) > 0 and last.get("volume") is not None else None
    def extrema(window: int, field: str, fn):
        values = [r[field] for r in bars[-window:] if r.get(field) is not None]
        return round(fn(values), 2) if len(values) == window else None
    gains = [max(0, b-a) for a, b in zip(closes, closes[1:])]
    losses = [max(0, a-b) for a, b in zip(closes, closes[1:])]
    def wilder(values):
        avg = mean(values[:14])
        for val in values[14:]:
            avg = (avg * 13 + val) / 14
        return avg
    gain, loss = wilder(gains), wilder(losses)
    rsi = 50 if gain == loss == 0 else 100 if loss == 0 else 100 - 100/(1+gain/loss)
    trs = [max(b["high"]-b["low"], abs(b["high"]-a["close"]), abs(b["low"]-a["close"])) for a,b in zip(bars,bars[1:]) if b.get("high") is not None and b.get("low") is not None]
    tech = {k: metrics.get(k) for k in ("sma20", "sma50", "sma200", "above_sma20", "above_sma50", "above_sma200")}
    tech.update(rsi14=round(rsi, 2), atr14=round(wilder(trs), 3) if len(trs) == len(bars)-1 else None,
                support20=extrema(20,"low",min), support60=extrema(60,"low",min),
                resistance20=extrema(20,"high",max), resistance60=extrema(60,"high",max))
    def fmt(n):
        return str(Decimal(str(n)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) if n is not None else "待核验"
    ma20, ma50, ma200 = tech["sma20"], tech["sma50"], tech["sma200"]
    weak = tech["above_sma20"] is False
    phase = "单日修复，中期仍承压" if change > 0 and weak else "单日上涨，等待趋势确认" if change > 0 else "弱势延续" if weak else "短线回落"
    rising_sessions = 0
    for i in range(len(closes) - 1, 0, -1):
        if closes[i] <= closes[i - 1]:
            break
        rising_sessions += 1
    if rising_sessions >= 2:
        phase = f"连续{rising_sessions}日修复，中期仍承压" if weak else f"连续{rising_sessions}日上涨，等待趋势确认"
    falling_sessions = 0
    for i in range(len(closes) - 1, 0, -1):
        if closes[i] >= closes[i - 1]:
            break
        falling_sessions += 1
    if falling_sessions >= 2:
        phase = f"连续{falling_sessions}日回落，中期仍承压" if weak else f"连续{falling_sessions}日回落，观察均线承接"
    if not is_current: phase = "数据滞后，当前方向待核验"
    week_return = (closes[-1]/closes[-6]-1)*100 if len(closes)>=6 else None
    bmap = {b["date"]:b["close"] for b in benchmark}
    benchmark_change = (bmap[day]/bmap[prev["date"]]-1)*100 if day in bmap and prev["date"] in bmap else None
    weekly_benchmark = (bmap[day]/bmap[bars[-6]["date"]]-1)*100 if len(bars)>=6 and day in bmap and bars[-6]["date"] in bmap else None
    cycle = snapshot["investment_model"]["cycle"]
    ma_actions = [f"{'守住' if last['close'] >= value else '收复'}{period}日线 HK${fmt(value)}" for period, value in ((20, ma20), (50, ma50)) if value is not None]
    ma_observation = "，并".join(ma_actions) or "补全均线数据后再判断趋势"
    summary = f"{day} 小米收 HK${last['close']:.2f}，日涨跌 {change:+.2f}%；近5交易日 {week_return:+.2f}%。{phase}。恒科处于“{cycle.get('phase', '待核验')}”，后续重点是{ma_observation}。"
    if weekly_benchmark is not None:
        summary += f"近5日相对恒科 {week_return-weekly_benchmark:+.2f} 个百分点；20/60日的相对强弱另列，避免混用观察期。"
    comparison_date = (snapshot.get("reviewed_evidence", {}).get("refresh_review") or {}).get("comparison_date")
    baseline = next((bar for bar in bars if bar["date"] == comparison_date and bar["date"] < day), None)
    comparison = None
    if baseline is not None:
        since_report = (last["close"] / baseline["close"] - 1) * 100
        benchmark_since_report = (bmap[day] / bmap[comparison_date] - 1) * 100 if day in bmap and comparison_date in bmap else None
        comparison = {"baseline_date": comparison_date, "baseline_close": baseline["close"],
                      "xiaomi_return_pct": round(since_report, 2),
                      "hstech_return_pct": round(benchmark_since_report, 2) if benchmark_since_report is not None else None}
        summary += f"相较上次报告的{comparison_date}收盘 HK${fmt(baseline['close'])}，小米变化{since_report:+.2f}%。"
    if not is_current:
        summary = f"当前仅取得 {day} 行情，尚未覆盖预计最近交易日 {expected}。以下技术判断仅适用于该历史截点。"
        limits.insert(0, "当前行情日期滞后于预计最近完整交易日；不能将它称为今天收盘。" + calendar["note"])
    horizons = [
        {"label":"未来1–5个交易日", "assessment": f"{phase}。成交量相对前20日均量 {fmt(ratio)} 倍，后续修复需同时观察均线承接与量能配合。", "upside_trigger":f"守住最近交易日低点 HK${fmt(last.get('low'))}，{ma_observation}；反弹时量能改善。", "downside_trigger":f"再失守 HK${fmt(last.get('low'))}，重点观察20日低位 HK${fmt(tech['support20'])} 附近的承接。"},
        {"label":"未来2–8周", "assessment": "短线修复仍需恒科配合；20/50日线和小米相对恒科强弱共同决定修复能否延续。", "upside_trigger":f"20日线与50日线 HK${fmt(ma20)}/{fmt(ma50)} 均被站稳；随后观察20日高位 HK${fmt(tech['resistance20'])}，恒科止跌。", "downside_trigger":f"跌破60日区间低位 HK${fmt(tech['support60'])}，且恒科继续刷新低点；海外监管风险进一步实质化。"},
        {"label":"未来1–2个季度", "assessment": "新品、汽车规模和AIoT支持增长选择空间，手机毛利及AI投入的盈利转化仍决定持续性。", "upside_trigger":"后续财报显示手机毛利回到双位数、汽车/AI分部亏损较本期收窄，新车型从订单进入交付，收费AI业务披露收入与留存。", "downside_trigger":"手机毛利进一步压缩、汽车交付依赖加大折扣，资本开支/研发占用现金增加；印度事件出现实质资金影响。"},
    ]
    events = (snapshot.get("reviewed_evidence") or {}).get("events", [])
    def observed_event(event_id):
        return next((event for event in events if event.get("id") == event_id and event.get("date", "9999") <= now.date().isoformat()), None)
    september_deliveries = observed_event("xiaomi_september_2026_deliveries")
    first_month_orders = observed_event("xiaomi_pengcheng_first_month_orders")
    first_delivery = observed_event("xiaomi_pengcheng_first_customer_deliveries")
    operating_progress = []
    october_deliveries = observed_event("xiaomi_october_2026_deliveries")
    november_deliveries = observed_event("xiaomi_november_2026_deliveries")
    if november_deliveries:
        operating_progress.append("11月全系汽车交付超过5万辆（公司披露，经媒体转引）；10月也只披露超过5万辆，两者都是下界，不能据此断言环比增长或推算精确增速。")
    elif october_deliveries:
        operating_progress.append("10月全系汽车交付超过5万辆（公司披露，经媒体转引），高于9月披露的4万辆门槛；两项都是下界，不能据此计算精确环比或利润。")
    elif september_deliveries:
        operating_progress.append("公司口径9月汽车交付超过4万辆，其中澎程超过1万辆。")
    if first_month_orders:
        operating_progress.append("澎程首销月锁单超过7万辆，锁单不等于交付或收入。")
    if operating_progress:
        progress_text = "".join(operating_progress)
        horizons[2]["assessment"] = progress_text + "后续验证交付爬坡、订单转化与毛利；手机盈利和AI投入回报仍决定中期持续性。"
        horizons[2]["upside_trigger"] = "后续财报显示手机毛利回到双位数、汽车/AI分部亏损较本期收窄；汽车月度交付与毛利同步改善，收费AI业务披露收入与留存。"
        if first_month_orders:
            horizons[2]["upside_trigger"] += "首销月锁单后续转化为实际交付，并核验取消与等待周期。"
        if is_current:
            summary += progress_text
    elif first_delivery:
        horizons[2]["assessment"] = "媒体已报道澎程首批客户交付，接下来验证规模爬坡；手机毛利及AI投入的盈利转化仍决定中期持续性。"
        horizons[2]["upside_trigger"] = "后续财报显示手机毛利回到双位数、汽车/AI分部亏损较本期收窄；新车型首批交付后订单持续转化，收费AI业务披露收入与留存。"
        if is_current:
            summary += f"{first_delivery['date']}首批澎程交付已有媒体报道，规模和毛利仍待验证。"
    same_support = tech["support20"] is not None and tech["support20"] == tech["support60"]
    downside_condition = (
        f"失守20日与60日重合的区间低位 HK${fmt(tech['support20'])}，并创出新低，恒科同步走弱。"
        if same_support else
        f"失守区间低位 HK${fmt(tech['support20'])}，再向60日低位 HK${fmt(tech['support60'])} 下探，恒科同步走弱。"
    )
    scenarios = [
        {"name":"修复延续", "condition":f"站稳20/50日均线 HK${fmt(ma20)}/{fmt(ma50)}，相对恒科转强且量能回升。", "implication":f"有利于测试近期高位 HK${fmt(tech['resistance20'])}；长期趋势仍需200日线 HK${fmt(ma200)} 与盈利共同确认。"},
        {"name":"区间反复", "condition":f"守住 HK${fmt(tech['support20'])} 一带，但20/50日均线反复构成压力。", "implication":"市场继续等待新品销售、下一季利润和恒科风险偏好；单日上涨不能据此上调长期兑现等级。"},
        {"name":"下行延续", "condition":downside_condition, "implication":"价格中枢继续下移的风险上升；季度年化SOTP区间不能当作技术支撑或保证的价格下限。"},
    ]
    return {"as_of":as_of,"summary":summary,"report_comparison":comparison,"today":{"market_date":day,"label":label,"phase":phase,"change_pct":round(change,2),"previous_close":prev['close'],**{k:last.get(k) for k in ('open','high','low','volume','close')},"volume_ratio":round(ratio,2) if ratio else None,"return_5d_pct":round(week_return,2),"hstech_change_pct":round(benchmark_change,2) if benchmark_change is not None else None,"hstech_return_5d_pct":round(weekly_benchmark,2) if weekly_benchmark is not None else None},"technical":tech,"horizons":horizons,"scenarios":scenarios,"limitations":limits}
