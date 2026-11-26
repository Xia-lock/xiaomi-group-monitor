// Run with: node --test tests/test_score_history_frontend.js
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../web/app.js"), "utf8");
const withoutAutoLoad = source.slice(0, source.lastIndexOf("\nloadDashboard()"));

function runtime(payload) {
  const elements = new Map();
  const element = (id) => {
    if (!elements.has(id)) elements.set(id, {
      id, innerHTML: "", textContent: "", value: "", hidden: false, disabled: false,
      listeners: {}, attributes: {}, dataset: {}, style: {}, parentElement: {},
      classList: { toggle() {}, add() {}, remove() {} },
      addEventListener(type, fn) { this.listeners[type] = fn; },
      setAttribute(key, value) { this.attributes[key] = String(value); },
      querySelectorAll() { return []; },
    });
    return elements.get(id);
  };
  const context = vm.createContext({
    window: { XIAOMI_SNAPSHOT_PAYLOAD: payload, setTimeout, clearTimeout },
    document: { getElementById: element },
    Intl, Date, URL, console,
    fetch: async () => { throw new Error("Unexpected network request"); },
  });
  vm.runInContext(withoutAutoLoad, context);
  return {
    context, element,
    setSnapshot(snapshot) {
      context.testSnapshot = snapshot;
      vm.runInContext("currentSnapshot = testSnapshot; scoreHistorySelectedId = null;", context);
    },
  };
}

function row(id, time, extra = {}) {
  return { run_id: id, generated_at: time, model_version: "2.1.2", financial_period: "2026H1",
    scoring_basis: "v2 深度模型", comparable_group_id: "current", segment_id: "segment-current",
    long_thesis_score: 60, risk_score: 50, confidence: 65, provenance: "sqlite",
    pillars: { core_devices: { score: 70, available: true } }, ...extra };
}

const allFilters = { range: "all", basis: "all", frequency: "all" };
const history = (records) => ({ score_history: { schema_version: 1, records, notes: [], warnings: [] } });
const plain = (value) => JSON.parse(JSON.stringify(value));

test("only finite numeric 0–100 scores are displayed; missing never becomes zero", () => {
  const { context: c } = runtime();
  for (const value of [null, undefined, false, "0", "65", NaN, Infinity, -1, 101]) assert.equal(c.scoreHistoryValue(value), null);
  assert.equal(c.scoreHistoryValue(0), 0);
  assert.equal(c.scoreHistoryValue(100), 100);
  assert.equal(c.scoreHistoryScoreText(null), "未记录");
  assert.equal(c.scoreHistoryDelta(65, null), "无可比分差");
});

test("records sort by actual time and daily-last uses Beijing dates", () => {
  const { context: c } = runtime();
  const snapshot = history([
    row("c", "2026-10-10T17:00:00Z"), row("a", "2026-10-10T15:00:00Z"),
    row("b", "2026-10-10T16:00:00Z"), row("invalid", "not-a-time"),
  ]);
  const view = c.scoreHistoryView(snapshot, { ...allFilters, frequency: "daily" });
  assert.deepEqual(plain(view.rows.map((record) => record.run_id)), ["a", "c"]);
  assert.equal(view.queryCount, 3);
  assert.equal(view.invalidTimeCount, 1);
  assert.match(c.scoreHistoryTime(Date.parse("2026-10-10T17:00:00Z")), /2026\/10\/11/);
});

test("report timestamps use explicit Beijing time regardless of the reader timezone", () => {
  const { context: c } = runtime();
  assert.equal(c.formatDateTime("2026-10-10T16:49:32Z"), "2026/10/11 00:49:32（北京时间）");
  assert.equal(c.formatDateTime("2026-10-11T00:49:32+08:00"), "2026/10/11 00:49:32（北京时间）");
  assert.equal(c.formatDateTime("2026-10-11"), "2026-10-11");
});

test("review timestamp is Beijing time while date-only archives do not invent an hour", () => {
  const { context: c, element } = runtime();
  c.renderReviewedEvents({ reviewed_at: "2026-10-23T02:30:00Z" });
  assert.equal(element("reviewedAt").textContent, "审阅 2026/10/23 10:30:00（北京时间）");
  c.renderReviewedEvents({ reviewed_at: "2026-10-19" });
  assert.equal(element("reviewedAt").textContent, "审阅 2026-10-19");
});

