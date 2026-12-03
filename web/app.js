const moduleLabels = {
  hstech_cycle: "恒科周期",
  core_devices: "手机/核心设备",
  ecosystem_aiot: "手表/AIoT生态",
  ev_manufacturing: "汽车/制造",
  ai_cloud_models: "云/大模型",
  vla_data_loop: "VLA数据闭环",
  supply_chain: "供应链",
  tesla_v3_readthrough: "Optimus V3映射",
};

const scoreOrder = [
  "hstech_cycle",
  "core_devices",
  "ecosystem_aiot",
  "ev_manufacturing",
  "ai_cloud_models",
  "vla_data_loop",
  "supply_chain",
  "tesla_v3_readthrough",
];

let currentSnapshot = null;
let currentNewsFilter = "all";
let refreshTimer = null;
let historySessions = 60;
const scoreHistoryFilters = { range: "30", basis: "comparable", frequency: "daily" };
let scoreHistorySelectedId = null;
const scoreHistorySeries = [
  { key: "long_thesis_score", label: "长期逻辑", className: "thesis", direction: "证据强弱", color: "#177f78" },
  { key: "risk_score", label: "风险观察", className: "risk", direction: "风险压力", color: "#b36b00" },
  { key: "confidence", label: "数据覆盖", className: "coverage", direction: "数据可用性", color: "#2859c5" },
];
const staticMode = Boolean(window.XIAOMI_SNAPSHOT_PAYLOAD);

const $ = (id) => document.getElementById(id);

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function fmt(value, suffix = "") {
  if (value === null || value === undefined || value === "") return "-";
  return `${value}${suffix}`;
}

function numeric(value) {
  return value !== null && value !== undefined && value !== "" && Number.isFinite(Number(value));
}

function fixed(value, suffix = "", signed = false) {
  if (!numeric(value)) return "—";
  const n = Number(value);
  return `${signed && n > 0 ? "+" : ""}${n.toLocaleString("zh-CN", { maximumFractionDigits: 2, minimumFractionDigits: 2 })}${suffix}`;
}

function safeUrl(value) {
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) && !url.username && !url.password ? url.href : "";
  } catch { return ""; }
}

function scoreWidth(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "0%";
  return `${Math.max(0, Math.min(100, number))}%`;
}

function formatDateTime(value) {
  if (!value) return "-";
  if (typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value)) return value;
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return `${parsed.toLocaleString("zh-CN", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  })}（北京时间）`;
}

function retrospectiveAssessment(value) {
  if (value?.report_kind !== "retrospective_close_review") return null;
  const cutoff = Date.parse(value.assessment_as_of);
  const generated = Date.parse(value.generated_at);
  const dateLabel = (stamp) => Number.isFinite(stamp) ? new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", month: "2-digit", day: "2-digit" }).format(new Date(stamp)) : "日期待核验";
  return {
    headline: `${dateLabel(cutoff)}收盘复盘 · ${dateLabel(generated)}补做，非当日实时判断`,
    detail: `行情/评估截点 ${formatDateTime(value.assessment_as_of)}；实际查询/生成 ${formatDateTime(value.generated_at)}。评分保留在真实生成时点，不回填为截点当天的判断。`,
  };
}

function setRefreshStatus(message) {
  $("refreshStatus").textContent = message;
}

function showToast(message) {
  const toast = $("toast");
  toast.textContent = message;
  toast.classList.add("is-visible");
  window.clearTimeout(showToast.timer);
  showToast.timer = window.setTimeout(() => toast.classList.remove("is-visible"), 3200);
}

async function loadDashboard() {
  let payload = window.XIAOMI_SNAPSHOT_PAYLOAD;
  if (payload) {
    if (!payload.snapshot) payload = { snapshot: payload };
    $("refreshButton").hidden = true;
    $("refreshStatus").hidden = true;
    $("reportLink").hidden = true;
  } else {
    const response = await fetch("/api/latest", { cache: "no-store" });
    if (!response.ok) throw new Error("latest snapshot unavailable");
    payload = await response.json();
  }
  currentSnapshot = payload.snapshot;
  render(payload);
  if (typeof window.dispatchEvent === "function" && typeof Event === "function") window.dispatchEvent(new Event("dashboard-ready"));
}

function render(payload) {
  const snapshot = payload.snapshot;
  const scores = snapshot.scores || {};
  const model = snapshot.investment_model || {};
  const modules = model.pillars || scores.modules || {};
  $("runDate").textContent = `${staticMode ? "离线快照 · " : ""}运行日期 ${snapshot.run_date || "-"}`;
  $("generatedAt").textContent = snapshot.generated_at
    ? `生成 ${formatDateTime(snapshot.generated_at)}`
    : "";
  if (payload.freshness?.message) {
    $("generatedAt").textContent += ` · ${payload.freshness.message}`;
  }
  const assessment = retrospectiveAssessment(snapshot);
  $("assessmentNotice").hidden = !assessment;
  $("assessmentNotice").textContent = assessment ? `${assessment.headline}。${assessment.detail}` : "";
  $("stance").textContent = model.stance || scores.stance || "-";
  $("oneLine").textContent = snapshot.outlook?.summary || (model.cycle?.phase
    ? `恒科处于“${model.cycle.phase}”。小米的设备与汽车入口已形成规模，但云、大模型和机器人估值必须继续通过收入、跨站点部署与单位经济性验证。`
    : "小米的设备与汽车入口已形成规模，云、大模型和机器人估值仍需分阶段验证。");
  const values = {
    long: Object.hasOwn(model, "composite_score") ? model.composite_score : scores.long_thesis_score,
    risk: Object.hasOwn(model, "risk_score") ? model.risk_score : scores.risk_score,
    confidence: Object.hasOwn(model, "confidence") ? model.confidence : scores.confidence,
  };
  Object.entries(values).forEach(([key, value]) => {
    $(`${key}Score`).textContent = numeric(value) ? fmt(value) : "待核验";
    $(`${key}Score`).classList.toggle("score-missing", !numeric(value));
    $(`${key}Meter`).style.width = scoreWidth(value);
    $(`${key}Meter`).parentElement.hidden = !numeric(value);
  });
  renderModelCoverage(model);
  renderScoreHistory(snapshot);

  renderQuotes(snapshot.price_metrics || {}, model.cycle || {});
  renderReferenceComparison(snapshot.reference_changes);
  renderOutlook(snapshot.outlook || {});
  renderHistory(snapshot);
  renderCycle(model.cycle || {});
  renderValuation(model.valuation || {}, snapshot.public_valuation_assumptions || snapshot.config?.investment_model || {});
  renderReviewedEvents(snapshot.reviewed_evidence || {});
  renderAShares(snapshot.a_share_watchlist || []);
  renderModules(modules);
  renderModuleCanvas(modules);
  renderFinancial(snapshot.public_financial || snapshot.config?.manual_financial_snapshot || {});
  renderNarrative(model.narrative_chain || []);
  renderV3(model.tesla_v3_benchmark || {});
  renderAlerts(model.alerts || []);
  renderRepos(snapshot.github_repos || []);
  renderNews(snapshot.classified_news || []);
  renderSources(snapshot.source_statuses || [], payload.source_counts || {}, snapshot);
}

function renderModelCoverage(model) {
  const definition = "风险观察分越高表示待关注因素越多；数据覆盖分反映来源及字段可用程度。";
  $("scoreDefinition").textContent = `${model.score_note || "三项均为0–100的启发式评分，不代表涨跌概率或统计置信度。"}${definition}`;
  $("confidenceScore").title = model.confidence_label || "数据覆盖分";
  const financial = model.financial_coverage || {};
  const fragments = [];
  if (numeric(financial.coverage_pct)) fragments.push(`财务与运营字段覆盖 ${fixed(financial.coverage_pct, "%")}`);
  if (numeric(model.pillar_weight_coverage_pct)) fragments.push(`已覆盖因子权重 ${fixed(model.pillar_weight_coverage_pct, "%")}`);
  const labels = { xiaomi: "小米", hstech: "恒科", tesla: "Tesla" };
  const freshnessLabels = { missing: "行情缺失", stale: "行情滞后", future: "行情日期异常", unverifiable: "行情日期待核验", current: "日期检查通过" };
  const markets = model.market_freshness?.markets || {};
  const issueMessages = [];
  Object.entries(markets).forEach(([key, value]) => {
    if (value.status !== "current") issueMessages.push(`${labels[key] || key}：${freshnessLabels[value.status] || "行情状态待核验"}（观测 ${value.quote_date || "—"}；预期最近完成工作日 ${value.expected_last_completed_weekday || "—"}${numeric(value.weekday_lag) ? `；滞后 ${value.weekday_lag} 个工作日` : ""}）`);
  });
  if (financial.available === false) issueMessages.push(`必要财务或运营字段不足，部分评分和结论暂停；缺少 ${financial.missing_fields?.length || "若干"} 项字段。`);
  $("modelCoverage").innerHTML = `${fragments.length ? `<p>${escapeHtml(fragments.join(" · "))}</p>` : ""}${issueMessages.map((message) => `<p class="coverage-issue">${escapeHtml(message)}</p>`).join("")}${model.market_freshness?.calendar_note ? `<details><summary>行情日期检查口径</summary><p>${escapeHtml(model.market_freshness.calendar_note)}</p></details>` : ""}`;
  $("modelCoverage").hidden = !fragments.length && !issueMessages.length && !model.market_freshness?.calendar_note;
}

function scoreHistoryValue(value) {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 100 ? value : null;
}

function scoreHistoryTime(value, dateOnly = false) {
  const time = typeof value === "number" ? value : Date.parse(value);
  if (!Number.isFinite(time)) return "时间未记录";
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
    ...(dateOnly ? {} : { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }),
  }).format(new Date(time));
}

