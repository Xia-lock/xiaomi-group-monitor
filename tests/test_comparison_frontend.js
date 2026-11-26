// Run with: node --test tests/test_comparison_frontend.js
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const appSource = fs.readFileSync(path.join(__dirname, "../web/app.js"), "utf8");
const comparisonSource = fs.readFileSync(path.join(__dirname, "../web/comparison.js"), "utf8");
const plain = (value) => JSON.parse(JSON.stringify(value));

function runtime() {
  const nodes = new Map();
  const element = (id) => {
    if (!nodes.has(id)) nodes.set(id, { id, innerHTML: "", textContent: "", hidden: false, value: "", attributes: {}, dataset: {}, style: {}, parentElement: {}, listeners: {},
      classList: { add() {}, remove() {}, toggle() {} },
      addEventListener(kind, fn) { (this.listeners[kind] ||= []).push(fn); },
      setAttribute(key, value) { this.attributes[key] = String(value); },
      querySelectorAll() { return []; },
    });
    return nodes.get(id);
  };
  const context = vm.createContext({ window: { setTimeout, clearTimeout }, document: { getElementById: element }, Date, Intl, URL, console });
  vm.runInContext(comparisonSource, context);
  vm.runInContext(appSource.slice(0, appSource.lastIndexOf("\nloadDashboard()")), context);
  return { context, element, comparison: context.window.XiaomiComparison,
    setup(snapshot, filters) { context.fixture = snapshot; context.filters = filters; vm.runInContext("currentSnapshot = fixture; scoreHistorySelectedId = null; if (filters) Object.assign(scoreHistoryFilters, filters);", context); },
    fire(id, kind, event = {}) { for (const fn of element(id).listeners[kind] || []) fn(event); },
  };
}

function fixture() {
  const scores = [
    ["q1", "2026-10-01T10:00:00Z", 60], ["q2", "2026-10-05T05:00:00Z", 62], ["q3", "2026-10-09T10:00:00Z", 64],
  ].map(([run_id, generated_at, score]) => ({ run_id, generated_at, long_thesis_score: score, risk_score: 40, confidence: 65, model_version: "2.1.2", comparable_group_id: "g", segment_id: "s", financial_period: "2026H1", pillars: {}, provenance: "sqlite" }));
  const market = [["2026-09-30", 19, 3900], ["2026-10-01", 20, 4000], ["2026-10-02", 21, null], ["2026-10-05", 22, 4100], ["2026-10-09", 24, 4200], ["2026-10-12", 99, 9900]]
    .map(([date, xiaomi_close, hstech_close]) => ({ date, close_at: `${date}T16:10:00+08:00`, xiaomi_close, hstech_close, xiaomi_segment_id: "x", hstech_segment_id: "h", gap_before_weekdays: [] }));
  return { generated_at: "2026-10-09T10:00:00Z", score_history: { records: scores }, comparison_history: {
    schema_version: 1, as_of: "2026-10-09T10:00:00Z", market_timezone: "Asia/Hong_Kong", market_sessions: market,
    price_sources: { xiaomi: { name: "小米行情", source_url: "https://example.com/xiaomi", adjustment: "不复权" }, hstech: { name: "恒科行情", source_url: "https://example.com/hstech", is_proxy: false } },
    query_points: [
      { run_id: "q1", price_date: "2026-10-01", xiaomi_close: 20, hstech_close: 4000, recorded_market_date: "2026-09-30", recorded_price: 19 },
      { run_id: "q2", price_date: "2026-10-02", xiaomi_close: 21, hstech_close: null, recorded_market_date: "2026-10-01", recorded_price: 20 },
      { run_id: "q3", price_date: "2026-10-09", xiaomi_close: 24, hstech_close: 4200, recorded_market_date: "2026-10-09", recorded_price: 24 },
    ],
    events: [
      { id: "later-discovered", date: "2026-10-02", occurred_at: null, discovered_at: "2026-10-07", knowledge_status: "discovered_later", title: "已审阅新闻", summary: "限定原文事实", source_url: "https://example.com/news", retrospective: true },
      { id: "unknown", date: "2026-10-02", occurred_at: null, discovered_at: null, knowledge_status: "discovery_unknown", title: "另一条新闻", source_url: "https://example.com/news2", retrospective: true },
      { id: "future-discovery", date: "2026-10-02", discovered_at: "2026-10-12", knowledge_status: "future", title: "不应显示" },
      { id: "future-event", date: "2026-10-12", knowledge_status: "future", title: "尚未发生" },
    ],
    model_markers: [{ id: "m2", run_id: "q2", generated_at: "2026-10-05T05:00:00Z", date: "2026-10-05", model_version: "2.1.3", title: "报价日期解析修复", metric_breaks: ["confidence"], measurement_change_notes: ["仅覆盖分测量口径变化"] }],
    notes: ["测试价格来源只用于本测试"], warnings: [],
  } };
}

