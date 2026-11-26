/* The JSON schema below is also read by export_html.py: one audited allowlist. */
(function (root) {
  "use strict";
  const SHARE_SCHEMA = /* SHARE_SCHEMA_START */
{
  "Snapshot":{"fields":"run_id run_date generated_at collection_started_at assessment_as_of report_kind","objects":{"scores":"Scores","investment_model":"Model","price_metrics":"Prices","market_history":"History","outlook":"Outlook","reviewed_evidence":"Evidence","public_financial":"Financial","public_valuation_assumptions":"Assumptions","score_history":"ScoreHistory","comparison_history":"Comparison","reference_changes":"ReferenceChanges"},"arrays":{"classified_news":"News","github_repos":"Repo","source_statuses":"Source"}},
  "ReferenceChanges":{"fields":"previous_date current_date","arrays":{"rows":"ReferenceRow"}},
  "ReferenceRow":{"fields":"group label before after unit change note focus"},
  "Source":{"fields":"name status fetched_at optional note","urls":"source_url"},
  "News":{"fields":"title source published_at","urls":"link","objects":{"tags":"Tags"}},
  "Tags":{"arrays":{"xiaomi_capability":"scalar","tesla_success":"scalar","technology_flow":"scalar","risk":"scalar"}},
  "Repo":{"objects":{"payload":"RepoPublic"}},
  "RepoPublic":{"fields":"pushed_at full_name stargazers_count forks_count","urls":"html_url"},
  "Module":{"fields":"available score coverage_pct","arrays":{"missing_fields":"scalar","notes":"scalar"}},
  "Modules":{"objects":{"hstech_cycle":"Module","core_devices":"Module","ecosystem_aiot":"Module","ev_manufacturing":"Module","ai_cloud_models":"Module","vla_data_loop":"Module","supply_chain":"Module","tesla_v3_readthrough":"Module","fundamentals":"Module","risk":"Module","robotics_signal":"Module","technology_flow":"Module","tesla_readthrough":"Module","valuation_window":"Module"}},
  "Weights":{"fields":"hstech_cycle core_devices ecosystem_aiot ev_manufacturing ai_cloud_models vla_data_loop supply_chain tesla_v3_readthrough"},
  "Scores":{"fields":"long_thesis_score risk_score confidence stance","objects":{"modules":"Modules"}},
  "Model":{"fields":"version composite_score risk_score confidence confidence_label score_note stance financial_as_of model_as_of pillar_weight_coverage_pct","objects":{"financial_coverage":"Module","risk_coverage":"Module","pillars":"Modules","weights":"Weights","market_freshness":"Freshness","cycle":"Cycle","valuation":"Valuation","tesla_v3_benchmark":"V3"},"arrays":{"alerts":"Alert","narrative_chain":"Narrative"}},
  "Freshness":{"fields":"as_of core_current calendar_note","objects":{"markets":"MarketFreshness"}},
  "MarketFreshness":{"objects":{"xiaomi":"MarketStatus","hstech":"MarketStatus","tesla":"MarketStatus"}},
  "MarketStatus":{"fields":"status quote_date expected_last_completed_weekday weekday_lag"},
  "Cycle":{"fields":"phase score is_proxy aligned_days beta_60d correlation_60d hstech_drawdown_pct hstech_return_20d_pct hstech_return_60d_pct xiaomi_relative_20d_pct xiaomi_relative_60d_pct","arrays":{"notes":"scalar"}},
  "Valuation":{"fields":"available coverage_pct method capital_bridge_method current_price_hkd diluted_shares_billion fx_hkd_per_rmb fx_is_fallback","objects":{"revenue_reconciliation":"Reconciliation","run_rate_revenue_rmb_billion":"Segments","scenarios":"Scenarios"},"arrays":{"warnings":"scalar"}},
  "Reconciliation":{"fields":"group_quarter_revenue_rmb_billion modeled_quarter_revenue_rmb_billion unmodeled_core_quarter_revenue_rmb_billion unmodeled_group_quarter_revenue_rmb_billion unmodeled_valuation_policy"},
  "Segments":{"fields":"ai_other internet_services iot_lifestyle smart_ev smartphones"},
  "Scenarios":{"objects":{"bear":"Scenario","base":"Scenario","bull":"Scenario"}},
  "Scenario":{"fields":"capital_bridge_rmb_billion equity_value_rmb_billion per_share_hkd vs_current_price_pct capital_resource_haircut","objects":{"multiples":"Segments","segment_values_rmb_billion":"Segments"}},
  "Assumptions":{"objects":{"valuation":"AssumptionValuation"}},
  "AssumptionValuation":{"objects":{"scenarios":"Scenarios"}},
  "Narrative":{"fields":"layer evidence_level available status kpi next_proof coverage_pct","arrays":{"missing_fields":"scalar"}},
  "V3":{"fields":"score met_count total_count as_of official_status_cn official_stage","arrays":{"milestones":"Milestone","official_sources":"url"}},
  "Milestone":{"fields":"id met label evidence","urls":"source_url"},
  "Alert":{"fields":"date detail event_id level title"},
  "Prices":{"objects":{"xiaomi":"Price","hstech":"Price","tesla":"Price"}},
  "Price":{"fields":"above_sma20 above_sma200 above_sma50 available avg_volume_65 bars currency date_basis distance_from_52w_low_pct drawdown_from_52w_high_pct high_52w_close history_available last_close last_date last_volume low_52w_close price_position_52w quote_session quote_time quote_time_text regular_market_price regular_market_time return_20d_pct return_60d_pct sma20 sma200 sma50 volume_ratio_65d","arrays":{"notes":"scalar"}},
  "History":{"arrays":{"xiaomi":"Bar","hstech":"Bar","tesla":"Bar"}},
  "Bar":{"fields":"date open high low close volume turnover_hkd"},
  "Outlook":{"fields":"as_of summary","objects":{"today":"Today","technical":"Technical","report_comparison":"ReportComparison"},"arrays":{"horizons":"Horizon","scenarios":"OutlookScenario","limitations":"scalar"}},
  "Today":{"fields":"change_pct close high hstech_change_pct hstech_return_5d_pct label low market_date open phase previous_close return_5d_pct volume volume_ratio"},
  "Technical":{"fields":"above_sma20 above_sma200 above_sma50 atr14 resistance20 resistance60 rsi14 sma20 sma200 sma50 support20 support60"},
  "Horizon":{"fields":"assessment downside_trigger label upside_trigger"},
  "OutlookScenario":{"fields":"condition implication name"},
  "ReportComparison":{"fields":"from to comparison_date latest_date previous_date xiaomi_return_pct hstech_return_pct relative_return_pp method label"},
  "Financial":{"fields":"adjusted_net_profit_rmb_billion adjusted_net_profit_yoy_pct advertising_revenue_rmb_billion ai_assistant_mau_million ai_assistant_mau_yoy_pct ai_investment_plan_usd_billion ai_other_revenue_rmb_billion aiot_connected_devices_million aiot_connected_devices_yoy_pct aiot_users_5plus_devices_million aiot_users_5plus_devices_yoy_pct as_of capex_rmb_billion cash_and_equivalents_rmb_billion cash_resources_rmb_billion cloud_paid_product_verified cloud_standalone_revenue_verified diluted_shares_billion global_mau_million group_gross_margin_pct group_revenue_rmb_billion group_revenue_yoy_pct internet_services_gross_margin_pct internet_services_revenue_rmb_billion iot_lifestyle_gross_margin_pct iot_lifestyle_revenue_rmb_billion iot_lifestyle_revenue_yoy_pct mi_home_app_mau_million mi_home_app_mau_yoy_pct mimo_token_observation_window mimo_v25_weekly_tokens_trillion operating_cash_flow_rmb_billion period period_end premium_smartphone_mix_china_pct premium_6000plus_market_share_china_pct rd_expense_rmb_billion rd_expense_yoy_pct reviewed_at robot_factory_best_task_success_pct robot_factory_metric_scope robot_factory_other_task_success_floor_pct robotics_1_posttraining_hours robotics_1_pretraining_hours robotics_external_revenue_verified share_buyback_executed_2026_hkd_billion share_buyback_program_hkd_billion share_count_basis smart_ev_ai_new_initiatives_gross_margin_pct smart_ev_ai_new_initiatives_operating_loss_q1_rmb_billion smart_ev_ai_new_initiatives_operating_loss_prior_rmb_billion smart_ev_comparison_period smart_ev_ai_new_initiatives_operating_loss_rmb_billion smart_ev_ai_new_initiatives_revenue_rmb_billion smart_ev_ai_new_initiatives_revenue_yoy_pct smart_ev_deliveries smart_ev_deliveries_yoy_pct smart_ev_revenue_rmb_billion smartphone_aiot_gross_margin_pct smartphone_aiot_revenue_rmb_billion smartphone_asp_rmb smartphone_asp_yoy_pct smartphone_gross_margin_pct smartphone_revenue_rmb_billion smartphone_shipments_million smartphone_shipments_yoy_note smartphone_shipments_yoy_omdia_pct smartphone_shipments_yoy_pct source_note total_borrowings_rmb_billion tws_global_rank wearable_bands_global_rank","arrays":{"source_urls":"url"}},
  "Evidence":{"fields":"reviewed_at financial_period baseline_reviewed_at previous_reviewed_at","objects":{"metric_notes":"MetricNotes","refresh_review":"Review"},"arrays":{"events":"Event","scope_notes":"scalar","monitor_alerts":"Alert","review_history":"Review","market_observation_history":"MarketObservation"}},
  "Event":{"fields":"id date occurred_at published_at publication_date published_date discovered_at date_precision discovery_precision title summary investment_implication source_type verification_status knowledge_status retrospective observed_month observed_date planned_rollout_start superseded_by metric observation_window reported_lower_bound pengcheng_deliveries_lower_bound total_deliveries_lower_bound updated_at access_note","urls":"source_url official_support_url supporting_source","arrays":{"supporting_source_urls":"url","corroborating_source_urls":"url","supporting_sources":"SupportingSource"}},
  "SupportingSource":{"fields":"title source_type verification_status note accessed_at published_at","urls":"url source_url"},
  "Review":{"fields":"checked_at window window_label comparison_date recent_events_since mode summary reviewed_at","objects":{"comparison":"ReportComparison"},"arrays":{"limitations":"scalar","analysis_sections":"AnalysisSection","session_comparison":"SessionComparison","reviewed_sources":"ReviewedSource","excluded_or_older_items":"OlderItem"}},
  "AnalysisSection":{"fields":"title body"},
  "SessionComparison":{"fields":"date xiaomi_close hstech_close xiaomi_change_pct hstech_change_pct xiaomi_return_pct hstech_return_pct relative_return_pp xiaomi_volume hstech_volume volume volume_ratio_previous_20"},
  "ReviewedSource":{"fields":"result title source_type verification_status","urls":"url source_url"},
  "OlderItem":{"fields":"date observed_date note status title","urls":"source_url"},
  "MarketObservation":{"fields":"symbol","objects":{"observation":"Observation"}},
  "Observation":{"fields":"date close change change_pct previous_close open high low volume volume_unit turnover turnover_hkd quote_time source observed_at currency units note market_phase price_unit primary_series_verification reviewed_at source_observed_at source_time_note turnover_hkd_approximate turnover_source verification_status volume_note volume_other_source volume_other_source_approximate volume_secondary_exact volume_secondary_source volume_source volume_vendor_1_approximate volume_vendor_2 volume_approximate reported_volume_approximate reported_volume_unit","urls":"source_url","objects":{"conflicting_vendor_observation":"Observation"},"arrays":{"source_urls":"url","notes":"scalar"}},
  "Retail":{"fields":"measure note observed_month verification_status xiaomi_units","urls":"source_url"},
  "MetricNotes":{"fields":"ai_investment_plan ai_other_revenue buyback_baseline cash_resources cloud event_market_attribution financial_freshness latest_hstech_close latest_xiaomi_close mimo_tokens mimo_v26_release robot_factory_success september_deliveries share_count smartphone_shipments tesla_v3_status vla_data wearable_rank","objects":{"q2_financial_raw":"RawFinancial","august_auto_retail":"Retail"}},
  "RawFinancial":{"fields":"adjusted_net_profit adjusted_net_profit_yoy_pct capex cash_and_equivalents cash_resources_rounded ev_segment_other_related_revenue_including_ai_rounded gross_profit group_gross_margin_pct internet_services_gross_margin_pct internet_services_revenue iot_lifestyle_gross_margin_pct iot_lifestyle_revenue net_operating_cash_flow observed_period_end published_at q2_weighted_average_diluted_shares_billion rd_expense revenue revenue_yoy_pct smart_ev_ai_new_initiatives_gross_margin_pct smart_ev_ai_new_initiatives_operating_loss_rounded smart_ev_ai_new_initiatives_revenue smart_ev_deliveries_units smart_ev_deliveries_yoy_pct smart_ev_revenue_rounded smartphone_asp_rmb smartphone_asp_yoy_pct smartphone_gross_margin_pct smartphone_revenue smartphone_shipments_million smartphone_shipments_yoy_pct total_borrowings units","urls":"source_url"},
  "ScoreHistory":{"fields":"schema_version day_count record_count","arrays":{"records":"ScoreRecord","notes":"scalar","warnings":"scalar"}},
  "ScoreRecord":{"fields":"break_before comparable_group_id confidence financial_as_of financial_period generated_at assessment_as_of report_kind long_thesis_score market_date measurement_revision methodology_key model_version price provenance reconciled_conflict risk_score run_date run_id scoring_basis segment_id version_changed","objects":{"metric_segment_ids":"MetricSegments","pillars":"Modules","source_health":"SourceHealth"},"arrays":{"break_reasons":"scalar","change_notes":"scalar","measurement_break_metrics":"scalar","measurement_change_notes":"scalar","metric_breaks":"scalar"}},
  "MetricSegments":{"fields":"confidence long_thesis_score risk_score"},
  "SourceHealth":{"fields":"core_current","objects":{"counts":"Counts","markets":"MarketFreshness"}},
  "Counts":{"fields":"ok ok_fallback ok_cached ok_latest_only missing error optional_missing stale partial"},
  "Comparison":{"fields":"schema_version as_of market_timezone","objects":{"price_sources":"PriceSources"},"arrays":{"market_sessions":"MarketSession","query_points":"QueryPoint","events":"Event","model_markers":"ModelMarker","notes":"scalar","warnings":"scalar"}},
  "PriceSources":{"objects":{"xiaomi":"PriceSource","hstech":"PriceSource"}},
  "PriceSource":{"fields":"name fetched_at adjustment symbol is_proxy","urls":"source_url"},
  "MarketSession":{"fields":"date close_at close_at_basis xiaomi_close hstech_close xiaomi_segment_id hstech_segment_id","arrays":{"gap_before_weekdays":"scalar"}},
  "QueryPoint":{"fields":"run_id generated_at assessment_as_of report_kind query_date_hkt completed_session_cutoff price_date lag_calendar_days lag_weekdays xiaomi_close hstech_close alignment_status recorded_market_date recorded_price"},
  "ModelMarker":{"fields":"id run_id generated_at date model_version title comparable_group_id segment_id","arrays":{"change_notes":"scalar","break_reasons":"scalar","metric_breaks":"scalar","measurement_change_notes":"scalar"}},
  "ViewState":{"fields":"schema_version historySessions currentNewsFilter scoreHistorySelectedId referenceGroup","objects":{"scoreHistoryFilters":"Filters","comparisonSelection":"Selection"}},
  "Filters":{"fields":"range basis frequency"},
  "Selection":{"fields":"kind id"}
}
/* SHARE_SCHEMA_END */;

  const ASSETS = ["/index.html", "/styles.css", "/comparison.js", "/app.js", "/share-export.js"];
  const CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'";
  const NOTICE = "完整公开研究数据与全部查询记录均已包含，筛选仅决定初始视图，接收方可重新筛选；自动新闻与已核验事件仍分别标注。不含私有持仓、本地配置或原始错误响应。离线文件不自动联网；点击公开来源链接才会打开网页。";

  function safeUrl(value) {
    if (typeof value !== "string") return "";
    try {
      const url = new URL(value);
      const host = url.hostname.toLowerCase();
      const privateHost = host === "localhost" || host.endsWith(".localhost") || host.endsWith(".local") || host === "[::1]" || /^(127\.|0\.|10\.|192\.168\.|169\.254\.|172\.(?:1[6-9]|2\d|3[01])\.)/.test(host);
      if (!["http:", "https:"].includes(url.protocol) || url.username || url.password || !host || privateHost) return "";
      // Source links keep public locators only, never access tokens or arbitrary state.
      for (const key of [...url.searchParams.keys()]) {
        const marketParam = key === "param" && url.hostname === "web.ifzq.gtimg.cn" && url.pathname === "/appstock/app/hkfqkline/get" && /^hk(?:\d{5}|HSTECH),day,\d{0,8},\d{0,8},\d{1,4},(?:qfq|hfq)?$/.test(url.searchParams.get(key));
        const closeReportId = key === "contentid" && url.hostname === "www.capitalfutures.com.tw" && url.pathname === "/zh-tw/financial/breakingnewsarticle" && url.searchParams.getAll(key).length === 1 && /^c[0-9]{11}$/.test(url.searchParams.get(key));
        const teslaParam = key === "param" && url.hostname === "web.ifzq.gtimg.cn" && ["/appstock/app/fqkline/get", "/appstock/app/usfqkline/get"].includes(url.pathname) && url.searchParams.getAll(key).length === 1 && url.searchParams.get(key) === "usTSLA.OQ,day,,,320,qfq";
        if (!marketParam && !teslaParam && !closeReportId && !/^(id|product_id|cfrom|symbol|ticker|page|lang|locale|q|p)$/i.test(key)) url.searchParams.delete(key);
      }
      url.hash = "";
      return url.href;
    } catch { return ""; }
  }

  function scalar(value) {
    if (value === null || typeof value === "boolean") return value;
    if (typeof value === "number") return Number.isFinite(value) ? value : null;
    if (typeof value !== "string") return null;
    return value
      .replace(/(?:file:\/\/|\/(?:Users|home|private|tmp|var)\/|[A-Za-z]:\\)[^\s<>"']+/g, "[本地路径已移除]")
      .replace(/\b(?:Bearer\s+\S+|(?:api[_-]?key|access[_-]?token|password|secret|authorization)\s*[:=]\s*\S+)/gi, "[敏感信息已移除]")
      .replace(/https?:\/\/[^\s<>"']+/g, (url) => safeUrl(url));
  }

  function project(value, type) {
    if (type === "scalar") return scalar(value);
    if (type === "url") return safeUrl(value);
    if (value === null) return null;
    if (!value || typeof value !== "object" || Array.isArray(value)) return {};
    const schema = SHARE_SCHEMA[type], out = {};
    for (const key of (schema.fields || "").split(" ").filter(Boolean)) if (Object.hasOwn(value, key)) out[key] = scalar(value[key]);
    for (const key of (schema.urls || "").split(" ").filter(Boolean)) if (Object.hasOwn(value, key)) out[key] = safeUrl(value[key]);
    for (const [key, child] of Object.entries(schema.objects || {})) if (Object.hasOwn(value, key)) out[key] = project(value[key], child);
    for (const [key, child] of Object.entries(schema.arrays || {})) if (Array.isArray(value[key])) out[key] = value[key].map((item) => project(item, child));
    return out;
  }

  function publicPayload(snapshot) {
    if (!snapshot || typeof snapshot !== "object") throw new Error("报告尚未加载完成，请稍后重试。");
    const input = { ...snapshot,
      public_financial: snapshot.public_financial || snapshot.config?.manual_financial_snapshot || {},
      public_valuation_assumptions: snapshot.public_valuation_assumptions || snapshot.config?.investment_model || {},
      source_statuses: (snapshot.source_statuses || []).filter((s) => !String(s.name || "").startsWith("a_share")),
    };
    const clean = project(input, "Snapshot"), counts = {};
    for (const item of clean.source_statuses || []) counts[item.status] = (counts[item.status] || 0) + 1;
    return { snapshot: clean, source_counts: counts };
  }

  function viewState(value) {
    const clean = project(value || {}, "ViewState");
    clean.schema_version = 1;
    return clean;
  }

  function json(value) {
    return JSON.stringify(value).replace(/</g, "\\u003c").replace(/>/g, "\\u003e").replace(/&/g, "\\u0026").replace(/\u2028/g, "\\u2028").replace(/\u2029/g, "\\u2029");
  }
  function script(value) { return String(value).replace(/<\/script/gi, "<\\/script"); }
  function htmlText(value) { return String(value).replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])); }
  function formatShareTime(value) {
    if (!value) return "未记录";
    if (typeof value === "string" && !/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value)) return "时间缺少时区";
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) return "时间格式未识别";
    return `${new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(parsed).replaceAll("/", "-")}（北京时间）`;
  }

  function buildHtml(assets, snapshot, state, exportedAt = new Date().toISOString()) {
    for (const name of ASSETS) if (typeof assets[name] !== "string") throw new Error("缺少离线资源，请重新生成最新版报告。");
    const payload = publicPayload(snapshot), selected = viewState(state);
    const metadata = { schema_version: 1, exported_at: exportedAt, data_generated_at: payload.snapshot.generated_at || null, assessment_as_of: payload.snapshot.assessment_as_of || null, report_kind: payload.snapshot.report_kind || null, full_dataset: true, notice: NOTICE };
    const boot = `<script>window.XIAOMI_SNAPSHOT_PAYLOAD=${json(payload)};window.XIAOMI_VIEW_STATE=${json(selected)};window.XIAOMI_SHARE_METADATA=${json(metadata)};window.XIAOMI_SHARE_ASSETS=${json(assets)};</script>`;
    let html = assets["/index.html"];
    html = html.replace(/<link\s+rel=["']stylesheet["']\s+href=["']\/styles\.css["']\s*\/?\s*>/i, () => `<style>${assets["/styles.css"].replace(/<\/style/gi, "<\\/style")}</style>`);
    for (const path of ASSETS.filter((name) => name.endsWith(".js"))) {
      const tag = `<script src="${path}"></script>`;
      if (!html.includes(tag)) throw new Error(`报告模板缺少必需资源 ${path}`);
      html = html.replace(tag, () => `${path === "/comparison.js" ? boot : ""}<script>${script(assets[path])}</script>`);
    }
    html = html.replace(/<head([^>]*)>/i, (match) => `${match}<meta http-equiv="Content-Security-Policy" content="${CSP}">`);
    const assessmentNotice = metadata.report_kind === "retrospective_close_review" ? `延期收盘复盘（非当日实时判断） · 行情/评估截点 ${htmlText(formatShareTime(metadata.assessment_as_of))}<br>` : "";
    const observed = payload.snapshot.price_metrics;
    const marketNotice = observed ? "行情日期：" + [["xiaomi","小米"],["hstech","恒科"],["tesla","Tesla（美东）"]].map(([asset,label])=>label+" "+htmlText(observed[asset]?.last_date || "未取得")).join(" · ")+"<br>" : "";
    html = html.replace(/<body([^>]*)>/i, (match) => `${match}<aside role="note" style="padding:12px 24px;background:#eef6f5;color:#183934;font-size:13px">${assessmentNotice}${marketNotice}离线分享快照 · 数据生成 ${htmlText(formatShareTime(metadata.data_generated_at))} · 导出 ${htmlText(formatShareTime(exportedAt))}<br>${NOTICE}</aside>`);
    // All runtime assets must be inline; fail closed if the template grows a remote dependency.
    let externalScript = false;
    const resourceMarkup = html.replace(/<script\b([^>]*)>[\s\S]*?<\/script\s*>/gi, (_, attributes) => { if (/\bsrc\s*=/i.test(attributes)) externalScript = true; return ""; }).replace(/<style\b[^>]*>[\s\S]*?<\/style\s*>/gi, "");
    if (externalScript || /<(?:script|iframe|img|video|audio|source)\b[^>]*\bsrc\s*=|<link\b/i.test(resourceMarkup)) throw new Error("模板含未打包资源，已停止导出。");
    return html;
  }

  async function loadAssets(env = root) {
    if (env.XIAOMI_SHARE_ASSETS) return env.XIAOMI_SHARE_ASSETS;
    if (!env.location || !["http:", "https:"].includes(env.location.protocol)) throw new Error("旧版离线报告缺少打包资源，请从更新后的网页版导出。");
    const pairs = await Promise.all(ASSETS.map(async (path) => {
      const response = await env.fetch(path, { cache: "no-store", credentials: "same-origin", redirect: "error" });
      if (!response.ok) throw new Error("离线资源读取失败，请重试或重新生成报告。");
      return [path, await response.text()];
    }));
    return Object.fromEntries(pairs);
  }

  let restored = false;
  function restore() {
    if (restored || !root.XIAOMI_VIEW_STATE || !root.XiaomiReportShare?.getSnapshot?.()) return;
    const apply = root.XiaomiReportShare.restoreViewState || root.XiaomiReportShare.applyViewState;
    if (apply) { apply(viewState(root.XIAOMI_VIEW_STATE)); restored = true; }
  }
  function install() {
    const button = root.document?.getElementById("export-share"), status = root.document?.getElementById("export-share-status");
    if (!button || button.dataset.shareInstalled) return;
    button.dataset.shareInstalled = "true";
    if (status) status.textContent = root.XIAOMI_SHARE_METADATA ? "离线快照已就绪，可重新筛选或再次导出。" : "导出完整公开数据及当前筛选，可直接分享 HTML 文件。";
    button.addEventListener("click", async () => {
      button.disabled = true;
      if (status) status.textContent = "正在打包完整公开报告…";
      try {
        const api = root.XiaomiReportShare;
        const snapshot = api?.getSnapshot?.() || api?.getPayload?.()?.snapshot || root.XIAOMI_SNAPSHOT_PAYLOAD?.snapshot;
        // Capture snapshot and view together before awaiting assets; never refresh data here.
        const payload = publicPayload(snapshot), state = viewState(api?.getViewState?.());
        const html = buildHtml(await loadAssets(), payload.snapshot, state);
        const blob = new root.Blob([html], { type: "text/html;charset=utf-8" });
        const href = root.URL.createObjectURL(blob), anchor = root.document.createElement("a");
        anchor.href = href;
        anchor.download = `xiaomi-share-${String(payload.snapshot.run_date || "snapshot").replace(/[^0-9-]/g, "") || "snapshot"}.html`;
        root.document.body.appendChild(anchor); anchor.click(); anchor.remove();
        root.setTimeout(() => root.URL.revokeObjectURL(href), 30000);
        if (status) status.textContent = "已生成下载：完整公开数据已包含，当前筛选会保留；导出没有更新行情。";
      } catch (error) {
        // Do not surface raw response bodies, local paths, or credentials in UI/downloads.
        if (status) status.textContent = "导出未完成。请确认报告已加载且资源可用，再重试。";
      } finally { button.disabled = false; }
    });
    restore();
  }
  const api = { SHARE_SCHEMA, ASSETS, CSP, NOTICE, safeUrl, project, publicPayload, viewState, formatShareTime, buildHtml, loadAssets, restore, install };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.XiaomiShareExporter = api;
  if (root.document) {
    install();
    root.document.addEventListener?.("DOMContentLoaded", () => { install(); restore(); });
    root.addEventListener?.("dashboard-ready", restore);
  }
})(typeof window !== "undefined" ? window : globalThis);