function scoreHistoryView(snapshot, filters = scoreHistoryFilters) {
  const history = snapshot.score_history || {};
  const raw = Array.isArray(history.records) ? history.records : [];
  const all = raw.map((record, index) => ({ ...record, _timestamp: Date.parse(record.generated_at), _id: String(record.run_id ?? `undated-${index}`) }))
    .filter((record) => Number.isFinite(record._timestamp)).sort((a, b) => a._timestamp - b._timestamp || a._id.localeCompare(b._id))
    .map((record, index) => ({ ...record, _allIndex: index }));
  const latest = all.at(-1);
  let rows = all;
  if (filters.basis === "comparable" && latest) {
    rows = latest.comparable_group_id ? rows.filter((record) => record.comparable_group_id === latest.comparable_group_id) : [latest];
  }
  const basisCount = rows.length, basisFirst = rows[0];
  if (filters.range !== "all" && latest) rows = rows.filter((record) => record._timestamp >= latest._timestamp - Number(filters.range) * 86400000);
  const rangeExcludedCount = basisCount - rows.length;
  const queryCount = rows.length;
  if (filters.frequency === "daily") {
    const daily = new Map();
    rows.forEach((record) => daily.set(new Date(record._timestamp + 8 * 3600000).toISOString().slice(0, 10), record));
    rows = [...daily.values()];
  }
  // Retain measurement changes even when their first query is hidden by a filter.
  rows = rows.map((record, index) => {
    const interval = all.slice(index ? rows[index - 1]._allIndex + 1 : record._allIndex, record._allIndex + 1);
    return { ...record,
      _metricBreaks: [...new Set(interval.flatMap((item) => item.metric_breaks || []))],
      _measurementChangeNotes: [...new Set(interval.flatMap((item) => item.measurement_change_notes || []))],
    };
  });
  return { history, rows, all, latest, queryCount, basisCount, basisFirst, rangeExcludedCount, invalidTimeCount: raw.length - all.length };
}

function scoreHistorySameSegment(a, b) {
  return Boolean(a && b && a.comparable_group_id && a.segment_id && a.comparable_group_id === b.comparable_group_id && a.segment_id === b.segment_id);
}

function scoreHistoryMetricBreak(previous, record, key) {
  if (!record) return false;
  if ((record._metricBreaks || record.metric_breaks || []).includes(key)) return true;
  const before = previous?.metric_segment_ids?.[key], current = record.metric_segment_ids?.[key];
  return Boolean(before && current && before !== current);
}

function previousComparableScoreRecord(rows, index) {
  const selected = rows[index];
  if (!selected || selected.break_before) return null;
  for (let i = index - 1; i >= 0; i -= 1) {
    if (scoreHistorySameSegment(rows[i], selected)) return rows[i];
    if (rows[i].segment_id !== selected.segment_id) break;
  }
  return null;
}

function scoreHistorySegments(rows, key) {
  const segments = [];
  let segment = [];
  rows.forEach((record, index) => {
    const value = scoreHistoryValue(record[key]);
    if (value === null || record.break_before || scoreHistoryMetricBreak(rows[index - 1], record, key) || (index > 0 && !scoreHistorySameSegment(rows[index - 1], record))) {
      if (segment.length) segments.push(segment);
      segment = [];
    }
    if (value !== null) segment.push(record);
  });
  if (segment.length) segments.push(segment);
  return segments;
}

function scoreHistoryScoreText(value) {
  const score = scoreHistoryValue(value);
  return score === null ? "未记录" : Number(score.toFixed(1)).toLocaleString("zh-CN");
}

function scoreHistoryDelta(value, previous) {
  const score = scoreHistoryValue(value), before = scoreHistoryValue(previous);
  if (score === null || before === null) return "无可比分差";
  const delta = Math.round((score - before) * 10) / 10;
  return `${delta > 0 ? "+" : ""}${delta.toFixed(1)} 分`;
}

function scoreHistoryRecordDelta(record, previous, key) {
  if (scoreHistoryMetricBreak(previous, record, key)) return "测量口径调整，暂不比较";
  return scoreHistoryDelta(record?.[key], previous?.[key]);
}

function renderScoreHistory(snapshot) {
  const view = scoreHistoryView(snapshot);
  const { rows, history } = view;
  const countLabel = `${rows.length} 个显示记录 / ${view.queryCount} 次查询`;
  const basisLabel = scoreHistoryFilters.basis === "comparable" ? "当前可比口径" : "全部口径";
  const earlierNote = view.rangeExcludedCount ? `；另有 ${view.rangeExcludedCount} 次更早${scoreHistoryFilters.basis === "comparable" ? "可比" : ""}查询（最早 ${scoreHistoryTime(view.basisFirst._timestamp, true)}），切换“全部时间”查看` : "";
  $("scoreHistoryScope").textContent = rows.length ? `${basisLabel} · ${countLabel} · ${scoreHistoryTime(rows[0]._timestamp, true)} — ${scoreHistoryTime(rows.at(-1)._timestamp, true)}（北京时间）${earlierNote}${view.invalidTimeCount ? `；另有 ${view.invalidTimeCount} 条记录缺少有效查询时间，未绘图` : ""}` : "当前筛选没有可显示的历史评分记录。";
  $("scoreHistoryPicker").hidden = !rows.length;
  $("scoreHistoryTableDetails").hidden = !rows.length;
  const notes = [
    "历史分数取自当时保存的查询，不按今天的模型回填。三条序列统一为0–100，数据覆盖分不表示上涨信心。",
    "横轴使用真实查询时间；没有查询的日期不补点。缺失分数不画成0，口径或连续分段变化不连线。",
    "每日末次取北京时间当天最后一条符合所选口径的记录，不取平均。最近30天以最新保存查询为截止。",
    "分差仅与当前窗口中前一次同组、同连续分段记录比较；缺失分数或跨断点不计算分差。",
    "数据覆盖的测量口径调整（如报价日期解析或交易日历校验）单独断线，不代表经营或上涨信心改善；同期长期逻辑与风险可在规则相同的情况下继续比较。",
    ...(Array.isArray(history.notes) ? history.notes : []),
    ...(Array.isArray(history.warnings) ? history.warnings : []),
  ];
  $("scoreHistoryMethod").innerHTML = notes.map((note) => `<p>${escapeHtml(note)}</p>`).join("");
  if (!rows.length) {
    if (window.XiaomiComparison) window.XiaomiComparison.render(snapshot, rows);
    $("scoreHistoryMetrics").innerHTML = "";
    $("scoreHistoryChart").innerHTML = '<p class="empty-chart">尚无符合条件的保存记录。可切换全部时间或全部口径查看；只有已保存的历史评分会显示。</p>';
    $("scoreHistoryChartNote").textContent = view.invalidTimeCount ? `${view.invalidTimeCount} 条记录的查询时间无法确认，未进行时间定位。` : "";
    $("scoreHistoryDetail").innerHTML = "";
    $("scoreHistoryRows").innerHTML = "";
    $("scoreHistorySelection").innerHTML = "";
    return;
  }
  if (!rows.some((record) => record._id === scoreHistorySelectedId)) scoreHistorySelectedId = rows.at(-1)._id;
  const last = rows.at(-1), previous = previousComparableScoreRecord(rows, rows.length - 1);
  $("scoreHistoryMetrics").innerHTML = scoreHistorySeries.map((series) => `<article class="score-history-metric score-history-${series.className}"><span>本窗口末次 · ${series.label}</span><strong>${scoreHistoryScoreText(last[series.key])}</strong><small>${previous ? `较 ${escapeHtml(scoreHistoryTime(previous._timestamp))}：${scoreHistoryRecordDelta(last, previous, series.key)}` : "暂无前次同段可比记录"}</small></article>`).join("");
  $("scoreHistorySelection").innerHTML = rows.map((record) => `<option value="${escapeHtml(record._id)}">${escapeHtml(scoreHistoryTime(record._timestamp))} · ${escapeHtml(record.model_version || "版本未记录")}</option>`).join("");
  $("scoreHistorySelection").value = scoreHistorySelectedId;
  $("scoreHistoryTableSummary").textContent = `查看本窗口查询记录（${rows.length} 条）`;
  $("scoreHistoryRows").innerHTML = [...rows].reverse().map((record) => `<tr data-score-row="${escapeHtml(record._id)}"><td><button type="button" class="score-history-row-button" data-score-select="${escapeHtml(record._id)}">${escapeHtml(scoreHistoryTime(record._timestamp))}</button></td>${scoreHistorySeries.map((series) => `<td>${scoreHistoryScoreText(record[series.key])}</td>`).join("")}<td>${escapeHtml(record.model_version || "未记录")} / ${escapeHtml(record.financial_period || "未记录")}</td><td>${escapeHtml(record.break_before ? (record.break_reasons || []).join("；") || "新分段起点" : record.scoring_basis || "口径未记录")}${(record._metricBreaks || []).length ? `<br>${escapeHtml(record._metricBreaks.map((key) => scoreHistorySeries.find((series) => series.key === key)?.label || key).join("、"))}测量口径变化` : ""}</td></tr>`).join("");
  if (!window.XiaomiComparison?.render(snapshot, rows)) {
    renderScoreHistoryChart(rows);
    if (window.XiaomiComparison) $("scoreHistoryChartNote").textContent += " 此快照未包含价格与事件联动数据，未补造这些轨道。";
  }
  renderSelectedScoreHistory(rows);
}