test("shared range excludes future prices and uses the first common valid visible close", () => {
  const app = runtime(), data = fixture();
  const rows = app.context.scoreHistoryView(data, { range: "all", basis: "all", frequency: "all" }).rows;
  const view = app.comparison.buildView(data, rows, { range: "all" });
  assert.equal(view.start, Date.parse("2026-10-01T16:10:00+08:00"));
  assert.equal(view.base.date, "2026-10-01"); // Include the completed close paired to the first query.
  assert.equal(view.market.some((row) => row.date === "2026-10-12"), false);
  assert.equal(view.market.find((row) => row.date === "2026-10-02").hstech_index, null);
  assert.equal(view.market[0].xiaomi_index, 100);
  assert.equal(view.market[0].hstech_index, 100);
});

test("30-day scope is anchored on latest query and baseline values reconcile", () => {
  const app = runtime(), data = fixture(), rows = app.context.scoreHistoryView(data).rows;
  const view = app.comparison.buildView(data, rows, { range: "30" });
  assert.equal(view.end - view.start, 30 * 86400000);
  assert.equal(view.base.date, "2026-09-30");
  assert.ok(Math.abs(view.market.find((row) => row.date === "2026-10-09").xiaomi_index - 24 / 19 * 100) < 1e-10);
});

test("retrospective review leaves scores at real query time and caps only the price track", () => {
  const app = runtime(), data = fixture();
  Object.assign(data, { generated_at: "2026-10-23T02:30:00Z", assessment_as_of: "2026-10-20T16:10:00+08:00", report_kind: "retrospective_close_review" });
  Object.assign(data.score_history.records.at(-1), { generated_at: data.generated_at, assessment_as_of: data.assessment_as_of, report_kind: data.report_kind });
  Object.assign(data.comparison_history.query_points.at(-1), { generated_at: data.generated_at, assessment_as_of: data.assessment_as_of, report_kind: data.report_kind, price_date: "2026-10-20", xiaomi_close: 26, hstech_close: 4300 });
  data.comparison_history.market_sessions.push(...["2026-10-20", "2026-10-21", "2026-10-22"].map((date) => ({ date, close_at: `${date}T16:10:00+08:00`, xiaomi_close: 26, hstech_close: 4300, xiaomi_segment_id: "x", hstech_segment_id: "h" })));
  app.setup(data, { range: "all", basis: "comparable", frequency: "all" });
  const rows = app.context.scoreHistoryView(data).rows, view = app.comparison.buildView(data, rows, { range: "all" });
  assert.equal(view.end, Date.parse(data.generated_at));
  assert.equal(view.rows.at(-1)._timestamp, view.end);
  assert.equal(view.market.at(-1).date, "2026-10-20");
  assert.equal(data.comparison_history.market_sessions.at(-1).date, "2026-10-22"); // No source mutation.
  app.context.renderScoreHistory(data);
  assert.match(app.element("scoreHistoryChart").innerHTML, /comparison-assessment-cutoff/);
  assert.match(app.element("scoreHistoryChart").innerHTML, /10\/20收盘复盘 · 10\/23补做/);
  assert.match(app.element("comparisonReadout").textContent, /实际查询\/生成 2026\/10\/23 10:30:00/);
  assert.match(app.element("comparisonReadout").textContent, /对照收盘 2026-10-20/);
  assert.match(app.element("scoreHistoryChartNote").textContent, /不是模型版本调整/);
  assert.doesNotMatch(app.element("comparisonMarketRows").innerHTML, /2026-10-21|2026-10-22/);
  assert.equal(view.markers.length, 1); // Assessment cutoff does not fabricate a model change.
});

