const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const exporter = require("../web/share-export.js");
const assets = Object.fromEntries(exporter.ASSETS.map((name) => [name, fs.readFileSync(path.join(__dirname, "../web", name.slice(1)), "utf8")]));

function snapshot() {
  return { run_date: "2026-10-11", generated_at: "2026-10-11T00:00:00Z", scores: {},
    config: { secret: "PRIVATE_CONFIG", manual_financial_snapshot: { period: "Q2", private: "PRIVATE_FIN" } },
    a_share_watchlist: [{ name: "PRIVATE_POSITION" }],
    source_statuses: [{ name: "xiaomi", status: "ok", error: "PRIVATE_ERROR", payload: { secret: "PRIVATE_RAW" } }],
    classified_news: [{ title: "</script><script>window.PWNED=true</script>", link: "javascript:alert(1)", tags: { tesla_success: ["milestone"] } }],
    score_history: { records: ["2026-10-10", "2026-10-11"].map((date, i) => ({ run_id: `q${i}`, generated_at: `${date}T00:00:00Z`, long_thesis_score: 50 + i, confidence: 60, risk_score: 50, segment_id: "s", comparable_group_id: "g" })) },
    comparison_history: { events: [{ id: "news", date: "2026-10-10", title: "event" }], market_sessions: [{ date: "2026-10-09", gap_before_weekdays: ["2026-10-08"] }] },
  };
}
const plain = (value) => JSON.parse(JSON.stringify(value));

test("strict public allowlist preserves whole histories and removes nested private extras", () => {
  const raw = snapshot(), before = JSON.stringify(raw), clean = exporter.publicPayload(raw);
  assert.doesNotMatch(JSON.stringify(clean), /PRIVATE_/);
  assert.equal(JSON.stringify(raw), before);
  assert.equal(clean.snapshot.score_history.records.length, 2);
  assert.deepEqual(clean.snapshot.comparison_history.market_sessions[0].gap_before_weekdays, ["2026-10-08"]);
  assert.equal(clean.snapshot.classified_news[0].link, "");
});

test("public URLs reject unsafe protocols, userinfo, local hosts and signed query state", () => {
  const close = "https://www.capitalfutures.com.tw/zh-tw/financial/breakingnewsarticle";
  assert.equal(exporter.safeUrl(close+"?contentid=c26111100701&token=PRIVATE"),close+"?contentid=c26111100701");
  assert.equal(exporter.safeUrl(close+"?contentid=PRIVATE"),close);
  for (const value of ["javascript:alert(1)", "data:text/html,hi", "file:///tmp/x", "https://a:secret@example.com", "http://localhost:8765", "http://127.0.0.1", "http://[::1]/", "http://192.168.1.1/"]) assert.equal(exporter.safeUrl(value), "");
  assert.equal(exporter.safeUrl("https://example.com/a?id=1&access_token=SECRET#private"), "https://example.com/a?id=1");
  const market = exporter.safeUrl("https://web.ifzq.gtimg.cn/appstock/app/hkfqkline/get?param=hkHSTECH,day,,,260,qfq");
  assert.equal(new URL(market).searchParams.get("param"), "hkHSTECH,day,,,260,qfq");
});

test("file mode never fetches, including a re-export; old file fails without network", async () => {
  let requests = 0;
  const env = { location: { protocol: "file:" }, fetch: async () => { requests++; throw new Error("NETWORK FORBIDDEN"); } };
  await assert.rejects(exporter.loadAssets(env), /旧版离线报告/);
  env.XIAOMI_SHARE_ASSETS = assets;
  assert.equal(await exporter.loadAssets(env), assets);
  assert.equal(requests, 0);
});

test("live export fetches only the finite same-origin asset list, never API data", async () => {
  const requested = [];
  const loaded = await exporter.loadAssets({ location: { protocol: "http:" }, fetch: async (name, options) => { requested.push(name); assert.equal(options.redirect, "error"); return { ok: true, text: async () => assets[name] }; } });
  assert.deepEqual(requested, exporter.ASSETS);
  assert.equal(loaded["/app.js"], assets["/app.js"]);
});

test("offline banner formats separate data and export instants in Beijing time without rewriting metadata", () => {
  const html = exporter.buildHtml(assets, snapshot(), {}, "2026-10-18T16:05:06Z");
  const notice = html.match(/<aside role="note"[^>]*>([\s\S]*?)<\/aside>/)[1];
  assert.match(notice, /数据生成 2026-10-11 08:00:00（北京时间）/);
  assert.match(notice, /导出 2026-10-19 00:05:06（北京时间）/);
  assert.match(html, /"exported_at":"2026-10-18T16:05:06Z"/);
  assert.match(html, /"data_generated_at":"2026-10-11T00:00:00Z"/);
  assert.equal(exporter.formatShareTime(null), "未记录");
  assert.equal(exporter.formatShareTime("2026-10-19T00:05:06"), "时间缺少时区");
});