function renderScoreHistoryChart(rows) {
  const W = 1120, H = 290, pad = { left: 46, right: 24, top: 26, bottom: 42 };
  const firstTime = rows[0]._timestamp, lastTime = rows.at(-1)._timestamp;
  const span = lastTime - firstTime;
  const x = (time) => span ? pad.left + (time - firstTime) / span * (W - pad.left - pad.right) : (W + pad.left - pad.right) / 2;
  const y = (value) => H - pad.bottom - value / 100 * (H - pad.top - pad.bottom);
  const grid = [0, 25, 50, 75, 100].map((tick) => `<line x1="${pad.left}" x2="${W - pad.right}" y1="${y(tick)}" y2="${y(tick)}" class="chart-gridline"/><text x="${pad.left - 9}" y="${y(tick) + 4}" text-anchor="end">${tick}</text>`).join("");
  const ticks = span ? Array.from({ length: 5 }, (_, i) => firstTime + span * i / 4) : [firstTime];
  const dateTicks = ticks.map((time, i) => {
    const label = new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", month: "2-digit", day: "2-digit", ...(span < 86400000 ? { hour: "2-digit", minute: "2-digit", hour12: false } : {}) }).format(new Date(time));
    return `<text x="${x(time)}" y="${H - 12}" text-anchor="${ticks.length === 1 ? "middle" : i === 0 ? "start" : i === ticks.length - 1 ? "end" : "middle"}">${escapeHtml(label)}</text>`;
  }).join("");
  const paths = scoreHistorySeries.map((series) => scoreHistorySegments(rows, series.key).filter((segment) => segment.length > 1).map((segment) => `<path class="score-history-line score-history-line-${series.className}" d="${segment.map((record, i) => `${i ? "L" : "M"}${x(record._timestamp).toFixed(2)},${y(record[series.key]).toFixed(2)}`).join(" ")}"/>`).join("")).join("");
  const boundaries = rows.map((record, i) => ({ record, general: i > 0 && (record.break_before || !scoreHistorySameSegment(rows[i - 1], record)), metrics: i > 0 ? scoreHistorySeries.filter((series) => scoreHistoryMetricBreak(rows[i - 1], record, series.key)) : [] })).filter((item) => item.general || item.metrics.length);
  const boundaryLines = boundaries.map(({ record, general, metrics }) => `<line class="score-history-boundary" x1="${x(record._timestamp)}" x2="${x(record._timestamp)}" y1="${pad.top - 12}" y2="${H - pad.bottom}"><title>${escapeHtml(general ? "评分口径或连续分段断点" : `${metrics.map((series) => series.label).join("、")}测量口径变化`)}</title></line><text class="score-history-boundary-label" x="${x(record._timestamp) - 3}" y="${pad.top - 15}" text-anchor="end">${general ? "断点" : "覆盖口径"}</text>`).join("");
  const points = rows.map((record) => {
    const assessment = retrospectiveAssessment(record);
    const label = `${scoreHistoryTime(record._timestamp)}，${scoreHistorySeries.map((series) => `${series.label}${scoreHistoryScoreText(record[series.key])}`).join("，")}${assessment ? `；${assessment.headline}；${assessment.detail}` : ""}`;
    const marks = scoreHistorySeries.map((series) => scoreHistoryValue(record[series.key]) === null ? "" : `<circle cx="${x(record._timestamp)}" cy="${y(record[series.key])}" r="3.8" fill="${series.color}" stroke="white" stroke-width="1.2"/>`).join("");
    return `<g class="score-history-point" data-score-select="${escapeHtml(record._id)}" role="button" tabindex="0" aria-label="${escapeHtml(label)}"><title>${escapeHtml(label)}</title>${marks || `<circle cx="${x(record._timestamp)}" cy="${H - pad.bottom + 9}" r="4" fill="white" stroke="#8796a8"/>`}</g>`;
  }).join("");
  $("scoreHistoryChart").innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="group" aria-labelledby="scoreHistoryChartTitle scoreHistoryChartDescription"><title id="scoreHistoryChartTitle">历次查询的长期逻辑、风险观察和数据覆盖评分</title><desc id="scoreHistoryChartDescription">纵轴固定0至100，横轴为真实查询时间。点击或键盘选中记录查看详情。${rows.length}条记录，${boundaries.length}个口径或连续分段断点。</desc>${grid}${boundaryLines}${paths}<line id="scoreHistoryCursor" class="chart-cursor" x1="${x(lastTime)}" x2="${x(lastTime)}" y1="${pad.top}" y2="${H - pad.bottom}"/>${points}${dateTicks}</svg>`;
  const missing = rows.filter((record) => scoreHistorySeries.some((series) => scoreHistoryValue(record[series.key]) === null)).length;
  $("scoreHistoryChartNote").textContent = `${rows.length === 1 ? "当前只有1次可显示查询，暂不能判断评分走势。" : "点击图中记录或用下方选择框查看当时状态。"}横轴按真实时间间隔，未查询期间不补点${boundaries.length ? `；${boundaries.length}处断线表示口径或连续分段变化（覆盖口径修复仅中断蓝线）` : ""}${missing ? `；${missing}条记录存在未保存的评分，空缺不按0处理` : ""}。`;
}

function renderSelectedScoreHistory(rows) {
  const index = rows.findIndex((record) => record._id === scoreHistorySelectedId);
  const selected = rows[index];
  if (!selected) return;
  const previous = previousComparableScoreRecord(rows, index);
  $("scoreHistorySelection").value = selected._id;
  $("scoreHistoryPrevious").disabled = index === 0;
  $("scoreHistoryNext").disabled = index === rows.length - 1;
  const provenance = { sqlite: "查询存档", dated_json: "日期快照", current_snapshot: "当前快照" }[selected.provenance] || "来源类型未记录";
  const health = selected.source_health || {};
  const healthLabels = { current: "日期匹配", stale: "行情滞后", missing: "数据缺失", unverifiable: "日期待核验", future: "日期异常" };
  const marketLabels = { xiaomi: "小米", hstech: "恒科", tesla: "Tesla" };
  const sourceTimes = Object.entries(health.markets || {}).map(([key, value]) => `${marketLabels[key] || key}：${value.quote_date || "日期未记录"}（${healthLabels[value.status] || value.status || "状态未记录"}）`);
  const factorKeys = [...new Set([...scoreOrder.filter((key) => Object.hasOwn(selected.pillars || {}, key) || Object.hasOwn(previous?.pillars || {}, key)), ...Object.keys(selected.pillars || {}), ...Object.keys(previous?.pillars || {})])];
  const factorRows = factorKeys.map((key) => {
    const current = selected.pillars?.[key], before = previous?.pillars?.[key];
    const value = current?.available === false ? null : current?.score;
    const old = before?.available === false ? null : before?.score;
    return `<tr><td>${escapeHtml(moduleLabels[key] || key)}</td><td>${scoreHistoryScoreText(value)}</td><td>${previous ? scoreHistoryScoreText(old) : "—"}</td><td>${previous ? scoreHistoryDelta(value, old) : "无可比记录"}</td></tr>`;
  }).join("");
  const breakdown = scoreHistorySeries.map((series) => `<span>${series.label} <strong>${scoreHistoryScoreText(selected[series.key])}</strong>${previous ? `（${scoreHistoryRecordDelta(selected, previous, series.key)}）` : ""}</span>`).join("");
  const reasons = Array.isArray(selected.break_reasons) ? selected.break_reasons : [];
  const changes = [...new Set([...(Array.isArray(selected.change_notes) ? selected.change_notes : []), ...(selected._measurementChangeNotes || selected.measurement_change_notes || [])])];
  const assessment = retrospectiveAssessment(selected);
  $("scoreHistoryDetail").innerHTML = `<div class="score-history-detail-head"><h3>${escapeHtml(scoreHistoryTime(selected._timestamp))}</h3><span>${escapeHtml(provenance)} · 查询 ${index + 1}/${rows.length}</span></div><div class="score-history-detail-scores">${breakdown}</div><p class="panel-note">模型 ${escapeHtml(selected.model_version || "版本未记录")} · ${escapeHtml(selected.scoring_basis || "评分口径未记录")} · 财务期 ${escapeHtml(selected.financial_period || "未记录")}</p><p class="panel-note">来源观测：${escapeHtml(sourceTimes.join("；") || (selected.market_date ? `小米行情 ${selected.market_date}` : "历史记录未保留来源日期"))}${numeric(selected.price) ? ` · 小米 HK$${fixed(selected.price)}` : ""}</p><p class="panel-note">${previous ? `分差比较：${escapeHtml(scoreHistoryTime(previous._timestamp))} 的同组、同段查询。` : "当前窗口内没有前一次同段可比记录，暂不计算分差。"}</p>${selected.break_before || reasons.length ? `<p class="score-history-break-note">${escapeHtml(reasons.join("；") || "此记录为新分段起点，不能与前一段直接比较。")}</p>` : ""}${changes.length ? `<p class="panel-note">${escapeHtml(changes.join("；"))}</p>` : ""}${factorRows ? `<details class="evidence-details"><summary>查看各因子及其分差</summary><div class="score-history-table-wrap"><table class="valuation-table"><thead><tr><th>因子</th><th>本次</th><th>前次可比</th><th>分差</th></tr></thead><tbody>${factorRows}</tbody></table></div></details>` : '<p class="panel-note">该历史记录未保存因子明细。</p>'}`;
  if (assessment) $("scoreHistoryDetail").innerHTML = `<p class="score-history-break-note">${escapeHtml(assessment.headline)}。${escapeHtml(assessment.detail)}</p>` + $("scoreHistoryDetail").innerHTML;
  const first = rows[0]._timestamp, last = rows.at(-1)._timestamp;
  const position = last === first ? 571 : 46 + (selected._timestamp - first) / (last - first) * 1050;
  $("scoreHistoryCursor")?.setAttribute("x1", position);
  $("scoreHistoryCursor")?.setAttribute("x2", position);
  $("scoreHistoryChart").querySelectorAll("[data-score-select]").forEach((point) => {
    const active = point.dataset.scoreSelect === selected._id;
    point.classList.toggle("is-selected", active);
    point.setAttribute("aria-pressed", String(active));
  });
  $("scoreHistoryRows").querySelectorAll("[data-score-row]").forEach((row) => row.classList.toggle("is-selected", row.dataset.scoreRow === selected._id));
  window.XiaomiComparison?.syncQuery(selected._id);
}

function selectScoreHistoryRecord(id) {
  const rows = scoreHistoryView(currentSnapshot || {}).rows;
  if (!rows.some((record) => record._id === id)) return;
  scoreHistorySelectedId = id;
  renderSelectedScoreHistory(rows);
}

function renderReferenceComparison(comparison) {
  const panel = $("referenceComparison");
  if (!panel) return;
  const rows = comparison?.rows || [];
  panel.hidden = !rows.length;
  if (!rows.length) return;
  const picker = $("referenceGroup");
  const groups = [...new Set(rows.map(r => r.group))];
  picker.innerHTML = [["key","关键参考"],["all","全部参数"],...groups.map(g => [g,g])]
    .map(([v,g]) => `<option value="${escapeHtml(v)}">${escapeHtml(g)}</option>`).join("");
  picker.value = "key";
  $("referencePrevious").textContent = "上次 · " + comparison.previous_date;
  $("referenceCurrent").textContent = "本次 · " + comparison.current_date;
  const draw = () => {
    const selected = rows.filter(r => picker.value === "all" || (picker.value === "key" ? r.focus : r.group === picker.value));
    $("referenceScope").textContent = `显示 ${selected.length} / ${rows.length} 项。表头为两次港股行情日期；季报、经营披露及美国行情按各行观察期。未披露不计为零。`;
    $("referenceRows").innerHTML = selected.map(r => "<tr>"+[r.label+(r.unit?"（"+r.unit+"）":""),r.before,r.after,r.change,r.note].map(v=>`<td>${escapeHtml(v)}</td>`).join("")+"</tr>").join("");
  };
  picker.onchange = draw;
  draw();
}

function renderReviewedEvents(evidence) {
  $("reviewedAt").textContent = evidence.reviewed_at ? `审阅 ${formatDateTime(evidence.reviewed_at)}` : "尚无已审阅事件";
  const review = evidence.refresh_review || {};
  $("refreshReviewSummary").hidden = !review.summary;
  $("refreshReviewSummary").textContent = review.summary ? `本次更新（${review.window_label || review.window || evidence.reviewed_at}）：${review.summary}` : "";
  const analysisSections = review.analysis_sections || [];
  $("refreshAnalysis").hidden = !analysisSections.length;
  $("refreshAnalysis").innerHTML = analysisSections.map(section => `<article><h3>${escapeHtml(section.title)}</h3><p class="panel-note">${escapeHtml(section.body)}</p></article>`).join("");
  const sourceLabels = {
    official_product_or_service: "官方产品或服务页面",
    company_engineer_social_statement: "公司工程师公开原帖",
    management_social_statement: "管理层公开原帖",
    official_company_social_post: "公司官方账号原帖",
    official_company_filing: "公司向交易所提交的正式文件",
    company_statement_republished: "转载的公司署名表述",
    official_company_release_syndicated: "公司署名新闻稿 / 第三方平台刊载",
    official_company_filing_mirror: "公司披露文件 / 公开镜像",
    company_research_preprint: "公司研究团队预印本 / 作者项目页",
    official_company_financial_update: "公司官方财务更新材料",
    independent_research_primary_public_abstract: "独立研究机构原始公开摘要",
    news_reporting_of_company_statement: "媒体转述公司声明",
    news_reporting_of_management_statement: "媒体转述管理层表述",
    original_news_reporting_of_management_statement: "媒体原创报道 / 管理层发言",
    news_reporting_of_company_teaser: "媒体转述公司新品预告",
    financial_media_market_data_report: "财经媒体收市行情报道",
    independent_research_primary: "独立研究原文",
    original_news_reporting: "媒体原创报道",
    journalist_report_syndicated_with_company_claims: "记者署名稿转载 / 公司陈述", technology_news_syndication_company_claim: "科技媒体转载 / 原始公司帖待核验",
    official_company_disclosure: "公司官方披露", official_company_product_documentation: "官方产品文档", official_company_repository: "公司官方仓库",
    firsthand_journalism_with_management_claims: "媒体报道 / 管理层陈述", news_agency_report_with_company_claims: "媒体报道 / 公司陈述", official_industry_association: "行业协会官方报告", official_industry_association_search_index: "行业协会官方检索记录",
    official_government_disclosure: "政府官方公告",
    original_wire_reporting_syndicated: "通讯社署名稿转载", financial_media_company_announcement_summary: "财经媒体公告摘要", market_data_vendor: "行情供应商", market_data_provider: "行情数据提供商", financial_market_close_reporting: "财经收市报道",
  };
  const verificationLabels = {
    media_body_read_company_statement_attributed: "媒体正文已读 · 明确转述公司公告",
    media_body_read_official_search_index_crosscheck: "媒体正文已读 · 官网检索记录交叉核对",
    issuer_document_mirror_read: "发行人文件公开镜像已读",
    official_page_body_read: "官方页面正文已读",
    report_body_read_official_document_pending: "报道正文已读 · 原公告待取得",
    official_financial_document_selected_sections_read: "正式财务文件相关章节已读",
    official_product_changelog_read: "官方产品更新日志已读 · 非收入验证",
    official_release_read_not_runtime_tested: "官方发行说明已读 · 未运行验证",
    original_social_post_read_forward_looking: "原帖已读 · 前瞻计划尚待兑现",
    original_social_post_read_not_independently_reproduced: "原帖已读 · 未独立复现实测",
    research_body_read_forecast_not_realized: "研究正文已读 · 预测并非已实现报价",
    provider_weekly_price_tables_read_not_company_contracts: "报价商周度原表已读 · 非小米实际采购合同价",
    official_hkex_pdf_read_directory_cross_checked: "港交所公告 PDF 已读 · 对照公司业绩目录，审议安排非业绩结果",
    company_attributed_statement_and_reuters_read: "公司署名转载与路透报道均已读 · 数字按公司披露口径",
    launch_report_and_official_store_listing_read: "发布会报道与官方商城目录已读 · 不等于实际销量",
    company_authored_release_and_official_product_page_read: "公司署名稿及官方产品页已读 · 区分地区与发售日期",
    issuer_filing_pdfs_read_on_public_mirror_media_crosscheck: "公开镜像的公司报表 PDF 已读 · 经媒体交叉核对",
    issuer_monthly_return_read_pages_1_2_3_7_9: "公司月报镜像第 1、2、3、7、9 页已读 · 拟注销不等于已注销",
    original_media_report_read_internal_notice_unavailable: "原创报道已读 · 未取得公司内部通知",
    author_preprint_and_project_read_not_reproduced: "作者预印本及项目页已读 · 未独立复现或核验量产部署",
    official_pdf_and_sec_filing_read_selected_relevant_sections: "官方 PDF 与 SEC 文件已读 · 限相关章节",
    official_public_abstract_read_paid_report_not_accessed: "官方公开摘要已读 · 未取得付费报告",
    official_schedule_read_media_confirmation_no_runtime_test: "官方安排已读 / 媒体确认 · 未做运行测试",
    media_body_read_original_post_pending: "媒体正文已读 · 公司原帖待核验",
    media_body_and_public_tables_cross_checked_primary_filing_pending: "媒体正文与公开表格已交叉核验 · 原始公告待核验",
    media_body_read_official_post_pending: "媒体正文已读 · 官方原帖待核验",
    media_bodies_read_company_original_speech_pending: "媒体正文已读 · 公司原始讲话待核验",
    search_article_text_read_open_failed: "仅检索文本 · 原文打开失败 · 未来预告待兑现",
    close_low_cross_checked_other_ohlc_conflicts_disclosed: "收盘与低点已交叉核验 · 其余 OHLC 字段冲突已披露",
    media_closing_returns_cross_checked: "收市涨幅已交叉核验 · 非交易所逐笔重算",
    research_body_read_not_reproduced: "研究原文已读 · 未独立复现", primary_reporting_read: "记者稿正文已读",
    report_body_read_unconfirmed_sources: "通讯社正文已读 · 消息人士说法未获确认",
    official_search_index_verified_direct_page_unavailable: "官方公告索引已核验 / 原页暂不可读",
    media_search_index_read_official_page_title_verified: "媒体索引与官网标题已核验 / 动态详情未完整取得",
    closed_ohlc_cross_checked: "收盘与开高低价格已交叉核验",
    report_body_read_cross_checked: "记者稿正文已核验", media_search_index_read_primary_post_pending: "转载索引已核验 / 原帖待取得",
    official_document_read: "已阅读官方文件", official_claim_with_explicit_observation_window: "公司披露 · 限定观察期", official_repository_read: "已核验官方仓库",
    company_reported_task_metrics: "公司报告的限定任务指标", journalist_report_read_not_company_filing: "已阅读记者报道 · 尚非公司公告",
    official_search_index_verified_full_page_timeout: "官方检索记录已核验 · 正文未完整取得", official_document_read_later_milestones_unconfirmed: "官方文件已读 · 后续里程碑待核验",
    reported_document_and_company_response_not_adjudicated: "文件报道及公司回应 · 尚无裁定", media_report_read_primary_filing_pending: "媒体报道已读 · 原始公告待核验",
    close_ohlc_cross_checked_volume_approximate: "价格已交叉核验 · 成交量近似", media_close_report_cross_checked: "收市报道已交叉核验", market_data_cross_checked: "行情数据已交叉核验",
  };
  const events = [...(evidence.events || [])].sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")));
  const recentSince = /^\d{4}-\d{2}-\d{2}$/.test(review.recent_events_since || "") ? review.recent_events_since : "2026-09-01";
  const recent = events.filter((item) => item.date >= recentSince);
  const historical = events.filter((item) => !item.date || item.date < recentSince);
  const eventHtml = (item) => {
    const url = safeUrl(item.source_url);
    const discoveryDate = String(item.discovered_at || "").slice(0, 10);
    const discovery = /^\d{4}-\d{2}-\d{2}$/.test(discoveryDate) && item.date && discoveryDate > item.date ? `<span>本轮补录 ${escapeHtml(discoveryDate.slice(5).replace("-", "/"))}</span>` : "";
    return `<article class="reviewed-event"><div class="reviewed-event-meta"><time>${escapeHtml(item.date || "日期未明确")}</time><span>${escapeHtml(sourceLabels[item.source_type] || "来源类型待说明")}</span>${discovery}</div><h3>${url ? `<a href="${escapeHtml(url)}" target="_blank" rel="noreferrer">${escapeHtml(item.title)}</a>` : escapeHtml(item.title)}</h3><p>${escapeHtml(item.summary)}</p><p class="reviewed-implication"><span>投资含义</span>${escapeHtml(item.investment_implication || "影响待进一步验证")}</p><div class="verification-status">${escapeHtml(verificationLabels[item.verification_status] || "核验状态待进一步说明")}</div></article>`;
  };
  $("recentReviewedEvents").innerHTML = recent.map(eventHtml).join("") || `<p class="panel-note">${escapeHtml(recentSince)}以来暂无已审阅的新事件。</p>`;
  $("historicalReviewedEvents").innerHTML = historical.map(eventHtml).join("");
  $("historicalReviewedSummary").textContent = `历史依据（${historical.length} 项）`;
  $("historicalReviewedDetails").hidden = !historical.length;
  const metricLabels = {financial_freshness: "财务观察期", ai_other_revenue: "AI与其他业务收入", mimo_tokens: "MiMo用量", robot_factory_success: "工厂任务成功率", vla_data: "VLA训练数据", cloud: "云和模型商业化", cash_resources: "金融资源", share_count: "股份数口径", wearable_rank: "可穿戴排名", buyback_baseline: "回购统计截止日", ai_investment_plan: "AI投资计划"};
  const notes = Object.entries(evidence.metric_notes || {}).filter(([, value]) => typeof value === "string");
  $("reviewedMetricNotes").innerHTML = notes.map(([key, value]) => `<p><strong>${escapeHtml(metricLabels[key] || "补充口径")}</strong>${escapeHtml(value)}</p>`).join("");
  $("metricNotesDetails").hidden = !notes.length;
}

function renderQuotes(priceMetrics, cycle) {
  $("xiaomiQuote").innerHTML = quoteHtml("小米集团-W", "1810.HK", priceMetrics.xiaomi || {});
  const isProxy = cycle.is_proxy === true;
  $("hstechQuote").innerHTML = quoteHtml(isProxy ? "恒生科技 ETF 代理" : "恒生科技指数", isProxy ? "3033.HK" : "HSTECH", { ...(priceMetrics.hstech || {}), currency: isProxy ? "HKD" : "点" });
  $("teslaQuote").innerHTML = quoteHtml("Tesla", "TSLA", priceMetrics.tesla || {});
}

function renderOutlook(outlook) {
  const today = outlook.today || {};
  const tech = outlook.technical || {};
  $("outlookAsOf").textContent = outlook.as_of ? `评估截至 ${formatDateTime(outlook.as_of)}` : "评估尚未生成";
  $("outlookSummary").textContent = outlook.summary || "当前快照尚无走势评估；请查看下方行情日期和数据源状态。";
  $("todayLabel").textContent = `${today.market_date || "日期待更新"} · ${today.label || "最近可用交易日"}`;
  $("todayPhase").textContent = today.phase || "行情阶段未注明";
  $("todayFacts").innerHTML = [
    ["当日涨跌", fixed(today.change_pct, "%", true)], ["最新 / 收盘 HKD", fixed(today.close)],
    ["开盘 HKD", fixed(today.open)], ["日内高 / 低 HKD", `${fixed(today.high)} / ${fixed(today.low)}`],
    ["前收盘 HKD", fixed(today.previous_close)], ["成交量（股）", numeric(today.volume) ? Number(today.volume).toLocaleString("zh-CN") : "—"],
    ["相对20日均量", fixed(today.volume_ratio, "×")],
    ["近5日：小米 / 恒科", `${fixed(today.return_5d_pct, "%", true)} / ${fixed(today.hstech_return_5d_pct, "%", true)}`],
  ].map(([label, value]) => statHtml(label, value)).join("");
  $("horizonCards").innerHTML = (outlook.horizons || []).map((item) => `<article class="horizon-card"><h3>${escapeHtml(item.label)}</h3><p>${escapeHtml(item.assessment)}</p><div><span>向上验证</span>${escapeHtml(item.upside_trigger || "尚无明确条件")}</div><div><span>向下风险</span>${escapeHtml(item.downside_trigger || "尚无明确条件")}</div></article>`).join("") || '<p class="panel-note">分期限展望尚未生成。</p>';
  $("outlookLimitations").innerHTML = (outlook.limitations || []).map((item) => `<p>${escapeHtml(item)}</p>`).join("");
  $("outlookLimitations").hidden = !(outlook.limitations || []).length;
  $("scenarioList").innerHTML = (outlook.scenarios || []).map((item) => `<article class="scenario-item"><h3>${escapeHtml(item.name)}</h3><p><span>触发条件</span>${escapeHtml(item.condition)}</p><p><span>可能影响</span>${escapeHtml(item.implication)}</p></article>`).join("") || '<p class="panel-note">暂无可验证的情景假设。</p>';
  $("technicalFacts").innerHTML = [
    ["20日均线 HKD", fixed(tech.sma20)], ["50日均线 HKD", fixed(tech.sma50)], ["200日均线 HKD", fixed(tech.sma200)],
    ["RSI（14日）", fixed(tech.rsi14)], ["ATR（14日）HKD", fixed(tech.atr14)],
    ["20日支撑 / 阻力 HKD", `${fixed(tech.support20)} / ${fixed(tech.resistance20)}`],
    ["60日支撑 / 阻力 HKD", `${fixed(tech.support60)} / ${fixed(tech.resistance60)}`],
  ].map(([label, value]) => `<div class="fact"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`).join("");
}

function alignedHistory(snapshot, sessions) {
  const clean = (rows) => {
    const byDate = new Map();
    for (const row of rows || []) {
      if (/^\d{4}-\d{2}-\d{2}$/.test(row.date || "") && numeric(row.close) && Number(row.close) > 0) byDate.set(row.date, Number(row.close));
    }
    return byDate;
  };
  const xiaomi = clean(snapshot.market_history?.xiaomi);
  const hstech = clean(snapshot.market_history?.hstech);
  const rows = [...xiaomi.entries()].filter(([date]) => hstech.has(date)).sort(([a], [b]) => a.localeCompare(b)).slice(-(sessions + 1)).map(([date, close]) => ({ date, xiaomi: close, hstech: hstech.get(date) }));
  if (!rows.length) return [];
  const base = rows[0];
  return rows.map((row) => ({ ...row, xiaomiIndex: row.xiaomi / base.xiaomi * 100, hstechIndex: row.hstech / base.hstech * 100 }));
}

function renderHistory(snapshot) {
  const rows = alignedHistory(snapshot, historySessions);
  const isProxy = snapshot.investment_model?.cycle?.is_proxy === true;
  const benchmark = isProxy ? "恒科 ETF 代理（3033.HK）" : "恒生科技指数";
  $("benchmarkLegend").textContent = benchmark;
  $("benchmarkTableHeading").textContent = isProxy ? "恒科 ETF 收盘 HKD" : "恒科收盘 点";
  $("chartReadout").textContent = "";
  const sources = (snapshot.source_statuses || []).filter((source) => ["yahoo_chart:1810.HK", "hstech_benchmark"].includes(source.name) && safeUrl(source.source_url));
  $("historySources").innerHTML = sources.length ? sources.map((source) => `<a href="${escapeHtml(safeUrl(source.source_url))}" target="_blank" rel="noreferrer">${escapeHtml(source.name)}</a> · ${escapeHtml(source.status || "状态未注明")}`).join("；") : "行情来自当前快照的历史序列；具体来源请参见页面的数据源状态。";
  $("historyRows").innerHTML = rows.map((row) => `<tr><td>${escapeHtml(row.date)}</td><td>${fixed(row.xiaomi)}</td><td>${fixed(row.hstech)}</td><td>${fixed(row.xiaomiIndex)}</td><td>${fixed(row.hstechIndex)}</td></tr>`).join("");
  if (rows.length < 2) {
    $("historyChart").innerHTML = '<p class="empty-chart">缺少至少两个共同交易日的历史行情，暂不绘制比较曲线。</p>';
    $("chartRange").textContent = "共同历史不足";
    $("chartReturns").innerHTML = "";
    $("historyDefinition").textContent = "本图仅使用小米与恒科均有观测的共同交易日；缺失行情不补零、不前向填充。";
    return;
  }
  const first = rows[0], last = rows[rows.length - 1];
  const periods = rows.length - 1;
  const xr = last.xiaomiIndex - 100, hr = last.hstechIndex - 100;
  $("chartRange").textContent = `${first.date} → ${last.date} · 基准 100${periods < historySessions ? ` · 仅覆盖 ${periods} 个交易日区间` : ""}`;
  $("chartReturns").innerHTML = [ ["本窗口小米价格收益", fixed(xr, "%", true)], ["本窗口恒科价格收益", fixed(hr, "%", true)], ["小米 − 恒科", fixed(xr - hr, " 个百分点", true)] ].map(([label, value]) => statHtml(label, value)).join("");
  $("historyDefinition").textContent = `基准值 = 当日收盘 ÷ ${first.date} 收盘 × 100。窗口含基准日及其后的 ${periods} 个共同交易日区间，收益均使用相同首尾日期；为价格变化比较，不含分红再投资。横轴按共同交易日等距排列。${isProxy ? "恒科采用 ETF 代理，包含跟踪偏差与费用影响。" : "恒科为指数点位，不是港元报价。"}`;
  const W = 1120, H = 320, pad = { left: 52, right: 24, top: 20, bottom: 40 };
  const values = rows.flatMap((row) => [row.xiaomiIndex, row.hstechIndex]);
  const lo = Math.min(100, ...values), hi = Math.max(100, ...values);
  const margin = Math.max((hi - lo) * .12, 1);
  const min = lo - margin, max = hi + margin;
  const x = (i) => pad.left + i / (rows.length - 1) * (W - pad.left - pad.right);
  const y = (value) => H - pad.bottom - (value - min) / (max - min) * (H - pad.top - pad.bottom);
  const path = (key) => rows.map((row, i) => `${i ? "L" : "M"}${x(i).toFixed(2)},${y(row[key]).toFixed(2)}`).join(" ");
  const grid = Array.from({ length: 5 }, (_, i) => min + (max - min) * i / 4).map((tick) => `<line x1="${pad.left}" x2="${W - pad.right}" y1="${y(tick)}" y2="${y(tick)}" class="chart-gridline"/><text x="${pad.left - 10}" y="${y(tick) + 4}" text-anchor="end">${fixed(tick)}</text>`).join("");
  const dateTicks = [...new Set([0, Math.floor((rows.length - 1) / 2), rows.length - 1])].map((i) => `<text x="${x(i)}" y="${H - 12}" text-anchor="${i === 0 ? "start" : i === rows.length - 1 ? "end" : "middle"}">${rows[i].date}</text>`).join("");
  $("historyChart").innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-labelledby="historyChartTitle historyChartDesc"><title id="historyChartTitle">小米与${escapeHtml(benchmark)}的价格走势</title><desc id="historyChartDesc">${escapeHtml(first.date)}至${escapeHtml(last.date)}，起点为100。小米收益${fixed(xr)}%，恒科收益${fixed(hr)}%。完整数值见下方数据表。</desc>${grid}<line x1="${pad.left}" x2="${W - pad.right}" y1="${y(100)}" y2="${y(100)}" class="chart-baseline"/><path d="${path("xiaomiIndex")}" class="chart-line chart-xiaomi"/><path d="${path("hstechIndex")}" class="chart-line chart-hstech"/>${dateTicks}<line id="chartCursor" x1="${x(rows.length - 1)}" x2="${x(rows.length - 1)}" y1="${pad.top}" y2="${H - pad.bottom}" class="chart-cursor"/><circle id="chartXiaomiPoint" r="4" cx="${x(rows.length - 1)}" cy="${y(last.xiaomiIndex)}" fill="#e06b20"/><circle id="chartHstechPoint" r="4" cx="${x(rows.length - 1)}" cy="${y(last.hstechIndex)}" fill="#2859c5"/><rect id="chartHitArea" x="${pad.left}" y="${pad.top}" width="${W - pad.left - pad.right}" height="${H - pad.top - pad.bottom}" fill="transparent"/></svg><label class="chart-scrubber-label" for="chartScrubber">查看交易日</label><input id="chartScrubber" class="chart-scrubber" type="range" min="0" max="${rows.length - 1}" value="${rows.length - 1}" aria-label="选择交易日查看两条序列数值"/>`;
  const showRow = (index) => {
    const i = Math.max(0, Math.min(rows.length - 1, index));
    const row = rows[i];
    $("chartReadout").textContent = `${row.date} · 小米 ${fixed(row.xiaomiIndex)}（HK$${fixed(row.xiaomi)}） · ${benchmark} ${fixed(row.hstechIndex)}（${fixed(row.hstech)} ${isProxy ? "HKD" : "点"}）`;
    $("chartScrubber").value = i;
    $("chartScrubber").setAttribute("aria-valuetext", $("chartReadout").textContent);
    $("chartCursor").setAttribute("x1", x(i)); $("chartCursor").setAttribute("x2", x(i));
    $("chartXiaomiPoint").setAttribute("cx", x(i)); $("chartXiaomiPoint").setAttribute("cy", y(row.xiaomiIndex));
    $("chartHstechPoint").setAttribute("cx", x(i)); $("chartHstechPoint").setAttribute("cy", y(row.hstechIndex));
  };
  $("chartScrubber").addEventListener("input", (event) => showRow(Number(event.target.value)));
  $("chartHitArea").addEventListener("pointermove", (event) => {
    const bounds = event.target.getBoundingClientRect();
    showRow(Math.round((event.clientX - bounds.left) / bounds.width * (rows.length - 1)));
  });
  showRow(rows.length - 1);
}