test("missing prices, conservative calendar gaps and source segments all break price lines", () => {
  const app = runtime();
  const rows = [
    { hstech_index: 100, hstech_segment_id: "h" },
    { hstech_index: null, hstech_segment_id: "h" },
    { hstech_index: 103, hstech_segment_id: "h" },
    { hstech_index: 105, hstech_segment_id: "h", gap_before_weekdays: ["2026-10-06"] },
    { hstech_index: 106, hstech_segment_id: "changed" },
  ];
  assert.deepEqual(plain(app.comparison.priceSegments(rows, "hstech").map((part) => part.map((row) => row.hstech_index))), [[100], [103], [105], [106]]);
});

test("comparison totals use actual query-aligned endpoints, not a different chart baseline", () => {
  const app = runtime(), data = fixture();
  const rows = app.context.scoreHistoryView(data).rows;
  const value = app.comparison.windowComparison(app.comparison.buildView(data, rows, { range: "30" }));
  assert.equal(value.scoreDelta, "+4.0 分");
  assert.ok(Math.abs(value.xiaomiReturn - 20) < 1e-10);
  assert.ok(Math.abs(value.hstechReturn - 5) < 1e-10);
  assert.equal(value.from.price_date, "2026-10-01");
  data.score_history.records[1].break_before = true;
  const changed = app.context.scoreHistoryView(data).rows;
  assert.match(app.comparison.windowComparison(app.comparison.buildView(data, changed, { range: "30" })).scoreDelta, /跨评分口径/);
});

test("unknown and retrospective news keep both dates, while future-known evidence is excluded", () => {
  const app = runtime(), data = fixture(); app.setup(data);
  app.context.renderScoreHistory(data);
  assert.match(app.element("comparisonEventCount").textContent, /2条审阅新闻/);
  assert.doesNotMatch(app.element("comparisonEventSelection").innerHTML, /不应显示|尚未发生/);
  assert.equal(app.comparison.restoreSelection({ kind: "news", id: "later-discovered" }), true);
  const html = app.element("comparisonEventDetail").innerHTML;
  assert.match(html, /事件日期 2026-10-02 · 发现\/补录 2026-10-07/);
  assert.match(html, /仅有日期，不代表盘前已知/);
  assert.match(html, /不能假设当时评分已经采用/);
  assert.match(html, /https:\/\/example.com\/news/);
  app.comparison.restoreSelection({ kind: "news", id: "unknown" });
  assert.match(app.element("comparisonEventDetail").innerHTML, /发现\/补录 未知/);
});

test("dense markers are grouped by lane without changing stored event timestamps", () => {
  const app = runtime(), data = fixture(), rows = app.context.scoreHistoryView(data).rows;
  const view = app.comparison.buildView(data, rows, { range: "30" });
  const clusters = app.comparison.clusterMarkers(view.events, view);
  assert.equal(clusters.length, 1);
  assert.equal(clusters[0].items.length, 2);
  assert.equal(clusters[0].items[0].occurred_at, null);
  assert.equal(clusters[0].items[0].date, "2026-10-02");
});

test("linked chart has separate score and indexed-price axes plus source-backed marker lanes", () => {
  const app = runtime(), data = fixture(); app.setup(data);
  app.context.renderScoreHistory(data);
  const html = app.element("scoreHistoryChart").innerHTML;
  assert.match(html, /评分 · 0–100/);
  assert.match(html, /收盘价格 · 基准100 · 2026-09-30/);
  assert.match(html, /comparison-price-xiaomi/);
  assert.match(html, /comparison-price-hstech/);
  assert.match(html, /comparison-news-marker/);
  assert.match(html, /comparison-model-marker/);
  assert.match(app.element("comparisonSummary").innerHTML, /\+20.00%/);
  assert.match(app.element("comparisonSummary").innerHTML, /\+5.00%/);
  assert.match(app.element("comparisonSummary").innerHTML, /不代表独立预测力/);
  assert.match(app.element("comparisonSummary").innerHTML, /不计算相关系数/);
});