function offlineRuntime(html) {
  const elements = new Map(), listeners = {}, documentListeners = {}, downloads = [];
  let requests = 0;
  const element = (id) => {
    if (!elements.has(id)) elements.set(id, { id, innerHTML: "", textContent: "", value: "", hidden: false, disabled: false,
      listeners: {}, attributes: {}, dataset: {}, style: {}, parentElement: {}, width: 640, height: 220,
      classList: { toggle() {}, add() {}, remove() {} }, addEventListener(kind, fn) { this.listeners[kind] = fn; },
      setAttribute(key, val) { this.attributes[key] = val; }, querySelectorAll() { return []; },
      getContext() { return new Proxy({}, { get: (obj, key) => obj[key] || (() => {}), set: (obj, key, val) => { obj[key] = val; return true; } }); },
    });
    return elements.get(id);
  };
  const document = { getElementById: element, addEventListener: (name, fn) => { documentListeners[name] = fn; }, body: { appendChild() {} },
    createElement: () => ({ click() { downloads.push(this); }, remove() {} }) };
  const window = { document, location: { protocol: "file:" }, Blob, URL: class extends URL { static createObjectURL(blob) { window.lastBlob = blob; return "blob:offline"; } static revokeObjectURL() {} },
    addEventListener: (name, fn) => { listeners[name] = fn; }, dispatchEvent: (event) => listeners[event.type]?.(),
    setTimeout: () => 1, clearTimeout() {}, fetch: async () => { requests++; throw new Error("NETWORK FORBIDDEN"); } };
  const context = vm.createContext({ window, document, fetch: window.fetch, Event: class { constructor(type) { this.type = type; } }, URL, Blob, Date, Intl, console });
  const scripts = [...html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi)];
  assert.equal(scripts.length, 4);
  for (const [, attributes, source] of scripts) { assert.doesNotMatch(attributes, /src=/); vm.runInContext(source, context); }
  documentListeners.DOMContentLoaded?.();
  return { window, element, context, downloads, requests: () => requests };
}

test("actual embedded renderer initializes offline, restores filters, and recipient can re-filter and download", async () => {
  const state = { schema_version: 1, historySessions: 120, currentNewsFilter: "tesla", scoreHistoryFilters: { range: "all", basis: "all", frequency: "all" }, scoreHistorySelectedId: "q0", comparisonSelection: { kind: "news", id: "news" } };
  const html = exporter.buildHtml(assets, snapshot(), state, "2026-10-12T00:00:00Z");
  assert.match(html, /connect-src 'none'/);
  assert.doesNotMatch(html, /PRIVATE_/);
  assert.doesNotMatch(html, /<\/script><script>window.PWNED/);
  const app = offlineRuntime(html);
  await new Promise(setImmediate);
  assert.equal(app.requests(), 0);
  assert.equal(app.window.PWNED, undefined);
  assert.equal(app.window.XiaomiReportShare.getSnapshot().score_history.records.length, 2);
  assert.equal(app.window.XiaomiReportShare.getViewState().currentNewsFilter, "tesla");
  assert.deepEqual(plain(app.window.XiaomiReportShare.getViewState().scoreHistoryFilters), state.scoreHistoryFilters);
  assert.deepEqual(plain(app.window.XiaomiReportShare.getViewState().comparisonSelection), state.comparisonSelection);
  app.window.XiaomiReportShare.restoreViewState({ ...state, currentNewsFilter: "all", historySessions: 60 });
  assert.equal(app.window.XiaomiReportShare.getViewState().currentNewsFilter, "all");
  await app.element("export-share").listeners.click();
  assert.equal(app.downloads.length, 1);
  assert.equal(app.requests(), 0);
  const downloaded = await app.window.lastBlob.text();
  const receiver = offlineRuntime(downloaded);
  await new Promise(setImmediate);
  assert.equal(receiver.window.XiaomiReportShare.getViewState().currentNewsFilter, "all");
  assert.deepEqual(plain(receiver.window.XiaomiReportShare.getViewState().comparisonSelection), state.comparisonSelection);
  assert.equal(receiver.window.XIAOMI_SHARE_METADATA.data_generated_at, snapshot().generated_at);
  assert.notEqual(receiver.window.XIAOMI_SHARE_METADATA.exported_at, snapshot().generated_at);
  assert.equal(receiver.requests(), 0);
});