test("retrospective source counts disclose archived collection status and dynamic coverage", () => {
  const { context: c, element } = runtime();
  const data = { report_kind: "retrospective_close_review", investment_model: { confidence: 77.25 }, scores: { confidence: 99 } };
  const sources = [{ name: "archive", status: "ok", fetched_at: "2026-10-18T16:10:00Z", note: "原采集状态 <非本轮重抓>" }];
  c.renderSources(sources, {}, data);
  assert.match(element("sourceSummary").innerHTML, /非行情来源沿用截点前归档/);
  assert.match(element("sourceSummary").innerHTML, /不代表本轮全部在线/);
  assert.match(element("sourceSummary").innerHTML, /数据覆盖分 77.25仅表示回溯输入可用性/);
  assert.doesNotMatch(element("sourceSummary").innerHTML, /82\.5|99/);
  assert.match(element("sourceList").innerHTML, /原采集状态 &lt;非本轮重抓&gt;/);
  c.renderSources(sources, {}, { report_kind: "retrospective_close_review", investment_model: { confidence: null }, scores: { confidence: 99 } });
  assert.match(element("sourceSummary").innerHTML, /数据覆盖分仅表示回溯输入可用性/);
  assert.doesNotMatch(element("sourceSummary").innerHTML, /99/);
  c.renderSources(sources, {}, {});
  assert.doesNotMatch(element("sourceSummary").innerHTML, /非行情来源沿用/);
});

test("delayed close review keeps the real query time and discloses its earlier assessment cutoff", () => {
  const { context: c, element } = runtime();
  const record = row("delayed", "2026-10-23T02:30:00Z", { run_date: "2026-10-23", assessment_as_of: "2026-10-20T16:10:00+08:00", report_kind: "retrospective_close_review" });
  const data = history([record]), view = c.scoreHistoryView(data);
  assert.equal(view.rows[0]._timestamp, Date.parse("2026-10-23T02:30:00Z"));
  assert.equal(c.retrospectiveAssessment({ generated_at: record.generated_at }), null);
  c.renderScoreHistory(data);
  assert.match(element("scoreHistoryDetail").innerHTML, /10\/20收盘复盘 · 10\/23补做，非当日实时判断/);
  assert.match(element("scoreHistoryDetail").innerHTML, /2026\/10\/20 16:10:00/);
  assert.match(element("scoreHistoryDetail").innerHTML, /实际查询\/生成 2026\/10\/23 10:30:00/);
  assert.match(element("scoreHistoryChart").innerHTML, /不回填为截点当天的判断/);
});

test("rolling window warns about earlier comparable queries without changing the default", () => {
  const { context: c, element } = runtime();
  const data = history([
    row("first", "2026-09-14T12:32:03Z"), row("second", "2026-09-17T10:30:11Z"),
    row("recent", "2026-10-11T00:00:00Z"), row("latest", "2026-10-19T00:00:00Z"),
  ]);
  const view = c.scoreHistoryView(data);
  assert.equal(view.rows.length, 2);
  assert.equal(view.rangeExcludedCount, 2);
  c.renderScoreHistory(data);
  assert.match(element("scoreHistoryScope").textContent, /另有 2 次更早可比查询/);
  assert.match(element("scoreHistoryScope").textContent, /最早 2026\/09\/14/);
  assert.match(element("scoreHistoryScope").textContent, /切换“全部时间”查看/);
  assert.equal(c.scoreHistoryView(data, { ...allFilters, basis: "comparable" }).rangeExcludedCount, 0);
});

test("default scope is latest comparable group within 30 days; unknown basis is not guessed", () => {
  const { context: c } = runtime();
  const snapshot = history([
    row("old", "2026-08-01T00:00:00Z"),
    row("other", "2026-10-09T00:00:00Z", { comparable_group_id: "old" }),
    row("current", "2026-10-11T00:00:00Z"),
  ]);
  assert.deepEqual(plain(c.scoreHistoryView(snapshot).rows.map((record) => record.run_id)), ["current"]);
  assert.equal(c.scoreHistoryView(snapshot, allFilters).rows.length, 3);
  const unknown = history([row("a", "2026-10-09T00:00:00Z", { comparable_group_id: null }), row("b", "2026-10-11T00:00:00Z", { comparable_group_id: null })]);
  assert.equal(c.scoreHistoryView(unknown).rows.length, 1);
});

