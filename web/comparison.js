/* Shared-time, separate-scale comparison. All evidence comes from the snapshot. */
(function () {
  "use strict";
  const DAY = 86400000;
  const geometry = { width: 1120, height: 550, left: 60, right: 26, scoreTop: 28, scoreBottom: 194, priceTop: 242, priceBottom: 408, newsY: 441, modelY: 473 };
  let active = null;
  let selection = null;
  const el = (id) => document.getElementById(id);
  const positive = (value) => typeof value === "number" && Number.isFinite(value) && value > 0 ? value : null;
  const time = (value) => typeof value === "string" && value.includes("T") ? Date.parse(value) : NaN;
  const unique = (items) => [...new Set(items)];
  const dateStart = (date) => /^\d{4}-\d{2}-\d{2}$/.test(date || "") ? Date.parse(`${date}T00:00:00+08:00`) : NaN;
  const percent = (current, before) => positive(current) !== null && positive(before) !== null ? (current / before - 1) * 100 : null;
  const percentText = (value) => value === null ? "不可计算" : fixed(value, "%", true);

  function buildView(snapshot, rows, filters) {
    const evidence = snapshot.comparison_history;
    if (!evidence || !rows.length) return null;
    const latest = rows.at(-1)._timestamp;
    const assessmentCutoff = snapshot.report_kind === "retrospective_close_review" ? time(snapshot.assessment_as_of) : NaN;
    const queries = new Map((evidence.query_points || []).map((query) => [String(query.run_id), query]));
    let start = filters.range === "all" ? rows[0]._timestamp : latest - Number(filters.range) * DAY;
    if (filters.range === "all") {
      const firstPriceDate = queries.get(rows[0]._id)?.price_date;
      const firstClose = (evidence.market_sessions || []).find((session) => session.date === firstPriceDate);
      const closeAt = time(firstClose?.close_at);
      if (Number.isFinite(closeAt) && closeAt <= start) start = closeAt;
    }
    const end = latest;
    const sessions = (evidence.market_sessions || []).map((record) => ({ ...record, _timestamp: time(record.close_at) }))
      .filter((record) => Number.isFinite(record._timestamp) && record._timestamp >= start && record._timestamp <= end && (!Number.isFinite(assessmentCutoff) || record._timestamp <= assessmentCutoff))
      .sort((a, b) => a._timestamp - b._timestamp);
    const base = sessions.find((record) => positive(record.xiaomi_close) !== null && positive(record.hstech_close) !== null);
    const market = sessions.map((record) => ({ ...record,
      xiaomi_index: base && record._timestamp >= base._timestamp && positive(record.xiaomi_close) !== null ? record.xiaomi_close / base.xiaomi_close * 100 : null,
      hstech_index: base && record._timestamp >= base._timestamp && positive(record.hstech_close) !== null ? record.hstech_close / base.hstech_close * 100 : null,
    }));
    const events = (evidence.events || []).map((event) => {
      const exact = time(event.occurred_at);
      const day = dateStart(event.date);
      const first = Number.isFinite(exact) ? exact : day;
      const last = Number.isFinite(exact) ? exact : day + DAY - 1;
      return { ...event, _kind: "news", _start: first, _end: last,
        _timestamp: Number.isFinite(exact) ? exact : Math.max(start, Math.min(end, day + DAY / 2)),
        _dateOnly: !Number.isFinite(exact) };
    }).filter((event) => event.knowledge_status !== "future" && Number.isFinite(event._start) && event._start <= end && event._end >= start);
    const markers = (evidence.model_markers || []).map((marker) => ({ ...marker, _kind: "model", _timestamp: time(marker.generated_at) }))
      .filter((marker) => Number.isFinite(marker._timestamp) && marker._timestamp >= start && marker._timestamp <= end);
    const isProxy = evidence.price_sources?.hstech?.is_proxy === true;
    return { evidence, rows, start, end, assessmentCutoff, market, base, events, markers, queries, isProxy, benchmark: isProxy ? "恒科 ETF 代理" : "恒生科技指数" };
  }

  function xAt(view, timestamp) {
    const { left, right, width } = geometry;
    return view.end === view.start ? (width + left - right) / 2 : left + (timestamp - view.start) / (view.end - view.start) * (width - left - right);
  }

  function priceSegments(rows, asset) {
    const segments = [];
    let part = [];
    rows.forEach((record, index) => {
      const previous = rows[index - 1];
      const segmentChanged = previous && previous[`${asset}_segment_id`] !== record[`${asset}_segment_id`];
      if (record[`${asset}_index`] === null || segmentChanged || record.gap_before_weekdays?.length) {
        if (part.length) segments.push(part);
        part = [];
      }
      if (record[`${asset}_index`] !== null) part.push(record);
    });
    if (part.length) segments.push(part);
    return segments;
  }

  function clusterMarkers(items, view, distance = 34) {
    const clusters = [];
    [...items].sort((a, b) => a._timestamp - b._timestamp).forEach((item) => {
      const position = xAt(view, item._timestamp), previous = clusters.at(-1);
      if (previous && position - previous.right < distance) {
        previous.items.push(item); previous.right = position;
        previous.x = (previous.left + position) / 2;
      } else clusters.push({ id: `${item._kind}:${item.id}`, items: [item], left: position, right: position, x: position });
    });
    return clusters;
  }

  function windowComparison(view) {
    const first = view.rows[0], last = view.rows.at(-1);
    const hasScoreBreak = view.rows.some((record, index) => index > 0 && (record.break_before || !scoreHistorySameSegment(view.rows[index - 1], record) || scoreHistoryMetricBreak(view.rows[index - 1], record, "long_thesis_score")));
    const scoreDelta = view.rows.length < 2 ? "仅一次查询" : hasScoreBreak ? "跨评分口径，暂不比较" : scoreHistoryDelta(last.long_thesis_score, first.long_thesis_score);
    const from = view.queries.get(first._id), to = view.queries.get(last._id);
    return { first, last, from, to, scoreDelta,
      xiaomiReturn: view.rows.length > 1 ? percent(to?.xiaomi_close, from?.xiaomi_close) : null,
      hstechReturn: view.rows.length > 1 ? percent(to?.hstech_close, from?.hstech_close) : null };
  }

  function renderSummary(view) {
    const value = windowComparison(view);
    const priceDates = value.from?.price_date && value.to?.price_date ? `${value.from.price_date} → ${value.to.price_date}` : "首末查询缺少可对齐收盘";
    el("comparisonSummary").hidden = false;
    el("comparisonSummary").innerHTML = `<div class="comparison-summary-values"><span>查询区间 · 长期逻辑 <strong>${escapeHtml(value.scoreDelta)}</strong></span><span>小米累计涨跌 <strong>${percentText(value.xiaomiReturn)}</strong></span><span>${view.isProxy ? "恒科代理" : "恒科"}累计涨跌 <strong>${percentText(value.hstechReturn)}</strong></span></div><p>首末查询 ${escapeHtml(scoreHistoryTime(value.first._timestamp))} → ${escapeHtml(scoreHistoryTime(value.last._timestamp))}；对应已完成收盘 ${escapeHtml(priceDates)}。价格使用事后重建历史，不是当时模型输入的证明。</p><p>评分已包含恒科周期等市场输入；同向变化不代表独立预测力。查询间隔不规则，不计算相关系数；新闻标记仅供时间对照，不作涨跌归因。</p>`;
  }

  function renderChart(view) {
    const g = geometry, x = (timestamp) => xAt(view, timestamp);
    const ys = (value) => g.scoreBottom - value / 100 * (g.scoreBottom - g.scoreTop);
    const allPrices = view.market.flatMap((row) => [row.xiaomi_index, row.hstech_index]).filter((value) => value !== null);
    const low = Math.min(100, ...allPrices), high = Math.max(100, ...allPrices), padding = Math.max(1, (high - low) * .12);
    const minimum = low - padding, maximum = high + padding;
    const yp = (value) => g.priceBottom - (value - minimum) / (maximum - minimum) * (g.priceBottom - g.priceTop);
    const grid = (ticks, y) => ticks.map((tick) => `<line class="chart-gridline" x1="${g.left}" x2="${g.width - g.right}" y1="${y(tick)}" y2="${y(tick)}"/><text x="${g.left - 9}" y="${y(tick) + 4}" text-anchor="end">${Number(tick.toFixed(1))}</text>`).join("");
    const scoreGrid = grid([0, 25, 50, 75, 100], ys);
    const priceGrid = allPrices.length ? grid([minimum, (minimum + maximum) / 2, maximum], yp) : "";
    const scorePaths = scoreHistorySeries.map((series) => scoreHistorySegments(view.rows, series.key).filter((part) => part.length > 1).map((part) => `<path class="score-history-line score-history-line-${series.className}" d="${part.map((row, index) => `${index ? "L" : "M"}${x(row._timestamp).toFixed(2)},${ys(row[series.key]).toFixed(2)}`).join(" ")}"/>`).join("")).join("");
    const queryPoints = view.rows.map((row) => {
      const assessment = retrospectiveAssessment({ ...view.queries.get(row._id), ...row });
      const label = `查看查询 ${scoreHistoryTime(row._timestamp)}${assessment ? `；${assessment.headline}；${assessment.detail}` : ""}`;
      return `<g class="score-history-point comparison-hit" data-score-select="${escapeHtml(row._id)}" data-comparison-kind="query" data-comparison-id="${escapeHtml(row._id)}" role="button" tabindex="0" aria-label="${escapeHtml(label)}"><title>${escapeHtml(label)}</title>${scoreHistorySeries.map((series) => scoreHistoryValue(row[series.key]) === null ? "" : `<circle cx="${x(row._timestamp)}" cy="${ys(row[series.key])}" r="3.8" fill="${series.color}" stroke="white" stroke-width="1.2"/>`).join("") || `<circle cx="${x(row._timestamp)}" cy="${g.scoreBottom + 8}" r="4" fill="white" stroke="#8796a8"/>`}</g>`;
    }).join("");
    const pricePaths = ["xiaomi", "hstech"].map((asset) => priceSegments(view.market, asset).filter((part) => part.length > 1).map((part) => `<path class="comparison-price-line comparison-price-${asset}" d="${part.map((row, index) => `${index ? "L" : "M"}${x(row._timestamp).toFixed(2)},${yp(row[`${asset}_index`]).toFixed(2)}`).join(" ")}"/>`).join("")).join("");
    const pricePoints = view.market.map((row) => `<g class="comparison-hit" data-comparison-kind="market" data-comparison-id="${escapeHtml(row.date)}" role="button" tabindex="0" aria-label="查看 ${escapeHtml(row.date)} 收盘">${["xiaomi", "hstech"].map((asset) => row[`${asset}_index`] === null ? "" : `<circle class="comparison-dot-${asset}" cx="${x(row._timestamp)}" cy="${yp(row[`${asset}_index`])}" r="3.2"/>`).join("")}</g>`).join("");
    const breaks = view.rows.filter((row, index) => index > 0 && (row.break_before || !scoreHistorySameSegment(view.rows[index - 1], row) || scoreHistorySeries.some((series) => scoreHistoryMetricBreak(view.rows[index - 1], row, series.key))));
    const breakLines = breaks.map((row) => `<line class="score-history-boundary" x1="${x(row._timestamp)}" x2="${x(row._timestamp)}" y1="${g.scoreTop}" y2="${g.scoreBottom}"/>`).join("");
    active.clusters = [...clusterMarkers(view.events, view), ...clusterMarkers(view.markers, view)];
    const dateBands = unique(view.events.filter((item) => item._dateOnly).map((item) => item.date)).map((date) => {
      const start = Math.max(view.start, dateStart(date)), end = Math.min(view.end, dateStart(date) + DAY);
      return `<rect class="comparison-date-band" x="${x(start)}" y="${g.newsY - 7}" width="${Math.max(.5, x(end) - x(start))}" height="14"/>`;
    }).join("");
    const eventMarks = active.clusters.map((cluster) => {
      const news = cluster.items[0]._kind === "news", y = news ? g.newsY : g.modelY;
      const label = `${news ? "审阅新闻" : "模型调整"} ${cluster.items.length}项：${cluster.items.map((item) => item.title || item.model_version).join("；")}`;
      return `<g class="comparison-hit comparison-marker ${news ? "comparison-news-marker" : "comparison-model-marker"}" data-comparison-kind="cluster" data-comparison-id="${escapeHtml(cluster.id)}" tabindex="0" role="button" aria-label="${escapeHtml(label)}">${news ? `<circle cx="${cluster.x}" cy="${y}" r="10"/>` : `<rect x="${cluster.x - 10}" y="${y - 10}" width="20" height="20" rx="3"/>`}<text x="${cluster.x}" y="${y + 4}" text-anchor="middle">${cluster.items.length > 1 ? cluster.items.length : news ? "闻" : "模"}</text></g>`;
    }).join("");
    const times = view.start === view.end ? [view.start] : Array.from({ length: 5 }, (_, i) => view.start + (view.end - view.start) * i / 4);
    const ticks = times.map((stamp, index) => `<text x="${x(stamp)}" y="${g.height - 15}" text-anchor="${times.length === 1 ? "middle" : index === 0 ? "start" : index === times.length - 1 ? "end" : "middle"}">${escapeHtml(new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Hong_Kong", month: "2-digit", day: "2-digit", ...(view.end - view.start < DAY ? { hour: "2-digit", minute: "2-digit", hour12: false } : {}) }).format(new Date(stamp)))}</text>`).join("");
    el("scoreHistoryChart").innerHTML = `<svg viewBox="0 0 ${g.width} ${g.height}" role="group" aria-labelledby="comparisonChartTitle comparisonChartDescription"><title id="comparisonChartTitle">历次评分、小米与恒科价格、新闻和模型调整的共同时间轴</title><desc id="comparisonChartDescription">上轨评分0至100，下轨价格以首个共同有效收盘为100，量纲分开。按实际时间间隔绘制；圆形为审阅新闻，方形为模型调整，同类密集事件合并。数据缺失和评分口径变化断线。</desc><text class="comparison-track-label" x="${g.left}" y="15">评分 · 0–100</text>${scoreGrid}${breakLines}${scorePaths}${queryPoints}<text class="comparison-track-label" x="${g.left}" y="226">收盘价格 · 基准100${view.base ? ` · ${escapeHtml(view.base.date)}` : " · 缺共同基准日"}</text>${priceGrid}${allPrices.length ? `<line class="chart-baseline" x1="${g.left}" x2="${g.width - g.right}" y1="${yp(100)}" y2="${yp(100)}"/>` : `<text x="${g.left}" y="${g.priceTop + 45}">窗口缺少共同有效收盘，价格轨道不绘制。</text>`}${pricePaths}${pricePoints}<text class="comparison-lane-label" x="${g.left - 10}" y="${g.newsY + 4}" text-anchor="end">新闻</text><text class="comparison-lane-label" x="${g.left - 10}" y="${g.modelY + 4}" text-anchor="end">模型</text>${dateBands}<line class="chart-gridline" x1="${g.left}" x2="${g.width - g.right}" y1="${g.newsY}" y2="${g.newsY}"/><line class="chart-gridline" x1="${g.left}" x2="${g.width - g.right}" y1="${g.modelY}" y2="${g.modelY}"/>${eventMarks}<line id="comparisonCursor" class="chart-cursor" x1="${x(view.end)}" x2="${x(view.end)}" y1="${g.scoreTop}" y2="${g.modelY + 13}"/>${ticks}</svg>`;
    const missing = view.market.filter((row) => positive(row.xiaomi_close) === null || positive(row.hstech_close) === null).length;
    el("scoreHistoryChartNote").textContent = `共享真实时间轴（香港/北京时间），评分与价格使用不同纵轴；${view.base ? `价格 = 当日收盘 ÷ ${view.base.date} 各自收盘 × 100，不含分红。` : "暂无可用共同价格基准。"}${scoreHistoryFilters.range === "all" ? "全部时间的起点包含首查询配对的已完成收盘。" : "最近30天的图形基准与上方首末查询对照可能不同，各自日期已列明。"}${missing ? `${missing}个日期存在单边行情缺口，不补零或前填。` : ""}评分跨口径或测量修复处断线。圆点为审阅新闻，方块为模型调整；数字为近邻事件数。只有日期的新闻按日期带定位，不代表盘前已知。`;
    if (Number.isFinite(view.assessmentCutoff)) {
      el("scoreHistoryChartNote").textContent += ` 延期复盘：行情/评估截点 ${scoreHistoryTime(view.assessmentCutoff)}；价格轨道不延长或补到真实查询日，评分点仍按实际查询时间定位。这是评估截止，不是模型版本调整。`;
      if (view.assessmentCutoff >= view.start && view.assessmentCutoff <= view.end) {
        const cutoffMark = `<g class="comparison-assessment-cutoff"><title>行情/评估截点 ${escapeHtml(scoreHistoryTime(view.assessmentCutoff))}；不是模型版本变化</title><line class="score-history-boundary" x1="${x(view.assessmentCutoff)}" x2="${x(view.assessmentCutoff)}" y1="${g.priceTop}" y2="${g.priceBottom}"/><text x="${x(view.assessmentCutoff) - 4}" y="${g.priceBottom + 16}" text-anchor="end">评估截点</text></g>`;
        el("scoreHistoryChart").innerHTML = el("scoreHistoryChart").innerHTML.replace("</svg>", `${cutoffMark}</svg>`);
      }
    }
  }

  function sourceLink(url, label) {
    const valid = safeUrl(url);
    return valid ? `<a href="${escapeHtml(valid)}" target="_blank" rel="noreferrer">${escapeHtml(label)}</a>` : escapeHtml(label);
  }

  function renderEvidence(view) {
    const sources = Object.entries(view.evidence.price_sources || {}).map(([key, source]) => `<p><strong>${key === "xiaomi" ? "小米" : view.benchmark}</strong>：${sourceLink(source.source_url, source.name || "来源名称未记录")} · ${escapeHtml(source.symbol || "")} · ${escapeHtml(source.adjustment || "复权口径未记录")} · 抓取 ${escapeHtml(source.fetched_at || "时间未记录")}</p>`).join("");
    el("comparisonEvidence").innerHTML = `${sources}${unique([...(view.evidence.notes || []), ...(view.evidence.warnings || [])]).map((note) => `<p>${escapeHtml(note)}</p>`).join("")}<p>图中的查询价格是根据截至查询时已完成收盘重建的对照，不保证与当时保存输入一致。新闻为已审阅资料的事后回顾；首次获知时间未知时不补造。价格与评分的同向运动不构成因果或预测检验。</p>`;
    el("comparisonBenchmarkLegend").textContent = `${view.isProxy ? "恒科ETF代理" : "恒科指数"}：下轨基准100`;
    el("comparisonBenchmarkUnit").textContent = view.isProxy ? "恒科 ETF HKD" : "恒科 点";
    el("comparisonMarketRows").innerHTML = [...view.market].reverse().map((row) => `<tr><td><button class="score-history-row-button" data-comparison-kind="market" data-comparison-id="${escapeHtml(row.date)}">${escapeHtml(row.date)}</button></td><td>${positive(row.xiaomi_close) === null ? "缺失" : fixed(row.xiaomi_close)}</td><td>${positive(row.hstech_close) === null ? "缺失" : fixed(row.hstech_close)}</td><td>${row.xiaomi_index === null ? "—" : fixed(row.xiaomi_index)}</td><td>${row.hstech_index === null ? "—" : fixed(row.hstech_index)}</td></tr>`).join("");
    el("comparisonEventCount").textContent = `${view.events.length}条审阅新闻 · ${view.markers.length}次模型调整`;
    el("comparisonEventSelection").innerHTML = '<option value="">选择时间标记查看依据</option>' + [
      ["审阅新闻", view.events], ["模型调整", view.markers],
    ].filter(([, items]) => items.length).map(([label, items]) => `<optgroup label="${label}">${[...items].sort((a, b) => b._timestamp - a._timestamp).map((item) => `<option value="${escapeHtml(`${item._kind}:${item.id}`)}">${escapeHtml(item.date || scoreHistoryTime(item._timestamp, true))} · ${escapeHtml(item.title || item.model_version)}</option>`).join("")}</optgroup>`).join("");
  }

  function queryReadout(id) {
    if (!active) return "";
    const view = active.view, index = view.rows.findIndex((row) => row._id === id), row = view.rows[index];
    if (!row) return "查询不在当前窗口。";
    const query = view.queries.get(id), previous = previousComparableScoreRecord(view.rows, index), priorPrice = previous && view.queries.get(previous._id);
    const assessment = retrospectiveAssessment({ ...query, ...row });
    const assessmentNote = assessment ? `${assessment.headline}。${assessment.detail} ` : "";
    if (!query) return `${assessmentNote}查询 ${scoreHistoryTime(row._timestamp)}：没有可对齐的历史价格记录，不使用未来收盘。`;
    const price = `对照收盘 ${query.price_date || "未匹配"}：小米 ${positive(query.xiaomi_close) === null ? "缺失" : `HK$${fixed(query.xiaomi_close)}`}；${view.benchmark} ${positive(query.hstech_close) === null ? "缺失" : `${fixed(query.hstech_close)} ${view.isProxy ? "HKD" : "点"}`}`;
    const differences = previous ? `相较前次可比查询：长期逻辑 ${scoreHistoryRecordDelta(row, previous, "long_thesis_score")}，小米 ${percentText(percent(query.xiaomi_close, priorPrice?.xiaomi_close))}，恒科 ${percentText(percent(query.hstech_close, priorPrice?.hstech_close))}。` : "暂无前次可比查询。";
    return `${assessmentNote}查询 ${scoreHistoryTime(row._timestamp)}｜${price}。${differences} 当时保存输入：${query.recorded_market_date || "日期未记录"}，小米 ${positive(query.recorded_price) === null ? "价格未记录" : `HK$${fixed(query.recorded_price)}`}。对照价格为事后重建，不能认定为当时输入${query.lag_weekdays > 0 ? `；观測滞后 ${query.lag_weekdays} 个工作日` : ""}。`;
  }

  function marketReadout(row) {
    const view = active.view;
    return `${row.date} 收盘｜小米 ${positive(row.xiaomi_close) === null ? "缺失" : `HK$${fixed(row.xiaomi_close)}`}（基准100：${row.xiaomi_index === null ? "不可计算" : fixed(row.xiaomi_index)}）；${view.benchmark} ${positive(row.hstech_close) === null ? "缺失" : `${fixed(row.hstech_close)} ${view.isProxy ? "HKD" : "点"}`}（基准100：${row.hstech_index === null ? "不可计算" : fixed(row.hstech_index)}）。${view.base ? `相较基准日：小米 ${percentText(percent(row.xiaomi_close, view.base.xiaomi_close))}，恒科 ${percentText(percent(row.hstech_close, view.base.hstech_close))}。` : "无共同基准日。"}收盘完成时间保守按16:10（香港），不是盘中报价。`;
  }

  function moveCursor(timestamp) {
    if (!active || !Number.isFinite(timestamp)) return;
    const cursor = el("comparisonCursor");
    cursor?.setAttribute("x1", xAt(active.view, timestamp));
    cursor?.setAttribute("x2", xAt(active.view, timestamp));
  }

  function eventCard(item) {
    if (item._kind === "model") {
      const notes = unique([...(item.change_notes || []), ...(item.break_reasons || []), ...(item.measurement_change_notes || [])]);
      return `<article><div class="comparison-event-meta">模型调整记录 · ${escapeHtml(scoreHistoryTime(item._timestamp))}</div><h3>${escapeHtml(item.title || `模型 ${item.model_version || "版本未记录"}`)}</h3>${notes.map((note) => `<p>${escapeHtml(note)}</p>`).join("")}<p>标记首次留存该版本或口径的查询时点，不等于代码部署时间，也不把规则变化当作市场改善。</p>${active.view.rows.some((row) => row._id === item.run_id) ? `<button type="button" class="tab" data-comparison-kind="query" data-comparison-id="${escapeHtml(item.run_id)}">查看这次查询</button>` : '<p>对应查询不在当前筛选的评分样本中。</p>'}</article>`;
    }
    const discovery = item.discovered_at ? String(item.discovered_at).includes("T") ? scoreHistoryTime(item.discovered_at) : item.discovered_at : "未知";
    const labels = { research_body_read_not_reproduced: "研究原文已读 · 未独立复现", primary_reporting_read: "记者稿正文已读", market_data_cross_checked: "行情数据已交叉核验", official_document_read: "官方文件已读" };
    const supporting = (item.supporting_source_urls || []).map((url, index) => sourceLink(url, `补充来源${index + 1}`)).join(" · ");
    return `<article><div class="comparison-event-meta">事件日期 ${escapeHtml(item.date || "未知")} · 发现/补录 ${escapeHtml(discovery)}</div><h3>${sourceLink(item.source_url, item.title || "审阅事件")}</h3><p>${escapeHtml(item.summary || "摘要未记录")}</p>${item.investment_implication ? `<p><strong>研究含义：</strong>${escapeHtml(item.investment_implication)}</p>` : ""}<p class="comparison-knowledge-note">事后回顾标记${item._dateOnly ? "；仅有日期，不代表盘前已知" : ""}。首次获知/补录时间与发生日期不同，不能假设当时评分已经采用这条新闻；时间相邻不等于新闻导致涨跌。</p><p>${escapeHtml(labels[item.verification_status] || "保留原审阅证据，详见下方已核验事件章节")}${supporting ? ` · ${supporting}` : ""}</p></article>`;
  }

  function choose(kind, id) {
    if (!active) return false;
    const view = active.view;
    if (kind === "query") {
      if (!view.rows.some((row) => row._id === id)) return false;
      selectScoreHistoryRecord(id);
      return true;
    }
    if (kind === "market") {
      const row = view.market.find((item) => item.date === id);
      if (!row) return false;
      selection = { kind, id };
      el("comparisonReadout").textContent = marketReadout(row);
      el("comparisonEventDetail").innerHTML = "";
      el("comparisonEventSelection").value = "";
      moveCursor(row._timestamp);
      return true;
    }
    const items = kind === "cluster" ? active.clusters.find((cluster) => cluster.id === id)?.items : [...view.events, ...view.markers].filter((item) => item._kind === kind && String(item.id) === id);
    if (!items?.length) return false;
    selection = { kind: items[0]._kind, id: String(items[0].id) };
    el("comparisonEventSelection").value = `${selection.kind}:${selection.id}`;
    el("comparisonEventDetail").innerHTML = items.map(eventCard).join("");
    el("comparisonReadout").textContent = `${items.length > 1 ? `${items.length}项近邻标记：` : "时间标记："}${items.map((item) => `${item.date || scoreHistoryTime(item._timestamp)} ${item.title || item.model_version}`).join("；")}。只作时间对照，不作因果归因。`;
    moveCursor(items[0]._timestamp);
    return true;
  }

  function syncQuery(id) {
    if (!active) return;
    const row = active.view.rows.find((item) => item._id === id);
    if (!row) return;
    selection = { kind: "query", id };
    el("comparisonReadout").textContent = queryReadout(id);
    el("comparisonEventDetail").innerHTML = "";
    el("comparisonEventSelection").value = "";
    moveCursor(row._timestamp);
  }

  function render(snapshot, rows) {
    const view = buildView(snapshot, rows, scoreHistoryFilters);
    if (!view) {
      active = null; selection = null;
      el("comparisonPanel").hidden = true;
      el("comparisonSummary").hidden = true;
      return false;
    }
    active = { view, clusters: [] };
    el("comparisonPanel").hidden = false;
    renderSummary(view); renderChart(view); renderEvidence(view);
    return true;
  }

  function inspectTarget(event, select) {
    const target = event.target.closest("[data-comparison-kind]");
    if (!target || !active) return;
    const { comparisonKind: kind, comparisonId: id } = target.dataset;
    if (select) { choose(kind, id); return; }
    if (kind === "query") el("comparisonReadout").textContent = queryReadout(id);
    else if (kind === "market") { const row = active.view.market.find((item) => item.date === id); if (row) el("comparisonReadout").textContent = marketReadout(row); }
    else if (kind === "cluster") { const cluster = active.clusters.find((item) => item.id === id); if (cluster) el("comparisonReadout").textContent = `${cluster.items.map((item) => `${item.date || scoreHistoryTime(item._timestamp)} ${item.title || item.model_version}`).join("；")}。点击或按回车查看依据。`; }
  }

  [el("scoreHistoryChart"), el("comparisonPanel")].forEach((container) => {
    container?.addEventListener("click", (event) => inspectTarget(event, true));
    container?.addEventListener("keydown", (event) => { if (["Enter", " "].includes(event.key) && event.target.closest("[data-comparison-kind]")) { event.preventDefault(); inspectTarget(event, true); } });
    container?.addEventListener("pointerover", (event) => inspectTarget(event, false));
    container?.addEventListener("focusin", (event) => inspectTarget(event, false));
  });
  el("comparisonEventSelection")?.addEventListener("change", (event) => {
    const position = event.target.value.indexOf(":");
    if (position > 0) choose(event.target.value.slice(0, position), event.target.value.slice(position + 1));
  });
  window.XiaomiComparison = { render, syncQuery, getSelection: () => selection ? { ...selection } : null,
    restoreSelection: (value) => value && ["query", "market", "news", "model"].includes(value.kind) && typeof value.id === "string" ? choose(value.kind, value.id) : false,
    buildView, priceSegments, clusterMarkers, windowComparison };
})();