test("unbundled future template assets fail closed instead of adding network dependency", () => {
  const unsafe = { ...assets, "/index.html": assets["/index.html"].replace("</head>", '<script src="https://cdn.example.com/x.js"></script></head>') };
  assert.throws(() => exporter.buildHtml(unsafe, snapshot(), {}), /未打包资源/);
});

test("delayed review dates and full current-basis history survive offline restore and re-export", async () => {
  const data = snapshot(), review = { assessment_as_of: "2026-10-20T16:10:00+08:00", report_kind: "retrospective_close_review" };
  Object.assign(data, review, { run_date: "2026-10-23", generated_at: "2026-10-23T02:30:00Z" });
  data.scores.confidence = 77.25;
  data.source_statuses[0].note = "沿用截点前归档，非本轮重新采集。";
  Object.assign(data.score_history.records.at(-1), review, { generated_at: data.generated_at, run_date: data.run_date });
  data.comparison_history.query_points = [{ run_id: "q1", generated_at: data.generated_at, ...review, price_date: "2026-10-20", private: "PRIVATE_DELAYED" }];
  const state = { schema_version: 1, scoreHistoryFilters: { range: "all", basis: "comparable", frequency: "all" }, scoreHistorySelectedId: "q1" };
  const html = exporter.buildHtml(assets, data, state, "2026-10-23T03:00:00Z");
  const notice = html.match(/<aside role="note"[^>]*>([\s\S]*?)<\/aside>/)[1];
  assert.match(notice, /延期收盘复盘（非当日实时判断）/);
  assert.match(notice, /行情\/评估截点 2026-10-20 16:10:00/);
  assert.match(notice, /数据生成 2026-10-23 10:30:00/);
  assert.match(notice, /导出 2026-10-23 11:00:00/);
  assert.doesNotMatch(html, /PRIVATE_/);
  const app = offlineRuntime(html);
  await new Promise(setImmediate);
  assert.match(app.element("assessmentNotice").textContent, /10\/20收盘复盘 · 10\/23补做，非当日实时判断/);
  assert.equal(app.element("assessmentNotice").hidden, false);
  assert.match(app.element("sourceSummary").innerHTML, /数据覆盖分 77.25仅表示回溯输入可用性/);
  assert.match(app.element("sourceList").innerHTML, /沿用截点前归档，非本轮重新采集/);
  assert.equal(app.window.XiaomiReportShare.getSnapshot().score_history.records.length, 2);
  await app.element("export-share").listeners.click();
  const receiver = offlineRuntime(await app.window.lastBlob.text());
  await new Promise(setImmediate);
  const clean = receiver.window.XiaomiReportShare.getSnapshot();
  assert.equal(clean.generated_at, data.generated_at);
  assert.equal(clean.assessment_as_of, review.assessment_as_of);
  assert.equal(clean.source_statuses[0].note, data.source_statuses[0].note);
  assert.equal(clean.score_history.records.at(-1).assessment_as_of, review.assessment_as_of);
  assert.equal(clean.comparison_history.query_points[0].report_kind, review.report_kind);
  assert.deepEqual(plain(receiver.window.XiaomiReportShare.getViewState().scoreHistoryFilters), state.scoreHistoryFilters);
  assert.equal(receiver.window.XIAOMI_SHARE_METADATA.assessment_as_of, review.assessment_as_of);
  assert.equal(receiver.requests(), 0);
});

function referenceSnapshot() {
  const data = snapshot();
  data.reference_changes = {
    previous_date: "2026-10-23", current_date: "2026-11-06", internalAudit: "PRIVATE_REFERENCE_CONTAINER",
    rows: [
      { group: "行情", label: "小米收盘", before: "25", after: "30", unit: "港元", change: "+5 港元（+20.00%）", note: "港股日线", focus: true },
      { group: "行情", label: "Tesla收盘", before: "未取得", after: "240", unit: "美元", change: "不可比", note: "按美股交易日", focus: false },
      { group: "财务与经营底稿", label: "加权平均摊薄股数", before: "25.123451", after: "25.123456", unit: "十亿股", change: "+0.000005 十亿股", note: "Q2 <b>期内加权</b>", focus: false, internalMemo: "PRIVATE_REFERENCE_ROW" },
    ],
  };
  return data;
}