test("missing scores and changed segments break lines without fabricating values", () => {
  const { context: c } = runtime();
  const rows = c.scoreHistoryView(history([
    row("a", "2026-10-01T00:00:00Z", { break_before: true }),
    row("b", "2026-10-02T00:00:00Z", { confidence: null }),
    row("c", "2026-10-03T00:00:00Z"),
    row("d", "2026-10-04T00:00:00Z", { segment_id: "returned-group", break_before: true }),
  ]), allFilters).rows;
  assert.deepEqual(plain(c.scoreHistorySegments(rows, "confidence").map((segment) => segment.map((record) => record.run_id))), [["a"], ["c"], ["d"]]);
  assert.equal(c.previousComparableScoreRecord(rows, 3), null);
  assert.equal(c.previousComparableScoreRecord(rows, 2).run_id, "b");
});

test("daily-last retains a hidden coverage measurement breakpoint but core/risk remain comparable", () => {
  const { context: c } = runtime();
  const snapshot = history([
    row("before", "2026-10-10T00:00:00Z"),
    row("fix-first", "2026-10-11T00:00:00Z", { model_version: "2.1.3", confidence: 82.5, metric_breaks: ["confidence"], measurement_change_notes: ["报价日期解析已修复"] }),
    row("fix-last", "2026-10-11T01:00:00Z", { model_version: "2.1.3", confidence: 82.5 }),
  ]);
  const rows = c.scoreHistoryView(snapshot, { ...allFilters, frequency: "daily" }).rows;
  assert.deepEqual(plain(rows.map((record) => record.run_id)), ["before", "fix-last"]);
  assert.deepEqual(plain(rows[1]._metricBreaks), ["confidence"]);
  assert.deepEqual(plain(rows[1]._measurementChangeNotes), ["报价日期解析已修复"]);
  assert.equal(c.scoreHistorySegments(rows, "confidence").length, 2);
  assert.equal(c.scoreHistorySegments(rows, "long_thesis_score").length, 1);
  assert.equal(c.scoreHistorySegments(rows, "risk_score").length, 1);
  assert.equal(c.scoreHistoryRecordDelta(rows[1], rows[0], "confidence"), "测量口径调整，暂不比较");
  assert.equal(c.scoreHistoryRecordDelta(rows[1], rows[0], "long_thesis_score"), "0.0 分");
});

test("metric segment identities independently prevent filtered measurements from reconnecting", () => {
  const { context: c } = runtime();
  const rows = c.scoreHistoryView(history([
    row("a", "2026-10-10T00:00:00Z", { metric_segment_ids: { confidence: "old" } }),
    row("b", "2026-10-11T00:00:00Z", { confidence: 82.5, measurement_revision: "hk-calendar2026", metric_segment_ids: { confidence: "new" } }),
  ]), allFilters).rows;
  assert.equal(c.scoreHistorySegments(rows, "confidence").length, 2);
  assert.equal(c.scoreHistoryRecordDelta(rows[1], rows[0], "confidence"), "测量口径调整，暂不比较");
});

test("version text changes alone do not disconnect equivalent scoring rules", () => {
  const { context: c } = runtime();
  const rows = c.scoreHistoryView(history([
    row("a", "2026-10-10T00:00:00Z", { model_version: "2.1.1" }),
    row("b", "2026-10-11T00:00:00Z", { version_changed: true, change_notes: ["仅事件更新"] }),
  ]), allFilters).rows;
  assert.equal(c.scoreHistorySegments(rows, "confidence").length, 1);
  assert.equal(c.previousComparableScoreRecord(rows, 1).run_id, "a");
});

test("SVG x coordinates preserve elapsed time rather than even record spacing", () => {
  const { context: c, element } = runtime();
  const rows = c.scoreHistoryView(history([
    row("a", "2026-10-10T00:00:00Z", { long_thesis_score: 50 }),
    row("b", "2026-10-10T01:00:00Z", { long_thesis_score: 50 }),
    row("c", "2026-10-10T10:00:00Z", { long_thesis_score: 50 }),
  ]), allFilters).rows;
  c.renderScoreHistoryChart(rows);
  assert.match(element("scoreHistoryChart").innerHTML, /M46\.00,137\.00 L151\.00,137\.00 L1096\.00,137\.00/);
  assert.match(element("scoreHistoryChart").innerHTML, /role="button" tabindex="0"/);
});

