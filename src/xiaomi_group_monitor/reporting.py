from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any


def render_daily_report(snapshot: dict[str, Any]) -> str:
    config = snapshot["config"]
    financial = config["manual_financial_snapshot"]
    scores = snapshot["scores"]
    modules = scores["modules"]
    deep_model = snapshot.get("investment_model") or {}
    cycle = deep_model.get("cycle") or {}
    valuation = deep_model.get("valuation") or {}
    v3 = deep_model.get("tesla_v3_benchmark") or {}
    narrative_chain = deep_model.get("narrative_chain") or []
    alerts = deep_model.get("alerts") or []
    xiaomi = snapshot["price_metrics"].get("xiaomi", {})
    tesla = snapshot["price_metrics"].get("tesla", {})
    hstech = snapshot["price_metrics"].get("hstech", {})
    a_share_watchlist = snapshot.get("a_share_watchlist", [])
    news = snapshot.get("classified_news", [])
    repos = snapshot.get("github_repos", [])
    sources = snapshot.get("source_statuses", [])
    missing = [s for s in sources if s["status"] == "missing"]
    optional_missing = [s for s in sources if s["status"] == "optional_missing"]

    lines: list[str] = []
    report_day = str(snapshot.get("assessment_as_of") or snapshot["run_date"])[:10]
    lines.append(f"# 小米集团深度投资与监测日报 - {report_day}")
    lines.append("")
    if snapshot.get("report_kind") == "retrospective_close_review":
        lines.extend([f"本报告为延期复盘：评估截点 {snapshot['assessment_as_of']}；实际生成 {snapshot['generated_at']}。不是评估当日已作出的预测，也不是生成当日最新行情判断。", ""])
    lines.append(f"- 研究姿态：**{scores['stance']}**")
    lines.append(f"- 长期逻辑评分：**{_fmt(scores['long_thesis_score'])}/100**（缺失必要输入时暂停，不补零）")
    lines.append(f"- 风险观察分：**{_fmt(scores['risk_score'])}/100**")
    lines.append(f"- 数据覆盖分：**{scores['confidence']}/100**（规则评分，不是预测概率）")
    lines.append(f"- 数据时间：{snapshot['generated_at']}")
    lines.append("")
    reference = snapshot.get("reference_changes") or {}
    if reference.get("rows"):
        lines.extend(["## 本次与上次：参考值变化", "", f"港股收盘 {reference['previous_date']} → {reference['current_date']}；非行情参数保留各自观察期。", "",
                      "| 参数 | 上次 | 本次 | 变化 | 口径 |", "|---|---:|---:|---:|---|"])
        for row in reference["rows"]:
            if row.get("focus"):
                lines.append("| " + " | ".join(str(v).replace("|","／") for v in (row["label"]+" "+row["unit"],row["before"],row["after"],row["change"],row["note"])) + " |")
        lines.extend(["", "完整参数逐项对照见本期网页“全部参数”。",""])
    lines.append("## 一句话结论")
    lines.append("")
    lines.append(
        f"当前模型处于“{scores['stance']}”；恒科阶段为“{cycle.get('phase', '数据不足')}”。"
        "小米的手机/可穿戴/AIoT/汽车提供了真实分发与数据入口，MiMo、Miloco 和 VLA 已有技术与单厂任务证据，"
        "但云、大模型和机器人仍缺独立收入、跨站点部署与单位经济性，因此不得把 Optimus V3 的行业催化直接等同于小米利润兑现。"
    )
    lines.append("")
    outlook = snapshot.get("outlook") or {}
    if outlook:
        lines.extend(["## 最近交易日与未来走势", "", outlook.get("summary", ""), ""])
        today = outlook.get("today") or {}
        lines.append(f"- 数据口径：{today.get('market_date', '-')} · {today.get('label', '-')}；相对前20日均量 {_fmt(today.get('volume_ratio'), '倍')}。")
        lines.append(f"- 小米近5日 {_fmt(today.get('return_5d_pct'), '%')}；恒科同期 {_fmt(today.get('hstech_return_5d_pct'), '%')}。")
        for h in outlook.get("horizons", []):
            lines.extend(["", f"### {h['label']}", "", h["assessment"], "", f"- 向上验证：{h['upside_trigger']}", f"- 向下风险：{h['downside_trigger']}"])
        lines.append("")
    evidence = snapshot.get("reviewed_evidence") or {}
    if evidence:
        lines.extend(["## 事件复核与近期依据", "", f"事件更新截至 {evidence.get('reviewed_at', '-')}；历史记录保留原日期，行情自动刷新不等同于事件重新核验。", ""])
        review = evidence.get("refresh_review") or {}
        if review.get("summary"):
            lines.extend([f"本次更新（{review.get('window_label', review.get('window', ''))}）：{review['summary']}", ""])
            for section in review.get("analysis_sections", []):
                lines.extend([f"### {section['title']}", "", section['body'], ""])
            for limit in review.get("limitations", []):
                lines.append(f"- 核验范围：{limit}")
            lines.append("")
        for event in sorted(evidence.get("events", []), key=lambda e:e.get("date", ""), reverse=True):
            if event.get("date", "") >= "2026-09-01":
                lines.append(f"- {event['date']} [{event['title']}]({event['source_url']})：{event['summary']} {event['investment_implication']}（{event['verification_status']}）")
        lines.append("")
    lines.append("## 评分面板")
    lines.append("")
    lines.append("| 模块 | 分数 | 主要备注 |")
    lines.append("|---|---:|---|")
    module_labels = {
        "hstech_cycle": "恒科周期",
        "core_devices": "手机/核心设备",
        "ecosystem_aiot": "手表/AIoT生态",
        "ev_manufacturing": "汽车/制造",
        "ai_cloud_models": "云/大模型",
        "vla_data_loop": "VLA数据闭环",
        "supply_chain": "供应链",
        "tesla_v3_readthrough": "Tesla Optimus V3映射",
        "valuation_window": "估值/股价窗口",
        "fundamentals": "基本盘与EV/AI",
        "robotics_signal": "小米机器人信号",
        "tesla_readthrough": "特斯拉映射",
        "technology_flow": "技术扩散/供应链流向",
        "risk": "风险压力",
    }
    for key, module in modules.items():
        notes = ", ".join(module.get("notes") or ["-"])
        lines.append(f"| {module_labels.get(key, key)} | {_fmt(module['score'])} | {_clean(notes)} |")
    lines.append("")
    lines.append("## 行情快照")
    lines.append("")
    lines.append("| 标的 | 日期 | 收盘/现价 | 52周收盘高点回撤 | 52周低点距离 | 20日 | 50日 | 200日 | 量比65日 |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    lines.append(_price_row("小米 1810.HK", xiaomi))
    lines.append(_price_row("恒科ETF代理 3033.HK" if cycle.get("is_proxy") else "恒生科技指数（点）", hstech))
    lines.append(_price_row("Tesla TSLA", tesla))
    lines.append("")
    lines.append("## 恒科周期与小米相对强弱")
    lines.append("")
    lines.append(f"- 周期阶段：**{cycle.get('phase', '数据不足')}**；周期分数：{_fmt(cycle.get('score'))}/100。")
    lines.append(f"- 小米相对恒科：20日 {_fmt(cycle.get('xiaomi_relative_20d_pct'), '个百分点')}；60日 {_fmt(cycle.get('xiaomi_relative_60d_pct'), '个百分点')}。")
    lines.append(f"- 60日 beta：{_fmt(cycle.get('beta_60d'))}；相关系数：{_fmt(cycle.get('correlation_60d'))}；对齐交易日：{_fmt(cycle.get('aligned_days'))}。")
    if cycle.get("is_proxy"):
        lines.append("- 数据说明：本次使用 3033.HK ETF 作为恒科代理，不能当作官方指数收盘点位。")
    lines.append("")
    if valuation.get("scenarios"):
        lines.append("## SOTP 情景敏感度（不是目标价）")
        lines.append("")
        lines.append("| 情景 | 权益价值(RMB bn) | 每股敏感度(HKD) | 相对现价 | 金融资源桥(RMB bn) |")
        lines.append("|---|---:|---:|---:|---:|")
        for key, label in [("bear", "谨慎"), ("base", "基准"), ("bull", "乐观")]:
            scenario = valuation["scenarios"].get(key) or {}
            lines.append(
                f"| {label} | {_fmt(scenario.get('equity_value_rmb_billion'))} | "
                f"{_fmt(scenario.get('per_share_hkd'))} | {_fmt(scenario.get('vs_current_price_pct'), '%')} | "
                f"{_fmt(scenario.get('capital_bridge_rmb_billion'))} |"
            )
        lines.append("")
        lines.append(
            f"- 汇率：1 RMB = {_fmt(valuation.get('fx_hkd_per_rmb'))} HKD；"
            f"稀释股数 {_fmt(valuation.get('diluted_shares_billion'))}bn；"
            f"当前价 {_fmt(valuation.get('current_price_hkd'))} HKD。"
        )
        for warning in valuation.get("warnings") or []:
            lines.append(f"- 口径限制：{_clean(str(warning))}")
        lines.append("")
    lines.append("## A股观察池")
    lines.append("")
    if a_share_watchlist:
        lines.append("| 标的 | 最新价 | 涨跌幅 | 120日高点回撤 | 20日收益 | 50日 | 持仓成本盈亏 | 状态 |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|---|")
        for stock in a_share_watchlist:
            lines.append(_a_share_row(stock))
    else:
        lines.append("- 尚未配置A股观察标的。")
    lines.append("")
    lines.append("## 基本盘快照")
    lines.append("")
    lines.append(f"- 快照期：{financial.get('period', '-')}，截至 {financial.get('as_of', '-')}。")
    lines.append(
        f"- 集团收入：RMB {financial.get('group_revenue_rmb_billion', '-')}bn，"
        f"同比 {financial.get('group_revenue_yoy_pct', '-')}%；调整后净利润 RMB {financial.get('adjusted_net_profit_rmb_billion', '-')}bn。"
    )
    lines.append(
        f"- 手机：收入 RMB {financial.get('smartphone_revenue_rmb_billion', '-')}bn；"
        f"出货 {financial.get('smartphone_shipments_million', '-')}m，同比 {financial.get('smartphone_shipments_yoy_pct', '-')}%；"
        f"ASP RMB {financial.get('smartphone_asp_rmb', '-')}，毛利率 {financial.get('smartphone_gross_margin_pct', '-')}%。"
    )
    lines.append(
        f"- IoT/可穿戴：收入 RMB {financial.get('iot_lifestyle_revenue_rmb_billion', '-')}bn，毛利率 {financial.get('iot_lifestyle_gross_margin_pct', '-')}%；"
        f"连接设备 {financial.get('aiot_connected_devices_million', '-')}m，5台以上设备用户 {financial.get('aiot_users_5plus_devices_million', '-')}m。"
    )
    lines.append(
        f"- EV/AI/新业务：收入 RMB {financial.get('smart_ev_ai_new_initiatives_revenue_rmb_billion', '-')}bn；"
        f"EV交付 {int(financial.get('smart_ev_deliveries') or 0):,} 辆；分部毛利率 {financial.get('smart_ev_ai_new_initiatives_gross_margin_pct', '-')}%；"
        f"经营亏损 RMB {financial.get('smart_ev_ai_new_initiatives_operating_loss_rmb_billion', '-')}bn。"
    )
    lines.append(
        f"- AI/算力：研发费用 RMB {financial.get('rd_expense_rmb_billion', '-')}bn，同比 {financial.get('rd_expense_yoy_pct', '-')}%；"
        f"MiMo 2026年7月20–26日OpenRouter用量 {financial.get('mimo_v25_weekly_tokens_trillion', '-')}T tokens；{financial.get('period', '原观察期')} AI/其他相关收入合计 RMB {financial.get('ai_other_revenue_rmb_billion', '-')}bn。"
    )
    lines.append("")
    if narrative_chain:
        lines.append("## 手表—手机—汽车—AIoT—云—大模型—VLA 数据链")
        lines.append("")
        lines.append("| 层级 | 证据级 | 当前状态 | 可量化证据 | 下一道闸门 |")
        lines.append("|---|---:|---|---|---|")
        for item in narrative_chain:
            lines.append(
                f"| {_clean(str(item.get('layer', '-')))} | {item.get('evidence_level', '-')} | "
                f"{_clean(str(item.get('status', '-')))} | {_clean(str(item.get('kpi', '-')))} | "
                f"{_clean(str(item.get('next_proof', '-')))} |"
            )
        lines.append("")
    if v3:
        lines.append("## Tesla Optimus V3 对标阶梯")
        lines.append("")
        lines.append(f"- 官方状态（截至 {v3.get('as_of', '-')}）：{v3.get('official_status_cn', '-')}")
        lines.append(f"- 兑现分：{v3.get('score', '-')}/100；已满足 {v3.get('met_count', '-')}/{v3.get('total_count', '-')} 个里程碑。")
        lines.append("")
        lines.append("| 里程碑 | 状态 | 证据 |")
        lines.append("|---|---|---|")
        for item in v3.get("milestones") or []:
            lines.append(f"| {_clean(str(item.get('label', '-')))} | {'已验证' if item.get('met') else '待验证'} | {_clean(str(item.get('evidence', '-')))} |")
        lines.append("")
    if alerts:
        lines.append("## 本期确认、风险与证据缺口")
        lines.append("")
        for item in alerts:
            lines.append(f"- [{item.get('level', 'watch')}] **{_clean(str(item.get('title', '-')))}**：{_clean(str(item.get('detail', '-')))}")
        lines.append("")
    lines.append("")
    lines.append("## 开源仓库与新闻映射")
    lines.append("")
    lines.append("### 关键仓库")
    if repos:
        lines.append("")
        lines.append("| 仓库 | Stars | Forks | 最近推送 | 说明 |")
        lines.append("|---|---:|---:|---|---|")
        for repo in repos:
            payload = repo.get("payload") or {}
            lines.append(
                "| "
                f"[{payload.get('full_name')}]({payload.get('html_url')}) | "
                f"{payload.get('stargazers_count', '-')} | "
                f"{payload.get('forks_count', '-')} | "
                f"{payload.get('pushed_at', '-')} | "
                f"{_clean(payload.get('description') or '-')}"
                " |"
            )
    else:
        lines.append("- 未获取到GitHub仓库数据。")
    lines.append("")
    lines.append("### 新闻/催化")
    if news:
        for item in news[:12]:
            tags = _flat_tags(item.get("tags") or {})
            lines.append(
                f"- [{_clean(item.get('title') or '-')}]({item.get('link')})"
                f" | {item.get('source') or '-'} | {item.get('published_at') or '-'} | {tags}"
            )
    else:
        lines.append("- 今日未匹配到可用新闻催化。")
    lines.append("")
    lines.append("## 长期持有验证条件")
    lines.append("")
    lines.append("1. 恒科由去估值转入修复/扩张，小米20日与60日相对强弱同步改善，而非仅靠系统性 beta。")
    lines.append("2. 手机出货止跌、手机毛利率回到双位数，高端化从 ASP 转化为利润。")
    lines.append("3. EV交付增长、分部毛利稳定且经营亏损持续收窄。")
    lines.append("4. MiMo/HyperOS/Miloco/车机/家电的使用增长进入服务收入、留存或付费率。")
    lines.append("5. VLA从单厂任务进入跨工厂、长时运行和外部订单；Tesla V3也跨过正式发布、初产和重复任务三道闸门。")
    lines.append("")
    lines.append("## 失效或降权条件")
    lines.append("")
    lines.append("1. 手机毛利率跌破8%，且出货与高端占比同时转弱。")
    lines.append("2. EV/AI/新业务毛利率跌破16%或单季经营亏损扩大至 RMB3.5bn 以上。")
    lines.append("3. AIoT连接设备增速跌破10%，Miloco/HyperOS活跃与服务收入没有同步。")
    lines.append("4. 机器人半年以上停留在论文/开源和单厂演示，没有跨站点、长时运行、订单或成本证据。")
    lines.append("5. 恒科深度收缩且小米持续跑输，或 Tesla V3 再次延期并缺乏量产线兑现。")
    lines.append("")
    lines.append("## 数据缺口")
    lines.append("")
    lines.append(f"- 核心缺口：{len(missing)}")
    for item in missing:
        lines.append(f"  - {item['name']}: {item.get('error') or item.get('notes')}")
    lines.append(f"- 可选缺口：{len(optional_missing)}")
    for item in optional_missing:
        lines.append(f"  - {item['name']}: {item.get('error') or item.get('notes')}")
    lines.append("")
    lines.append("## 数据源")
    lines.append("")
    for source in sources:
        lines.append(
            f"- {source['name']} | {source['status']} | "
            f"[source]({source['source_url']}) | fetched_at={source['fetched_at']}"
        )
    for url in financial.get("source_urls", []):
        lines.append(f"- manual_financial_snapshot | reference | [source]({url})")
    lines.append("")
    lines.append("## 声明")
    lines.append("")
    lines.append("本报告只用于个人研究、风险监控和长期跟踪，不构成投资建议或交易指令。")
    lines.append("")
    return "\n".join(lines)


def write_report(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _price_row(label: str, metrics: dict[str, Any]) -> str:
    if not metrics.get("available"):
        return f"| {label} | - | - | - | - | - | - | - | - |"
    return (
        f"| {label} | {metrics.get('last_date')} | "
        f"{_fmt(metrics.get('last_close'))} {metrics.get('currency') or ''} | "
        f"{_fmt(metrics.get('drawdown_from_52w_high_pct'), '%')} | "
        f"{_fmt(metrics.get('distance_from_52w_low_pct'), '%')} | "
        f"{_fmt(metrics.get('sma20'))} | {_fmt(metrics.get('sma50'))} | "
        f"{_fmt(metrics.get('sma200'))} | {_fmt(metrics.get('volume_ratio_65d'))} |"
    )


def _a_share_row(stock: dict[str, Any]) -> str:
    return (
        f"| {stock.get('name')} {stock.get('code')} | "
        f"{_fmt(stock.get('latest_price'))} | "
        f"{_fmt(stock.get('change_pct'), '%')} | "
        f"{_fmt(stock.get('drawdown_from_120d_high_pct'), '%')} | "
        f"{_fmt(stock.get('return_20d_pct'), '%')} | "
        f"{_fmt(stock.get('sma50'))} | "
        f"{_fmt(stock.get('position_pnl_pct'), '%')} | "
        f"{stock.get('risk_level') or '-'} |"
    )


def _clean(value: str) -> str:
    return value.replace("|", "/").replace("\n", " ").strip()


def _fmt(value: Any, suffix: str = "") -> str:
    if value is None:
        return "-"
    return f"{value}{suffix}"


def _flat_tags(tags: dict[str, list[str]]) -> str:
    active = [f"{name}:{','.join(values[:3])}" for name, values in tags.items() if values]
    return "; ".join(active) if active else "-"