test("reference view defaults to key values, filters each group and all; data and UI state stay allowlisted", async () => {
  const data = referenceSnapshot();
  const payload = exporter.publicPayload(data).snapshot.reference_changes;
  assert.deepEqual(Object.keys(payload).sort(), ["current_date", "previous_date", "rows"]);
  assert.deepEqual(Object.keys(payload.rows[2]).sort(), ["after", "before", "change", "focus", "group", "label", "note", "unit"]);
  assert.equal(payload.rows[2].after, "25.123456");
  assert.equal(payload.rows[1].focus, false);
  const html = exporter.buildHtml(assets, data, { referenceGroup: "key", secretMemo: "PRIVATE_VIEW_CONFIG" });
  assert.doesNotMatch(html, /PRIVATE_/);
  const app = offlineRuntime(html);
  await new Promise(setImmediate);
  const picker = app.element("referenceGroup"), table = app.element("referenceRows"), scope = app.element("referenceScope");
  assert.equal(app.element("referenceComparison").hidden, false);
  assert.match(app.element("referencePrevious").textContent, /2026-10-23/);
  assert.match(app.element("referenceCurrent").textContent, /2026-11-06/);
  assert.match(picker.innerHTML, /关键参考/);
  assert.match(picker.innerHTML, /全部参数/);
  assert.equal(picker.value, "key");
  assert.match(scope.textContent, /1\s*\/\s*3/);
  assert.match(table.innerHTML, /小米收盘（港元）/);
  assert.doesNotMatch(table.innerHTML, /Tesla收盘|摊薄股数/);
  picker.value = "行情"; picker.onchange();
  assert.match(scope.textContent, /2\s*\/\s*3/);
  assert.match(table.innerHTML, /Tesla收盘（美元）/);
  assert.match(table.innerHTML, /未取得/);
  assert.match(table.innerHTML, /不可比/);
  assert.doesNotMatch(table.innerHTML, /摊薄股数/);
  picker.value = "all"; picker.onchange();
  assert.match(scope.textContent, /3\s*\/\s*3/);
  assert.equal((table.innerHTML.match(/<tr>/g) || []).length, 3);
  assert.match(table.innerHTML, /\+0\.000005 十亿股/);
  assert.match(table.innerHTML, /&lt;b&gt;期内加权&lt;\/b&gt;/);
  assert.doesNotMatch(table.innerHTML, /<b>|PRIVATE_/);
  assert.equal(app.requests(), 0);
});

test("recipient re-export saves changed reference group without narrowing the underlying offline dataset", async () => {
  const data = referenceSnapshot(), initialFilter = "财务与经营底稿";
  const app = offlineRuntime(exporter.buildHtml(assets, data, { schema_version: 1, referenceGroup: initialFilter }));
  await new Promise(setImmediate);
  const picker = app.element("referenceGroup");
  assert.equal(picker.value, initialFilter);
  assert.equal(app.window.XiaomiReportShare.getViewState().referenceGroup, initialFilter);
  assert.match(app.element("referenceRows").innerHTML, /25\.123456/);
  assert.doesNotMatch(app.element("referenceRows").innerHTML, /小米收盘/);
  app.window.XiaomiReportShare.restoreViewState({ schema_version: 1, referenceGroup: "not-an-offered-group" });
  assert.equal(picker.value, initialFilter);
  picker.value = "行情"; picker.onchange();
  await app.element("export-share").listeners.click();
  const downloaded = await app.window.lastBlob.text();
  assert.doesNotMatch(downloaded, /PRIVATE_/);
  const next = offlineRuntime(downloaded);
  await new Promise(setImmediate);
  assert.equal(next.window.XiaomiReportShare.getViewState().referenceGroup, "行情");
  assert.equal(next.window.XiaomiReportShare.getSnapshot().reference_changes.rows.length, 3);
  assert.match(next.element("referenceScope").textContent, /2\s*\/\s*3/);
  next.element("referenceGroup").value = "all"; next.element("referenceGroup").onchange();
  assert.match(next.element("referenceRows").innerHTML, /25\.123456/);
  assert.equal(app.requests() + next.requests(), 0);
});

test("legacy snapshots without reference history hide the empty section without requesting data", async () => {
  for (const reference of [undefined, null, { rows: [] }]) {
    const data = snapshot();
    if (reference !== undefined) data.reference_changes = reference;
    const app = offlineRuntime(exporter.buildHtml(assets, data, { referenceGroup: "行情" }));
    await new Promise(setImmediate);
    assert.equal(app.element("referenceComparison").hidden, true);
    assert.equal(app.element("referenceRows").innerHTML, "");
    assert.equal(app.requests(), 0);
  }
});
