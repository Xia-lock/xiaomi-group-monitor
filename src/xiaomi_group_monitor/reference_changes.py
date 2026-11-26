"""Reader-facing before/after values. Only explicit public measurements enter exports."""
from __future__ import annotations

from math import isfinite


FINANCIAL = """
group_revenue_rmb_billion 集团收入
group_revenue_yoy_pct 集团收入同比
group_gross_margin_pct 集团毛利率
adjusted_net_profit_rmb_billion 经调整净利润
adjusted_net_profit_yoy_pct 经调整净利润同比
smartphone_aiot_revenue_rmb_billion 手机及AIoT分部收入
smartphone_aiot_gross_margin_pct 手机及AIoT分部毛利率
smartphone_revenue_rmb_billion 手机收入
smartphone_shipments_million 手机出货量
smartphone_shipments_yoy_pct 公司口径手机出货同比
smartphone_shipments_yoy_omdia_pct Omdia同期手机出货同比
smartphone_asp_rmb 手机平均售价
smartphone_asp_yoy_pct 手机平均售价同比
smartphone_gross_margin_pct 手机毛利率
premium_smartphone_mix_china_pct 中国高端手机销量占比
iot_lifestyle_revenue_rmb_billion IoT及生活消费品收入
iot_lifestyle_revenue_yoy_pct IoT及生活消费品收入同比
iot_lifestyle_gross_margin_pct IoT及生活消费品毛利率
internet_services_revenue_rmb_billion 互联网服务收入
internet_services_gross_margin_pct 互联网服务毛利率
advertising_revenue_rmb_billion 广告收入
aiot_connected_devices_million AIoT连接设备
aiot_connected_devices_yoy_pct AIoT连接设备同比
aiot_users_5plus_devices_million 至少五台连接设备的用户
aiot_users_5plus_devices_yoy_pct 至少五台设备的用户同比
mi_home_app_mau_million 米家月活
mi_home_app_mau_yoy_pct 米家月活同比
ai_assistant_mau_million AI助手月活
ai_assistant_mau_yoy_pct AI助手月活同比
global_mau_million 全球月活
wearable_bands_global_rank 全球腕带综合类别排名
tws_global_rank 全球TWS排名
smart_ev_ai_new_initiatives_revenue_rmb_billion 汽车/AI/新业务分部收入
smart_ev_ai_new_initiatives_revenue_yoy_pct 汽车/AI/新业务收入同比
smart_ev_revenue_rmb_billion 智能电动汽车收入
ai_other_revenue_rmb_billion 分部其他相关收入（含AI，非独立云）
smart_ev_deliveries 季度汽车交付
smart_ev_deliveries_yoy_pct 汽车交付同比
smart_ev_ai_new_initiatives_gross_margin_pct 汽车/AI/新业务毛利率
smart_ev_ai_new_initiatives_operating_loss_rmb_billion 汽车/AI/新业务经营亏损
smart_ev_ai_new_initiatives_operating_loss_q1_rmb_billion 对照季Q1分部经营亏损
rd_expense_rmb_billion 研发费用
rd_expense_yoy_pct 研发费同比
capex_rmb_billion 资本开支
cash_resources_rmb_billion 现金资源（非可分配净现金）
cash_and_equivalents_rmb_billion 现金及等价物
total_borrowings_rmb_billion 借款总额
diluted_shares_billion 加权平均摊薄股数
operating_cash_flow_rmb_billion 经营现金流
"""
HISTORICAL = """
mimo_v25_weekly_tokens_trillion MiMo旧观察周用量|万亿token|7/20–26，OpenRouter，不是最新付费量
robotics_1_pretraining_hours XR-1预训练规模|小时|公开下界，非本期新增运行时数
robotics_1_posttraining_hours XR-1后训练规模|小时|与预训练属不同阶段，不累加
robot_factory_best_task_success_pct 工厂双侧上料任务成功率|%|公司特定任务，非全厂良率
robot_factory_other_task_success_floor_pct 两项新增任务的原观察成功率|%|旧任务指标，非本期复测
share_buyback_program_hkd_billion 回购计划规模|十亿港元|原计划上限，不是已执行金额
share_buyback_executed_2026_hkd_billion 旧回购执行累计|十亿港元|仅截至8/13，不用后来零散回购拼接累计
ai_investment_plan_usd_billion 三年AI投入计划（旧折算）|十亿美元|人民币600亿元规划的历史折算，不是当期支出
"""
PILLARS = {"hstech_cycle":"恒科周期","core_devices":"手机/核心设备","ecosystem_aiot":"手表/AIoT","ev_manufacturing":"汽车/制造","ai_cloud_models":"云/大模型","vla_data_loop":"VLA数据链","supply_chain":"供应链","tesla_v3_readthrough":"Tesla映射"}
SEGMENTS = {"smartphones":"手机","iot_lifestyle":"IoT及生活消费品","internet_services":"互联网服务",
            "smart_ev":"智能汽车","ai_other":"其他相关业务（含AI）"}