function renderCycle(cycle) {
  const phase = cycle.phase || "数据不足";
  $("cycleState").innerHTML = `<strong>${escapeHtml(phase)}</strong><span>周期分 ${escapeHtml(fmt(cycle.score))}</span>`;
  const facts = [
    ["小米相对恒科 20日", fmt(cycle.xiaomi_relative_20d_pct, " 个百分点")],
    ["小米相对恒科 60日", fmt(cycle.xiaomi_relative_60d_pct, " 个百分点")],
    ["60日 Beta", fmt(cycle.beta_60d)],
    ["60日相关", fmt(cycle.correlation_60d)],
    ["恒科20日", fmt(cycle.hstech_return_20d_pct, "%")],
    ["对齐交易日", fmt(cycle.aligned_days)],
  ];
  $("cycleFacts").innerHTML = facts
    .map(([label, value]) => `<div class="fact"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`)
    .join("");
}

function renderValuation(valuation, config) {
  const labels = { bear: "谨慎", base: "基准", bull: "乐观" };
  const available = valuation.available !== false && Object.keys(valuation.scenarios || {}).length > 0;
  $("valuationRows").innerHTML = available ? ["bear", "base", "bull"]
    .map((key) => {
      const row = valuation.scenarios?.[key] || {};
      return `<tr><td>${labels[key]}</td><td>${escapeHtml(fmt(row.per_share_hkd))}</td><td>${escapeHtml(fmt(row.vs_current_price_pct, "%"))}</td><td>${escapeHtml(fmt(row.equity_value_rmb_billion))}</td></tr>`;
    })
    .join("") : '<tr><td colspan="4" class="valuation-unavailable">必要输入不足，估值情景暂停计算</td></tr>';
  $("valuationNote").textContent = available ? `季度收入年化 SOTP · 1 RMB=${fmt(valuation.fx_hkd_per_rmb)} HKD${valuation.fx_is_fallback ? "（备用汇率）" : ""} · 当前价 ${fmt(valuation.current_price_hkd)} HKD。各情景无概率含义。` : "缺失值保留为未知。当前配置仍可检查，但不据此给出每股估值。";
  $("valuationWarnings").innerHTML = available ? "" : (valuation.warnings || []).map((warning) => `<p>${escapeHtml(warning)}</p>`).join("");
  $("valuationWarnings").hidden = available || !(valuation.warnings || []).length;
  const assumptions = config.valuation || {};
  const segmentLabels = { smartphones: "手机", iot_lifestyle: "IoT与生活消费", internet_services: "互联网服务", smart_ev: "智能汽车", ai_other: "AI等其他业务" };
  const scenarioConfig = assumptions.scenarios || {};
  const keys = [...new Set(Object.values(scenarioConfig).flatMap((item) => Object.keys(item.multiples || {})))];
  const multiples = keys.length ? `<div class="valuation-table-wrap"><table class="valuation-table"><thead><tr><th>收入倍数 / 资产保留比例</th><th>谨慎</th><th>基准</th><th>乐观</th></tr></thead><tbody>${keys.map((key) => `<tr><td>${escapeHtml(segmentLabels[key] || key)}</td>${["bear", "base", "bull"].map((scenario) => `<td>${fixed(scenarioConfig[scenario]?.multiples?.[key], "×")}</td>`).join("")}</tr>`).join("")}<tr><td>金融资源保留比例</td>${["bear", "base", "bull"].map((scenario) => `<td>${numeric(scenarioConfig[scenario]?.capital_resource_haircut) ? fixed(scenarioConfig[scenario].capital_resource_haircut * 100, "%") : "—"}</td>`).join("")}</tr></tbody></table></div>` : '<p class="panel-note">尚未配置可检查的情景倍数。</p>';
  const reconciliation = valuation.revenue_reconciliation || {};
  const reconciliationLabels = { group_quarter_revenue_rmb_billion: "集团季度收入", modeled_quarter_revenue_rmb_billion: "已建模季度收入", unmodeled_core_quarter_revenue_rmb_billion: "核心业务未分配季度收入", unmodeled_group_quarter_revenue_rmb_billion: "集团季度收入对账剩余" };
  const reconciliationRows = Object.entries(reconciliationLabels).filter(([key]) => numeric(reconciliation[key])).map(([key, label]) => `<div class="fact"><span>${label}（RMB bn）</span><strong>${fixed(reconciliation[key])}</strong></div>`).join("");
  const warningTranslations = {
    "This is a sensitivity framework, not a target price.": "本表为敏感度分析，各情景不构成目标价。",
    "Quarterly annualization ignores seasonality.": "单季度年化忽略季节性。",
    "AI and other initiatives revenue is bundled and must not be treated as pure cloud or model revenue.": "AI等相关业务收入合并披露，不能当作纯云或独立模型收入。",
    "Cash resources include deposits and financial investments; scenario haircuts are deliberately explicit.": "金融资源包括存款及金融投资；资产保留比例为情景假设。",
  };
  $("valuationAssumptions").innerHTML = `<p class="panel-note">收入乘以对应情景倍数，加上调整后金融资源并扣除借款，再按汇率及稀释股数折算每股价值。倍数与金融资源保留比例均为模型假设。</p>${multiples}<div class="facts facts-grid">${numeric(valuation.diluted_shares_billion) ? `<div class="fact"><span>稀释股数（十亿股）</span><strong>${escapeHtml(valuation.diluted_shares_billion)}</strong></div>` : ""}${reconciliationRows}</div>${valuation.capital_bridge_method ? `<p class="panel-note">${escapeHtml(valuation.capital_bridge_method)}</p>` : ""}${reconciliation.unmodeled_valuation_policy ? `<p class="panel-note">${escapeHtml(reconciliation.unmodeled_valuation_policy)}</p>` : ""}<div class="assumption-warnings">${(valuation.warnings || []).map((warning) => `<p>${escapeHtml(warningTranslations[warning] || warning)}</p>`).join("")}</div>`;
}