test("empty and single-record states do not fabricate trend or zero for a missing metric", () => {
  const { context: c, element } = runtime();
  c.renderScoreHistory(history([]));
  assert.equal(element("scoreHistoryPicker").hidden, true);
  assert.match(element("scoreHistoryChart").innerHTML, /尚无符合条件/);
  c.renderScoreHistory(history([row("one", "2026-10-11T00:00:00Z", { confidence: null })]));
  assert.match(element("scoreHistoryChartNote").textContent, /暂不能判断评分走势/);
  assert.match(element("scoreHistoryMetrics").innerHTML, /<strong>未记录<\/strong>/);
  assert.equal(element("scoreHistoryPrevious").disabled, true);
  assert.equal(element("scoreHistoryNext").disabled, true);
});

test("filter, selector, chart keyboard, and previous/next controls stay synchronized", () => {
  const app = runtime(), { context: c, element } = app;
  app.setSnapshot(history([
    row("a", "2026-10-10T00:00:00Z"),
    row("b", "2026-10-11T00:00:00Z"),
    row("c", "2026-10-11T01:00:00Z"),
  ]));
  c.renderScoreHistory(c.testSnapshot);
  assert.equal(element("scoreHistorySelection").value, "c");
  assert.match(element("scoreHistoryScope").textContent, /2 个显示记录 \/ 3 次查询/);
  element("scoreHistoryControls").listeners.change({ target: { id: "scoreHistoryFrequency", value: "all" } });
  assert.match(element("scoreHistoryScope").textContent, /3 个显示记录 \/ 3 次查询/);
  element("scoreHistoryPrevious").listeners.click();
  assert.equal(element("scoreHistorySelection").value, "b");
  element("scoreHistorySelection").listeners.change({ target: { value: "a" } });
  assert.equal(element("scoreHistoryPrevious").disabled, true);
  let prevented = false;
  element("scoreHistoryChart").listeners.keydown({ key: "Enter", target: { closest: () => ({ dataset: { scoreSelect: "c" } }) }, preventDefault() { prevented = true; } });
  assert.equal(prevented, true);
  assert.equal(element("scoreHistorySelection").value, "c");
  assert.equal(element("scoreHistoryNext").disabled, true);
});

test("measurement repair is explained in current cards and selected detail, never as +17.5", () => {
  const { context: c, element } = runtime();
  c.renderScoreHistory(history([
    row("before", "2026-10-10T00:00:00Z"),
    row("after", "2026-10-11T00:00:00Z", { confidence: 82.5, metric_breaks: ["confidence"], measurement_change_notes: ["日期解析修复，并非经营改善"] }),
  ]));
  for (const id of ["scoreHistoryMetrics", "scoreHistoryDetail"]) {
    assert.match(element(id).innerHTML, /暂不比较/);
    assert.doesNotMatch(element(id).innerHTML, /\+17\.5/);
  }
  assert.match(element("scoreHistoryDetail").innerHTML, /并非经营改善/);
});

test("new evidence types and discovery date are shown without changing event date", () => {
  const { context: c, element } = runtime();
  c.renderReviewedEvents({ reviewed_at: "2026-10-11", refresh_review: { recent_events_since: "2026-10-01" }, events: [
    { date: "2026-10-07", discovered_at: "2026-10-11", title: "模型独立测试", source_type: "independent_research_primary", verification_status: "research_body_read_not_reproduced" },
    { date: "2026-10-10", title: "监管报道", source_type: "original_news_reporting", verification_status: "primary_reporting_read" },
  ] });
  const html = element("recentReviewedEvents").innerHTML;
  assert.match(html, /<time>2026-10-07<\/time>/);
  assert.match(html, /本轮补录 10\/11/);
  assert.match(html, /独立研究原文/);
  assert.match(html, /研究原文已读 · 未独立复现/);
  assert.match(html, /记者稿正文已读/);
});