INVALIDATION = (
    ("smartphone_gross_margin_pct","手机毛利率观察线","%"),
    ("smart_ev_segment_gross_margin_pct","汽车/AI/新业务毛利率观察线","%"),
    ("smart_ev_segment_operating_loss_rmb_billion","汽车/AI/新业务经营亏损观察线","十亿元人民币"),
    ("aiot_device_yoy_pct","AIoT连接设备同比增速观察线","%"),
    ("hstech_drawdown_pct","恒科回撤幅度观察线","%"),
    ("robotics_no_product_evidence_days","机器人无新增产品证据观察期","天"),
)
FIXED_HKD_LINE = 26.50

def get(s, path):
    for key in path.split("."):
        if not isinstance(s, dict):
            return None
        s = s.get(key)
    return s

def numeric(x):
    return type(x) in (int, float) and isfinite(x)

def pretty(n, digits=2):
    return f"{n:,.{digits}f}".rstrip("0").rstrip(".") if digits else f"{n:,.0f}"

def _value(snapshot, field):
    # A tuple is a short allowlist of equivalent persisted input/output fields.
    if callable(field):
        return field(snapshot)
    paths = (field,) if isinstance(field, str) else field
    return next((v for path in paths if numeric(v := get(snapshot, path))), None)

def _distance(price_path, reference, *, percent=False):
    def read(snapshot):
        price = get(snapshot, price_path)
        base = get(snapshot, reference) if isinstance(reference, str) else reference
        if not numeric(price) or price <= 0 or not numeric(base) or base <= 0:
            return None
        return (price / base - 1) * 100 if percent else price - base
    return read

def _tesla_gates(snapshot):
    met, total = (get(snapshot,"investment_model.tesla_v3_benchmark."+k) for k in ("met_count","total_count"))
    if not all(numeric(x) and int(x) == x for x in (met,total)) or not (0 <= met <= total and total > 0):
        return None
    return int(met), int(total)