function quoteHtml(name, symbol, metrics) {
  const latestOnly = metrics.history_available === false;
  const historyLabel = latestOnly ? "仅最新价" : `${fmt(metrics.bars)} 根K线`;
  const pillClass = latestOnly ? "pill pill-warning" : "pill";
  const sessionLabel = metrics.quote_session === "regular_closed" ? ` · 常规收盘${symbol === "TSLA" ? "（美东）" : ""}` : "";
  const quoteTime = metrics.quote_time_text || metrics.quote_time || "";
  return `
    <div class="quote-top">
      <div>
        <p class="quote-name">${escapeHtml(name)} <span>${escapeHtml(symbol)}</span></p>
        <p class="quote-price">${escapeHtml(fmt(metrics.last_close))} ${escapeHtml(metrics.currency || "")}</p>
        <p class="quote-date"${quoteTime ? ` title="${escapeHtml(quoteTime)}"` : ""}>${escapeHtml(metrics.last_date || "-")}${escapeHtml(sessionLabel)}</p>
      </div>
      <span class="${pillClass}">${escapeHtml(historyLabel)}</span>
    </div>
    <div class="quote-stats">
      ${statHtml("52周高点回撤", fmt(metrics.drawdown_from_52w_high_pct, "%"))}
      ${statHtml("52周低点距离", fmt(metrics.distance_from_52w_low_pct, "%"))}
      ${statHtml("50日均线", fmt(metrics.sma50))}
      ${statHtml("200日均线", fmt(metrics.sma200))}
    </div>
  `;
}