test("query detail preserves past stored inputs and does not fill a missing index price", () => {
  const app = runtime(), data = fixture(); app.setup(data); app.context.renderScoreHistory(data);
  app.comparison.restoreSelection({ kind: "query", id: "q2" });
  const text = app.element("comparisonReadout").textContent;
  assert.match(text, /对照收盘 2026-10-02/);
  assert.match(text, /恒生科技指数 缺失/);
  assert.match(text, /当时保存输入：2026-10-01，小米 HK\$20.00/);
  assert.match(text, /恒科 不可计算/);
  assert.doesNotMatch(text, /对照收盘 2026-10-05/);
});

test("proxy/index labels, missing shared baseline, and unavailable contract are explicit", () => {
  const app = runtime(), data = fixture();
  data.comparison_history.price_sources.hstech.is_proxy = true;
  data.comparison_history.market_sessions.forEach((row) => { row.hstech_close = null; });
  app.setup(data); app.context.renderScoreHistory(data);
  assert.equal(app.element("comparisonBenchmarkUnit").textContent, "恒科 ETF HKD");
  assert.match(app.element("scoreHistoryChart").innerHTML, /窗口缺少共同有效收盘/);
  assert.doesNotMatch(app.element("scoreHistoryChart").innerHTML, /<path class="comparison-price-line/);
  delete data.comparison_history;
  app.context.renderScoreHistory(data);
  assert.equal(app.element("comparisonPanel").hidden, true);
  assert.match(app.element("scoreHistoryChartNote").textContent, /未包含价格与事件联动数据/);
});

test("marker selector and keyboard inspection use the same details and preserve factual model timing", () => {
  const app = runtime(), data = fixture(); app.setup(data); app.context.renderScoreHistory(data);
  app.fire("comparisonEventSelection", "change", { target: { value: "model:m2" } });
  assert.match(app.element("comparisonEventDetail").innerHTML, /不等于代码部署时间/);
  assert.match(app.element("comparisonEventDetail").innerHTML, /仅覆盖分测量口径变化/);
  let prevented = false;
  app.fire("scoreHistoryChart", "keydown", { key: "Enter", preventDefault() { prevented = true; }, target: { closest(selector) { return selector === "[data-comparison-kind]" ? { dataset: { comparisonKind: "market", comparisonId: "2026-10-09" } } : null; } } });
  assert.equal(prevented, true);
  assert.match(app.element("comparisonReadout").textContent, /2026-10-09 收盘/);
  assert.equal(app.comparison.getSelection().kind, "market");
});

test("share state round-trips supported filters and comparison selection; unknown schema is rejected", () => {
  const app = runtime(), data = fixture(); app.setup(data); app.context.renderScoreHistory(data);
  const api = app.context.window.XiaomiReportShare;
  assert.equal(api.getSnapshot(), data);
  const state = { schema_version: 1, scoreHistoryFilters: { range: "all", basis: "all", frequency: "all" }, historySessions: 120, currentNewsFilter: "risk", scoreHistorySelectedId: "q1", comparisonSelection: { kind: "news", id: "later-discovered" } };
  assert.equal(api.restoreViewState(state), true);
  assert.deepEqual(plain(api.getViewState()), state);
  assert.equal(app.element("scoreHistoryRange").value, "all");
  assert.equal(app.element("scoreHistorySelection").value, "q1");
  assert.match(app.element("comparisonEventDetail").innerHTML, /已审阅新闻/);
  assert.equal(api.restoreViewState({ schema_version: 99 }), false);
});

test("single-query comparison avoids invented returns and empty score selection hides comparison", () => {
  const app = runtime(), data = fixture(); data.score_history.records = data.score_history.records.slice(-1);
  app.setup(data); app.context.renderScoreHistory(data);
  assert.match(app.element("comparisonSummary").innerHTML, /仅一次查询/);
  assert.match(app.element("comparisonSummary").innerHTML, /不可计算/);
  data.score_history.records = [];
  app.context.renderScoreHistory(data);
  assert.equal(app.element("comparisonPanel").hidden, true);
  assert.equal(app.element("comparisonSummary").hidden, true);
});