def build_reference_changes(previous, current):
    rows = []
    def add(group, label, path, unit, note, *, focus=False, pct=False, digits=2, scale=1):
        a, b = (_value(s, path) for s in (previous, current))
        a, b = (v * scale if numeric(v) else None for v in (a, b))
        available = numeric(a) and numeric(b)
        diff = b-a if available else None
        delta_unit = "个百分点" if unit == "%" else unit
        delta = ("+" if diff > 0 else "") + pretty(diff, digits) + " " + delta_unit if available and diff else ("未变" if available else "不可比")
        if pct and available and a:
            delta += f"（{(b/a-1)*100:+.2f}%）"
        rows.append(dict(group=group,label=label,before=pretty(a,digits) if numeric(a) else "未取得",
                         after=pretty(b,digits) if numeric(b) else "未取得",unit=unit,change=delta,
                         note=note,focus=focus))
    for key, label in (("long_thesis_score","综合评分"),("risk_score","风险观察分"),("confidence","数据覆盖分")):
        add("评分",label,"scores."+key,"分","风险分高代表压力大；覆盖不是涨跌概率",focus=True)
    for key, label in PILLARS.items():
        weight = get(current, "investment_model.weights."+key)
        add("评分",label,"scores.modules."+key+".score","分",f"综合权重 {weight*100:g}%" if numeric(weight) else "权重未取得")
        add("评分参数",label+"权重",("investment_model.weights."+key,"config.investment_model.weights."+key),
            "%","仅显示各期已保存权重；不是因子评分或仓位",scale=100)
    for asset, label, unit in (("xiaomi","小米","港元"),("hstech","恒科","点"),("tesla","Tesla","美元")):
        pre = "price_metrics."+asset+"."
        dates = (get(previous,pre+"last_date") or "日期未取得")+" → "+(get(current,pre+"last_date") or "日期未取得")
        add("行情",label+"收盘",pre+"last_close",unit,dates,focus=True,pct=True)
        for key, title, u in (("return_20d_pct","20日收益","%"),("return_60d_pct","60日收益","%"),("sma20","20日线",unit),("sma50","50日线",unit),("sma200","200日线",unit),("drawdown_from_52w_high_pct","距52周收盘高点","%"),("distance_from_52w_low_pct","距52周收盘低点","%")):
            add("行情",label+title,pre+key,u,dates,focus=asset=="xiaomi" and key in ("sma20","sma50","sma200"))
        for key,title in (("high_52w_close","52周最高收盘"),("low_52w_close","52周最低收盘")):
            add("技术与相对强弱",label+title,pre+key,unit,"最近365日内已取得的收盘价极值，不是盘中高低点")
        add("技术与相对强弱",label+"在52周收盘区间的位置",pre+"price_position_52w","%",
            "0%为区间最低收盘，100%为最高；不是收益率或概率",scale=100)
        if asset != "hstech":
            add("行情",label+"65日均量",pre+"avg_volume_65","股","含当日在内的最近65个交易日；未保存完整成交量则留空",digits=0)
            add("行情",label+"65日量比",pre+"volume_ratio_65d","倍","当日成交量÷含当日的65日均量；不同于前20日量比")
    close = "price_metrics.xiaomi.last_close"
    for period in (20,50,200):
        add("技术与相对强弱",f"小米收盘距{period}日线",_distance(close,f"price_metrics.xiaomi.sma{period}",percent=True),
            "%","各期收盘÷同期均线−1；正值在线上，负值在线下")
    for percent,unit in ((False,"港元"),(True,"%")):
        add("技术与相对强弱","小米收盘距固定26.50"+("（幅度）" if percent else "（价差）"),
            _distance(close,FIXED_HKD_LINE,percent=percent),unit,
            "两期均以固定HK$26.50比较；不同于动态50日线，不表示全天守住",focus=not percent)
    add("技术与相对强弱","小米日内低点距固定26.50",_distance("outlook.today.low",FIXED_HKD_LINE),"港元",
        "各期最低价减HK$26.50；与收盘是否重返观察线分开")
    for key, label, u in (("change_pct","当日涨幅","%"),("return_5d_pct","小米近5日收益","%"),("hstech_return_5d_pct","恒科近5日收益","%"),("high","日内高点","港元"),("low","日内低点","港元"),("open","开盘","港元"),("volume","小米成交量","股"),("volume_ratio","前20日量比","倍")):
        add("行情",label,"outlook.today."+key,u,"按各自最近完整交易日；均量不含当日")
    for key, label,u in (("rsi14","RSI(14)","点"),("atr14","ATR(14)","港元"),("support20","20日区间低点","港元"),("resistance20","20日区间高点","港元"),("support60","60日区间低点","港元"),("resistance60","60日区间高点","港元")):
        add("技术与相对强弱",label,"outlook.technical."+key,u,"Wilder平滑；区间极值不是目标价",focus=key=="rsi14",digits=3 if key=="atr14" else 2)
    for key,label,u in (("xiaomi_relative_20d_pct","小米20日超额","个百分点"),("xiaomi_relative_60d_pct","小米60日超额","个百分点"),("beta_60d","60日贝塔",""),("correlation_60d","60日相关系数","")):
        add("技术与相对强弱",label,"investment_model.cycle."+key,u,"同交易日窗口，历史敏感度不是未来弹性")
    for k,label in (("bear","谨慎"),("base","基准"),("bull","乐观")):
        for f,name,u in (("per_share_hkd","每股敏感值","港元"),("vs_current_price_pct","相对当时股价空间","%")):
            add("估值",label+name,f"investment_model.valuation.scenarios.{k}.{f}",u,"各期披露的单季收入年化情景；跨季差值同时受新财报和行情影响，不是目标价或价格下限",focus=k=="base" and f=="vs_current_price_pct")
        # Only named public SOTP inputs are projected, never the full config.
        def assumption(field):
            return tuple(prefix+f".scenarios.{k}."+field for prefix in (
                "config.investment_model.valuation","public_valuation_assumptions.valuation","investment_model.valuation"))
        for segment,title in SEGMENTS.items():
            add("估值参数",f"{label}·{title}收入倍数",assumption("multiples."+segment),"倍",
                "分部季度收入静态年化后的情景倍数，非市场实测交易倍数")
        add("估值参数",label+"·金融资源计入比例",assumption("capital_resource_haircut"),"%",
            "折后保留比例：金融资源×该比例−全额借款；不是扣除比例",scale=100)
        for field,title in (("capital_bridge_rmb_billion","金融资源扣债后金额"),("equity_value_rmb_billion","权益价值")):
            add("估值",label+"·"+title,f"investment_model.valuation.scenarios.{k}.{field}","十亿元人民币",
                "情景推导金额，不是资产负债表净现金或市值")
    for key,label,unit in INVALIDATION:
        add("投资逻辑观察参数",label,("config.investment_model.invalidation_thresholds."+key,
            "public_valuation_assumptions.invalidation_thresholds."+key),unit,
            "已保存的研究观察阈值，不是当期实测值，也不表示触发交易")
    old, new = _tesla_gates(previous), _tesla_gates(current)
    def fraction(v):
        return f"{v[0]}/{v[1]}" if v is not None else "—"
    change = "不可比" if old is None or new is None else ("分母变化，不直接比差" if old[1] != new[1]
             else "未变" if old == new else f"{new[0]-old[0]:+d} 项")
    rows.append(dict(group="历史专项观察",label="Tesla V3已核验里程碑/总项数",before=fraction(old),
                     after=fraction(new),unit="项",change=change,focus=True,
                     note="按原模型六项证据门槛计数；不是完成概率、外部销量或小米商业化分"))
    add("估值","人民币兑港元","investment_model.valuation.fx_hkd_per_rmb","港元/人民币","取各次汇率输入",digits=5)
    fin="config.manual_financial_snapshot."
    for line in FINANCIAL.strip().splitlines():
        k,label=line.split(" ",1)
        unit=("%" if "_pct" in k else "十亿元人民币" if k.endswith("_rmb_billion") else "十亿股" if k=="diluted_shares_billion" else "百万" if k.endswith("_million") else "元人民币" if k.endswith("_rmb") else "名" if k.endswith("_rank") else "辆")
        period=get(current,fin+"period") or "观察期未记录"
        note=f"{period}，比较的是两次报告的输入；留用同一季不代表经营没有变化"
        field_note=get(current,fin+"field_notes."+k)
        if field_note:
            note += "；"+str(field_note)
        add("财务与经营底稿",label,fin+k,unit,note,digits=6 if k=="diluted_shares_billion" else 4 if "_rmb_billion" in k else 2,focus=k=="smartphone_gross_margin_pct")
    for line in HISTORICAL.strip().splitlines():
        k,rest=line.split(" ",1); label,u,note=rest.split("|")
        add("历史专项观察",label,fin+k,u,note)
    return dict(previous_date=get(previous,"outlook.today.market_date"),current_date=get(current,"outlook.today.market_date"),rows=rows)