test("quote cards show source session and keep the original timestamp as a tooltip", () => {
  const { context: c } = runtime();
  const html = c.quoteHtml("Tesla", "TSLA", { last_date: "2026-10-09", last_close: 382.7, quote_session: "regular_closed", quote_time_text: "Closed: Oct 9, 4:00 PM GMT-4", history_available: false });
  assert.match(html, /2026-10-09 · 常规收盘（美东）/);
  assert.match(html, /title="Closed: Oct 9, 4:00 PM GMT-4"/);
});

test("market-data evidence uses explicit provider and cross-check labels", () => {
  const { context: c, element } = runtime();
  c.renderReviewedEvents({ reviewed_at: "2026-10-11", events: [
    { date: "2026-10-09", title: "Tesla 常规收盘行情", source_type: "market_data_provider", verification_status: "market_data_cross_checked" },
  ] });
  const html = element("recentReviewedEvents").innerHTML;
  assert.match(html, /行情数据提供商/);
  assert.match(html, /行情数据已交叉核验/);
  assert.doesNotMatch(html, /来源类型待说明|核验状态待进一步说明/);
});

test("October 23 new evidence labels retain each verification limitation", () => {
  const { context: c, element } = runtime();
  const cases = [
    ["official_company_financial_update", "official_pdf_and_sec_filing_read_selected_relevant_sections", "公司官方财务更新材料", "官方 PDF 与 SEC 文件已读 · 限相关章节"],
    ["independent_research_primary_public_abstract", "official_public_abstract_read_paid_report_not_accessed", "独立研究机构原始公开摘要", "官方公开摘要已读 · 未取得付费报告"],
    ["official_company_product_documentation", "official_schedule_read_media_confirmation_no_runtime_test", "官方产品文档", "官方安排已读 / 媒体确认 · 未做运行测试"],
    ["news_reporting_of_company_statement", "media_body_read_original_post_pending", "媒体转述公司声明", "媒体正文已读 · 公司原帖待核验"],
    ["financial_media_company_announcement_summary", "media_body_and_public_tables_cross_checked_primary_filing_pending", "财经媒体公告摘要", "媒体正文与公开表格已交叉核验 · 原始公告待核验"],
    ["news_reporting_of_management_statement", "media_body_read_official_post_pending", "媒体转述管理层表述", "媒体正文已读 · 官方原帖待核验"],
    ["original_news_reporting_of_management_statement", "media_bodies_read_company_original_speech_pending", "媒体原创报道 / 管理层发言", "媒体正文已读 · 公司原始讲话待核验"],
    ["news_reporting_of_company_teaser", "search_article_text_read_open_failed", "媒体转述公司新品预告", "仅检索文本 · 原文打开失败 · 未来预告待兑现"],
    ["market_data_vendor", "close_low_cross_checked_other_ohlc_conflicts_disclosed", "行情供应商", "收盘与低点已交叉核验 · 其余 OHLC 字段冲突已披露"],
  ];
  for (const [source_type, verification_status, sourceLabel, statusLabel] of cases) {
    c.renderReviewedEvents({ events: [{ date: "2026-10-23", title: "test evidence", source_type, verification_status }] });
    const html = element("recentReviewedEvents").innerHTML;
    assert.ok(html.includes(sourceLabel), source_type);
    assert.ok(html.includes(statusLabel), verification_status);
    assert.doesNotMatch(html, /来源类型待说明|核验状态待进一步说明/);
  }
});

test("embedded snapshots load without an API and live snapshots retain the API path", async () => {
  const snapshot = history([row("current", "2026-10-11T00:00:00Z")]);
  const offline = runtime({ snapshot });
  let received;
  offline.context.render = (payload) => { received = payload; };
  await offline.context.loadDashboard();
  assert.equal(received.snapshot, snapshot);
  assert.equal(offline.element("refreshButton").hidden, true);
  assert.equal(offline.element("reportLink").hidden, true);
  const live = runtime();
  const requested = [];
  live.context.fetch = async (url) => { requested.push(url); return { ok: true, json: async () => ({ snapshot }) }; };
  live.context.render = () => {};
  await live.context.loadDashboard();
  assert.deepEqual(requested, ["/api/latest"]);
  assert.equal(live.element("refreshButton").hidden, false);
});