function statHtml(label, value) {
  return `<div class="stat"><small>${escapeHtml(label)}</small><strong>${escapeHtml(value)}</strong></div>`;
}

function renderAShares(stocks) {
  $("aSharePanel").hidden = !stocks.length;
  $("aShareCards").innerHTML =
    stocks
      .map((stock) => {
        const badgeClass = stock.risk_level === "防守优先" ? "watch-badge defensive" : stock.risk_level?.includes("风险") ? "watch-badge risk" : "watch-badge";
        const tags = (stock.theme_tags || []).map((tag) => `<span class="tag">${escapeHtml(tag)}</span>`).join("");
        return `
          <article class="a-share-card">
            <div class="a-share-head">
              <div>
                <p class="a-share-name">${escapeHtml(stock.name || "-")} <span>${escapeHtml(stock.code || "")}</span></p>
                <p class="a-share-role">${escapeHtml(stock.role || "-")}</p>
              </div>
              <div class="a-share-price">
                <strong>${escapeHtml(fmt(stock.latest_price))}</strong>
                <span>${escapeHtml(fmt(stock.change_pct, "%"))}</span>
              </div>
            </div>
            <div class="a-share-stats">
              ${statHtml("观察分", fmt(stock.watch_score))}
              ${statHtml("120日回撤", fmt(stock.drawdown_from_120d_high_pct, "%"))}
              ${statHtml("20日收益", fmt(stock.return_20d_pct, "%"))}
              ${statHtml("成本盈亏", fmt(stock.position_pnl_pct, "%"))}
              ${statHtml("50日均线", fmt(stock.sma50))}
              ${statHtml("120日均线", fmt(stock.sma120))}
              ${statHtml("120日高点", fmt(stock.high_120d))}
              ${statHtml("量比20日", fmt(stock.volume_ratio_20d))}
            </div>
            <div class="a-share-tags">
              <span class="${badgeClass}">${escapeHtml(stock.risk_level || "-")}</span>
              ${tags}
            </div>
          </article>
        `;
      })
      .join("") || `<div class="news-item">尚未配置 A 股观察标的。</div>`;
}

function renderModules(modules) {
  $("moduleList").innerHTML = scoreOrder
    .map((key) => {
      const module = modules[key] || {};
      const available = numeric(module.score) && module.available !== false;
      const notes = module.available === false ? `${module.notes?.[0] || "字段不足，暂停评分"}${module.missing_fields?.length ? ` · 缺少 ${module.missing_fields.length} 项必要字段` : ""}` : (module.notes || []).slice(0, 3).join(" · ") || "-";
      return `
        <article class="module-item">
          <div class="module-title">
            <strong>${escapeHtml(moduleLabels[key] || key)}</strong>
            <span>${available ? escapeHtml(fmt(module.score)) : "未评分"}</span>
          </div>
          <div class="module-bar" ${available ? "" : "hidden"}><i style="width:${scoreWidth(module.score)}"></i></div>
          <p class="module-notes">${escapeHtml(notes)}</p>
        </article>
      `;
    })
    .join("");
}

function renderModuleCanvas(modules) {
  const canvas = $("moduleCanvas");
  const ctx = canvas.getContext("2d");
  const width = canvas.width;
  const height = canvas.height;
  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = "#fbfcfe";
  ctx.fillRect(0, 0, width, height);
  const left = 150;
  const top = 18;
  const rowHeight = 24;
  const barWidth = width - left - 28;
  ctx.font = "12px system-ui, sans-serif";
  scoreOrder.forEach((key, index) => {
    const module = modules[key] || {};
    const available = numeric(module.score) && module.available !== false;
    const score = available ? Math.max(0, Math.min(100, Number(module.score))) : null;
    const y = top + index * rowHeight;
    ctx.fillStyle = "#607080";
    ctx.fillText(moduleLabels[key] || key, 12, y + 14);
    ctx.fillStyle = "#e7ecf1";
    roundRect(ctx, left, y + 4, barWidth, 10, 5);
    ctx.fill();
    if (available) {
      ctx.fillStyle = key === "risk" ? "#b36b00" : score >= 70 ? "#177f78" : "#2859c5";
      roundRect(ctx, left, y + 4, (barWidth * score) / 100, 10, 5);
      ctx.fill();
    }
    ctx.fillStyle = "#17202a";
    ctx.fillText(available ? String(module.score) : "未评分", left + barWidth - 40, y + 14);
  });
}

function roundRect(ctx, x, y, width, height, radius) {
  const r = Math.min(radius, width / 2, height / 2);
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + width, y, x + width, y + height, r);
  ctx.arcTo(x + width, y + height, x, y + height, r);
  ctx.arcTo(x, y + height, x, y, r);
  ctx.arcTo(x, y, x + width, y, r);
  ctx.closePath();
}

function renderFinancial(financial) {
  const facts = [
    ["快照期", `${financial.period || "-"} · ${financial.as_of || "-"}`],
    ["集团收入", `RMB ${fmt(financial.group_revenue_rmb_billion)}bn · YoY ${fmt(financial.group_revenue_yoy_pct, "%")}`],
    ["手机", `RMB ${fmt(financial.smartphone_revenue_rmb_billion)}bn · 出货 ${fmt(financial.smartphone_shipments_million)}m`],
    ["手机 ASP / 毛利", `RMB ${fmt(financial.smartphone_asp_rmb)} · ${fmt(financial.smartphone_gross_margin_pct, "%")}`],
    ["IoT / 连接设备", `RMB ${fmt(financial.iot_lifestyle_revenue_rmb_billion)}bn · ${fmt(financial.aiot_connected_devices_million)}m`],
    ["互联网服务毛利", fmt(financial.internet_services_gross_margin_pct, "%")],
    ["EV/AI/新业务收入", `RMB ${fmt(financial.smart_ev_ai_new_initiatives_revenue_rmb_billion)}bn`],
    ["EV交付", numeric(financial.smart_ev_deliveries) ? `${Number(financial.smart_ev_deliveries).toLocaleString("zh-CN")} 辆` : "—"],
    ["EV/AI分部毛利率", fmt(financial.smart_ev_ai_new_initiatives_gross_margin_pct, "%")],
    ["新业务经营亏损", `RMB ${fmt(financial.smart_ev_ai_new_initiatives_operating_loss_rmb_billion)}bn`],
    ["研发 / 同比", `RMB ${fmt(financial.rd_expense_rmb_billion)}bn · ${fmt(financial.rd_expense_yoy_pct, "%")}`],
    ["MiMo用量（7/20–26）", `${fmt(financial.mimo_v25_weekly_tokens_trillion)}T tokens`],
  ];
  $("financialFacts").innerHTML = facts
    .map(([label, value]) => `<div class="fact"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`)
    .join("");
}

function renderNarrative(items) {
  $("narrativeChain").innerHTML =
    items
      .map(
        (item) => `
          <article class="narrative-card">
            <div class="narrative-head"><strong>${escapeHtml(item.layer || "-")}</strong><span>${numeric(item.evidence_level) && item.available !== false ? `证据级 ${escapeHtml(fmt(item.evidence_level))}/5` : "暂未分级"}</span></div>
            <p class="narrative-status">${escapeHtml(item.status || "-")}</p>
            <p>${escapeHtml(String(item.kpi || "-").replace("MiMo 周使用量", "MiMo用量（7/20–26）").replace("工厂任务成功率最高", "特定双侧上料任务成功率"))}</p>
            <small>下一道闸门：${escapeHtml(item.next_proof || "-")}</small>
          </article>`
      )
      .join("") || `<div class="news-item">尚无叙事证据链。</div>`;
}

function renderV3(v3) {
  $("v3Score").textContent = `${fmt(v3.score)}/100 · ${fmt(v3.met_count)}/${fmt(v3.total_count)}`;
  $("v3Status").textContent = `截至 ${fmt(v3.as_of)}：${v3.official_status_cn || "-"}`;
  $("v3Milestones").innerHTML =
    (v3.milestones || [])
      .map(
        (item) => `
          <article class="milestone ${item.met ? "is-met" : "is-pending"}">
            <span>${item.met ? "已验证" : "待验证"}</span>
            <div><strong>${escapeHtml(item.label || "-")}</strong><p>${escapeHtml(item.evidence || "-")}</p></div>
          </article>`
      )
      .join("") || `<div class="news-item">尚无 V3 里程碑。</div>`;
}

function renderAlerts(alerts) {
  $("alertList").innerHTML =
    alerts
      .map(
        (item) => `
          <article class="monitor-alert alert-${escapeHtml(item.level || "watch")}">
            <span>${escapeHtml(item.level || "watch")}</span>
            <strong>${escapeHtml(item.title || "-")}</strong>
            <p>${escapeHtml(item.detail || "-")}</p>
          </article>`
      )
      .join("") || `<div class="news-item">当前没有触发信号。</div>`;
}

function renderRepos(repos) {
  $("repoList").innerHTML = repos
    .map((repo) => {
      const payload = repo.payload || {};
      return `
        <article class="repo">
          <span>${escapeHtml(payload.pushed_at || "-")}</span>
          <strong><a href="${escapeHtml(payload.html_url || "#")}" target="_blank" rel="noreferrer">${escapeHtml(payload.full_name || "-")}</a></strong>
          <span>${escapeHtml(fmt(payload.stargazers_count))} Stars · ${escapeHtml(fmt(payload.forks_count))} Forks</span>
        </article>
      `;
    })
    .join("");
}

function renderNews(news) {
  const filtered = news.filter((item) => matchesNewsFilter(item, currentNewsFilter)).slice(0, 14);
  $("newsList").innerHTML =
    filtered
      .map((item) => {
        const tags = flattenTags(item.tags || {});
        return `
          <article class="news-item">
            <a href="${escapeHtml(item.link || "#")}" target="_blank" rel="noreferrer">${escapeHtml(item.title || "-")}</a>
            <div class="news-meta">
              <span>${escapeHtml(item.source || "-")}</span>
              <span>${escapeHtml(item.published_at || "-")}</span>
              ${tags.map((tag) => `<span class="tag">${escapeHtml(tag)}</span>`).join("")}
            </div>
          </article>
        `;
      })
      .join("") || `<div class="news-item">当前筛选没有匹配信号。</div>`;
}

function matchesNewsFilter(item, filter) {
  if (filter === "all") return true;
  const tags = item.tags || {};
  if (filter === "xiaomi") return Boolean(tags.xiaomi_capability?.length);
  if (filter === "tesla") return Boolean(tags.tesla_success?.length);
  if (filter === "flow") return Boolean(tags.technology_flow?.length);
  if (filter === "risk") return Boolean(tags.risk?.length);
  return true;
}

function flattenTags(tags) {
  return Object.entries(tags)
    .filter(([, values]) => Array.isArray(values) && values.length)
    .flatMap(([key, values]) => values.slice(0, 2).map((value) => `${labelForTag(key)}:${value}`))
    .slice(0, 5);
}

function labelForTag(key) {
  return {
    xiaomi_capability: "小米",
    tesla_success: "特斯拉",
    technology_flow: "扩散",
    risk: "风险",
  }[key] || key;
}

function renderSources(sources, counts, snapshot = currentSnapshot) {
  if (!Object.keys(counts).length) {
    counts = sources.reduce((acc, item) => { acc[item.status] = (acc[item.status] || 0) + 1; return acc; }, {});
  }
  const okCount = (counts.ok || 0) + (counts.ok_fallback || 0) + (counts.ok_cached || 0) + (counts.ok_proxy || 0) + (counts.ok_partial || 0);
  const latestCount = counts.ok_latest_only || 0;
  const coreMissingCount = counts.missing || 0;
  const optionalMissingCount = counts.optional_missing || 0;
  const model = snapshot?.investment_model || {};
  const coverage = Object.hasOwn(model, "confidence") ? model.confidence : snapshot?.scores?.confidence;
  const retrospectiveNote = snapshot?.report_kind === "retrospective_close_review"
    ? `非行情来源沿用截点前归档；以下状态属于各自采集时间，不代表本轮全部在线。数据覆盖分${numeric(coverage) ? ` ${fmt(coverage)}` : ""}仅表示回溯输入可用性。`
    : "";
  $("sourceSummary").innerHTML = `
    ${retrospectiveNote ? `<p class="source-retrospective-note" role="note">${escapeHtml(retrospectiveNote)}</p>` : ""}
    <div class="source-count"><strong>${okCount}</strong><small>完整/常规</small></div>
    <div class="source-count"><strong>${latestCount}</strong><small>最新价兜底</small></div>
    <div class="source-count ${coreMissingCount ? "source-alert" : ""}"><strong>${coreMissingCount}</strong><small>核心缺口</small></div>
    <div class="source-count ${optionalMissingCount ? "source-muted" : ""}"><strong>${optionalMissingCount}</strong><small>可选缺口</small></div>
  `;
  $("sourceList").innerHTML = sources
    .map((source) => {
      const status = source.status || "unknown";
      const statusClass = status === "missing" ? "bad" : status.includes("missing") || status.includes("latest") || status.includes("proxy") ? "warn" : "ok";
      const url = safeUrl(source.source_url);
      return `
        <article class="source">
          <span class="${statusClass}">${escapeHtml(source.status || "-")}</span>
          <strong>${url ? `<a href="${escapeHtml(url)}" target="_blank" rel="noreferrer">${escapeHtml(source.name || "-")}</a>` : escapeHtml(source.name || "-")}</strong>
          <span>${escapeHtml(source.fetched_at || "-")}</span>
          ${typeof source.note === "string" && source.note.trim() ? `<p class="panel-note">${escapeHtml(source.note)}</p>` : ""}
        </article>
      `;
    })
    .join("");
}

async function refreshData() {
  const button = $("refreshButton");
  const started = Date.now();
  button.disabled = true;
  button.textContent = "刷新中 0s";
  setRefreshStatus("正在刷新：拉取行情、新闻、机器人仓库和观察池");
  showToast("正在刷新数据，可能需要 1-2 分钟");
  window.clearInterval(refreshTimer);
  refreshTimer = window.setInterval(() => {
    const elapsed = Math.round((Date.now() - started) / 1000);
    button.textContent = `刷新中 ${elapsed}s`;
    setRefreshStatus(`刷新中 ${elapsed}s：外部数据源响应较慢时会多等一会儿`);
  }, 1000);
  try {
    const response = await fetch("/api/refresh", { method: "POST" });
    const result = await response.json();
    if (result.status === "busy") {
      setRefreshStatus("已有刷新任务正在进行，继续跟踪进度");
      showToast("已连接到正在运行的刷新任务");
    }
    const state = result.refresh_state || {};
    await pollRefresh(state.job_id, started);
  } catch (error) {
    setRefreshStatus("刷新失败，已保留当前快照");
    showToast("刷新失败，保留当前快照");
  } finally {
    window.clearInterval(refreshTimer);
    button.disabled = false;
    button.textContent = "刷新数据";
  }
}

async function pollRefresh(jobId, startedAt = Date.now()) {
  for (;;) {
    const elapsed = Math.round((Date.now() - startedAt) / 1000);
    const response = await fetch("/api/refresh-status", { cache: "no-store" });
    if (!response.ok) throw new Error("refresh status unavailable");
    const payload = await response.json();
    const state = payload.refresh_state || {};
    if (state.status === "running" || state.status === "idle") {
      setRefreshStatus(`刷新中 ${elapsed}s：${state.message || "正在更新数据"}`);
      await new Promise((resolve) => window.setTimeout(resolve, 2000));
      continue;
    }
    if (payload.snapshot) {
      currentSnapshot = payload.snapshot;
      render(payload);
    }
    const duration = state.duration_seconds ?? elapsed;
    if (state.status === "failed") {
      const message = "刷新失败，已保留上一份快照";
      setRefreshStatus(`${message}，耗时 ${duration}s`);
      showToast(message);
      return;
    }
    const summary = state.summary || {};
    const coreMissing = summary.missing || [];
    const optionalMissing = summary.optional_missing || [];
    let message = "刷新完成，数据源正常";
    if (coreMissing.length) {
      message = `刷新完成，但核心数据缺口 ${coreMissing.length} 项`;
    } else if (optionalMissing.length) {
      message = `核心数据已更新；可选缺口 ${optionalMissing.length} 项`;
    }
    setRefreshStatus(`${message}，耗时 ${duration}s`);
    showToast(message);
    return;
  }
}

$("refreshButton").addEventListener("click", refreshData);
$("scoreHistoryControls").addEventListener("change", (event) => {
  const key = { scoreHistoryRange: "range", scoreHistoryBasis: "basis", scoreHistoryFrequency: "frequency" }[event.target.id];
  if (!key || !currentSnapshot) return;
  scoreHistoryFilters[key] = event.target.value;
  scoreHistorySelectedId = null;
  renderScoreHistory(currentSnapshot);
});
$("scoreHistorySelection").addEventListener("change", (event) => selectScoreHistoryRecord(event.target.value));
[$("scoreHistoryChart"), $("scoreHistoryRows")].forEach((container) => {
  container.addEventListener("click", (event) => {
    const point = event.target.closest("[data-score-select]");
    if (point) selectScoreHistoryRecord(point.dataset.scoreSelect);
  });
});
$("scoreHistoryChart").addEventListener("keydown", (event) => {
  if (event.key !== "Enter" && event.key !== " ") return;
  const point = event.target.closest("[data-score-select]");
  if (!point) return;
  event.preventDefault();
  selectScoreHistoryRecord(point.dataset.scoreSelect);
});
[["scoreHistoryPrevious", -1], ["scoreHistoryNext", 1]].forEach(([id, step]) => {
  $(id).addEventListener("click", () => {
    const rows = scoreHistoryView(currentSnapshot || {}).rows;
    const index = rows.findIndex((record) => record._id === scoreHistorySelectedId);
    if (rows[index + step]) selectScoreHistoryRecord(rows[index + step]._id);
  });
});
$("newsTabs").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-filter]");
  if (!button) return;
  currentNewsFilter = button.dataset.filter;
  $("newsTabs").querySelectorAll(".tab").forEach((tab) => tab.classList.remove("is-active"));
  button.classList.add("is-active");
  renderNews(currentSnapshot?.classified_news || []);
});

$("historyTabs").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-sessions]");
  if (!button || !currentSnapshot) return;
  historySessions = Number(button.dataset.sessions);
  $("historyTabs").querySelectorAll(".tab").forEach((tab) => {
    const active = tab === button;
    tab.classList.toggle("is-active", active);
    tab.setAttribute("aria-pressed", String(active));
  });
  renderHistory(currentSnapshot);
});

function restoreReportViewState(state) {
  if (!state || state.schema_version !== 1) return false;
  const choices = { range: ["30", "all"], basis: ["comparable", "all"], frequency: ["daily", "all"] };
  Object.entries(choices).forEach(([key, options]) => {
    if (options.includes(state.scoreHistoryFilters?.[key])) scoreHistoryFilters[key] = state.scoreHistoryFilters[key];
  });
  [["scoreHistoryRange", "range"], ["scoreHistoryBasis", "basis"], ["scoreHistoryFrequency", "frequency"]].forEach(([id, key]) => { $(id).value = scoreHistoryFilters[key]; });
  if ([20, 60, 120].includes(state.historySessions)) historySessions = state.historySessions;
  if (["all", "xiaomi", "tesla", "flow", "risk"].includes(state.currentNewsFilter)) currentNewsFilter = state.currentNewsFilter;
  scoreHistorySelectedId = typeof state.scoreHistorySelectedId === "string" ? state.scoreHistorySelectedId : null;
  if (currentSnapshot) {
    const referencePicker = $("referenceGroup");
    const reviewGroups = (currentSnapshot.reference_changes?.rows || []).map(row => row.group);
    if (referencePicker && [...reviewGroups, "key", "all"].includes(state.referenceGroup)) {
      referencePicker.value = state.referenceGroup;
      referencePicker.onchange?.();
    }
    renderScoreHistory(currentSnapshot);
    renderHistory(currentSnapshot);
    renderNews(currentSnapshot.classified_news || []);
    $("historyTabs").querySelectorAll(".tab").forEach((tab) => { const active = Number(tab.dataset.sessions) === historySessions; tab.classList.toggle("is-active", active); tab.setAttribute("aria-pressed", String(active)); });
    $("newsTabs").querySelectorAll(".tab").forEach((tab) => tab.classList.toggle("is-active", tab.dataset.filter === currentNewsFilter));
    window.XiaomiComparison?.restoreSelection(state.comparisonSelection);
  }
  return true;
}

window.XiaomiReportShare = {
  getSnapshot: () => currentSnapshot,
  getPayload: () => ({ snapshot: currentSnapshot }),
  getViewState: () => ({ schema_version: 1, scoreHistoryFilters: { ...scoreHistoryFilters }, historySessions, currentNewsFilter, scoreHistorySelectedId, ...($("referenceGroup")?.value ? {referenceGroup: $("referenceGroup").value} : {}), comparisonSelection: window.XiaomiComparison?.getSelection() || null }),
  restoreViewState: restoreReportViewState,
  applyViewState: restoreReportViewState,
};

loadDashboard()
  .then(async () => {
    if (staticMode) return;
    const stateResponse = await fetch("/api/refresh-status", { cache: "no-store" });
    const statePayload = await stateResponse.json();
    if (statePayload.refresh_state?.status === "running") {
      $("refreshButton").disabled = true;
      try {
        await pollRefresh(statePayload.refresh_state.job_id);
      } finally {
        $("refreshButton").disabled = false;
        $("refreshButton").textContent = "刷新数据";
      }
    }
  })
  .catch(() => {
    $("stance").textContent = "未找到最新监测结果";
    showToast("请先生成一次日报");
  });
