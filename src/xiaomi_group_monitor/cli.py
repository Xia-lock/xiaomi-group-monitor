from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import uuid
from pathlib import Path
from typing import Any

from .config import discover_project_root, ensure_project_dirs, load_config
from .investment_model import build_deep_investment_model
from .outlook import build_outlook
from .score_history import build_score_history
from .comparison_history import build_comparison_history
from .export_html import export_html
from .reporting import render_daily_report
from .scoring import (
    calculate_a_share_watchlist_metrics,
    calculate_price_metrics,
    classify_news,
)
from .sources import (
    fetch_a_share_history,
    fetch_a_share_quotes,
    fetch_a_share_sector_info,
    fetch_cny_hkd_rate,
    fetch_github_repo,
    fetch_google_news_rss,
    fetch_hstech_benchmark,
    fetch_official_url,
    fetch_yahoo_chart,
)
from .storage import init_db, persist_run, preserve_latest_run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="xiaomi-monitor",
        description="Xiaomi Group long-term thesis monitor.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="Project root. Defaults to discovery from current directory.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="Create folders and SQLite schema.")
    sub.add_parser("health-check", help="Check data-source availability and project paths.")
    daily = sub.add_parser("run-daily", help="Fetch sources, score the thesis, and write a daily report.")
    daily.add_argument("--core-only", action="store_true", help="Skip unrelated A-share holdings for Xiaomi-only output.")
    sub.add_parser("export-html", help="Export latest snapshot as a standalone web result.")
    sub.add_parser("show-latest", help="Print the latest report path and summary.")
    serve = sub.add_parser("serve", help="Open a local web dashboard.")
    serve.add_argument("--host", default="127.0.0.1", help="Host to bind. Defaults to 127.0.0.1.")
    serve.add_argument("--port", type=int, default=8765, help="Preferred port. Defaults to 8765.")
    serve.add_argument("--no-open", action="store_true", help="Do not open the browser automatically.")
    args = parser.parse_args(argv)

    root = args.root.resolve() if args.root else discover_project_root()
    if args.command == "init":
        return cmd_init(root)
    if args.command == "health-check":
        return cmd_health_check(root)
    if args.command == "run-daily":
        return cmd_run_daily(root, core_only=args.core_only)
    if args.command == "export-html":
        snapshot = json.loads((root / "output/json/latest.json").read_text(encoding="utf-8"))
        print(export_html(root, snapshot))
        return 0
    if args.command == "show-latest":
        return cmd_show_latest(root)
    if args.command == "serve":
        from .web_server import run_server

        return run_server(root, host=args.host, port=args.port, open_browser=not args.no_open)
    parser.error("unknown command")
    return 2


def cmd_init(root: Path) -> int:
    ensure_project_dirs(root)
    db_path = init_db(root)
    print(json.dumps({"status": "ok", "root": str(root), "db": str(db_path)}, ensure_ascii=False))
    return 0


def cmd_health_check(root: Path) -> int:
    ensure_project_dirs(root)
    config = load_config(root)
    checks: list[dict[str, Any]] = []
    for rel in ["config/watchlist.json", "src/xiaomi_group_monitor/cli.py"]:
        path = root / rel
        checks.append({"name": f"path:{rel}", "status": "ok" if path.exists() else "missing"})
    xiaomi_symbol = config["company"]["yahoo_symbol"]
    tsla_symbol = config["benchmarks"][0]["symbol"]
    hstech_config = (config.get("investment_model") or {}).get("hstech_benchmark") or {}
    for result in [
        fetch_yahoo_chart(xiaomi_symbol, lookback="1mo", cache_dir=root / "data" / "cache"),
        fetch_yahoo_chart(tsla_symbol, lookback="1mo", cache_dir=root / "data" / "cache"),
        fetch_hstech_benchmark(
            hstech_config.get("primary_symbol", "^HSTECH"),
            hstech_config.get("proxy_symbol", "3033.HK"),
            cache_dir=root / "data" / "cache",
        ),
        fetch_cny_hkd_rate(cache_dir=root / "data" / "cache"),
        fetch_a_share_quotes(config.get("a_share_watchlist", [])),
        fetch_google_news_rss("health", "Xiaomi Robotics Tesla Optimus", limit=3),
        fetch_github_repo(config["github_repos"][0]),
    ]:
        checks.append(result.to_dict())
    missing = [item for item in checks if item["status"] == "missing"]
    optional_missing = [item for item in checks if item["status"] == "optional_missing"]
    payload = {
        "status": "ok" if not missing else "degraded",
        "root": str(root),
        "missing": missing,
        "optional_missing": optional_missing,
        "checks": checks,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not missing else 1


def collect_snapshot(root: Path, core_only: bool = False) -> dict:
    """Collect the established inputs without publishing an unreviewed run."""
    ensure_project_dirs(root)
    config = load_config(root)
    generated_at = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    run_date = dt.datetime.now().date().isoformat()

    source_results = []
    xiaomi_chart = fetch_yahoo_chart(
        config["company"]["yahoo_symbol"], cache_dir=root / "data" / "cache"
    )
    tesla_chart = fetch_yahoo_chart(
        config["benchmarks"][0]["symbol"], cache_dir=root / "data" / "cache"
    )
    hstech_config = (config.get("investment_model") or {}).get("hstech_benchmark") or {}
    hstech_chart = fetch_hstech_benchmark(
        hstech_config.get("primary_symbol", "^HSTECH"),
        hstech_config.get("proxy_symbol", "3033.HK"),
        cache_dir=root / "data" / "cache",
    )
    fx_rate_result = fetch_cny_hkd_rate(cache_dir=root / "data" / "cache")
    source_results.extend([xiaomi_chart, tesla_chart, hstech_chart, fx_rate_result])
    a_share_stocks = [] if core_only else config.get("a_share_watchlist", [])
    a_share_quotes = fetch_a_share_quotes(a_share_stocks)
    a_share_history = fetch_a_share_history(a_share_stocks, count=120)
    a_share_sector = fetch_a_share_sector_info(a_share_stocks)
    if a_share_stocks:
        source_results.extend([a_share_quotes, a_share_history, a_share_sector])

    for query in config.get("news_queries", []):
        if core_only and query["name"] in {"haozhi_robotics", "sanhuan_materials"}:
            continue
        source_results.append(fetch_google_news_rss(query["name"], query["query"] + " when:30d", limit=8))
    repos = [fetch_github_repo(repo) for repo in config.get("github_repos", [])]
    source_results.extend(repos)
    for item in config.get("official_urls", []):
        source_results.append(
            fetch_official_url(item["name"], item["url"], optional=bool(item.get("optional")))
        )

    source_statuses = [result.to_dict() for result in source_results]
    news_results = [result.to_dict() for result in source_results if result.name.startswith("google_news:")]
    repo_results = [result.to_dict() for result in repos if result.status == "ok"]
    xiaomi_metrics = calculate_price_metrics(
        xiaomi_chart.payload if xiaomi_chart.status.startswith("ok") else None
    )
    tesla_metrics = calculate_price_metrics(
        tesla_chart.payload if tesla_chart.status.startswith("ok") else None
    )
    hstech_metrics = calculate_price_metrics(
        hstech_chart.payload if hstech_chart.status.startswith("ok") else None
    )
    classified_news = classify_news(news_results, config.get("keywords", {}))
    a_share_metrics = calculate_a_share_watchlist_metrics(
        a_share_stocks,
        a_share_quotes.payload if a_share_quotes.status.startswith("ok") else None,
        a_share_history.payload if a_share_history.status.startswith("ok") else None,
        a_share_sector.payload if a_share_sector.status == "ok" else None,
    )
    deep_model = build_deep_investment_model(
        config=config,
        price_metrics={
            "xiaomi": xiaomi_metrics,
            "tesla": tesla_metrics,
            "hstech": hstech_metrics,
        },
        chart_payloads={
            "xiaomi": xiaomi_chart.payload if xiaomi_chart.status.startswith("ok") else None,
            "tesla": tesla_chart.payload if tesla_chart.status.startswith("ok") else None,
            "hstech": hstech_chart.payload if hstech_chart.status.startswith("ok") else None,
        },
        source_statuses=source_statuses,
        repos=repo_results,
        classified_news=classified_news,
        hstech_source_status=hstech_chart.status,
        fx_rate=(fx_rate_result.payload or {}).get("rate")
        if fx_rate_result.status.startswith("ok")
        else None,
        fx_source_status=fx_rate_result.status,
    )
    scores = {
        "long_thesis_score": deep_model["composite_score"],
        "risk_score": deep_model["risk_score"],
        "confidence": deep_model["confidence"],
        "stance": deep_model["stance"],
        "modules": deep_model["pillars"],
    }

    snapshot = {
        "run_id": str(uuid.uuid4()),
        "generated_at": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        "collection_started_at": generated_at,
        "run_date": run_date,
        "config": config,
        "price_metrics": {
            "xiaomi": xiaomi_metrics,
            "tesla": tesla_metrics,
            "hstech": hstech_metrics,
        },
        "a_share_watchlist": a_share_metrics,
        "github_repos": repo_results,
        "classified_news": classified_news,
        "source_statuses": source_statuses,
        "scores": scores,
        "investment_model": deep_model,
        "reviewed_evidence": config.get("reviewed_evidence", {}),
        "market_history": {
            "xiaomi": (xiaomi_chart.payload or {}).get("bars", []),
            "hstech": (hstech_chart.payload or {}).get("bars", []),
        },
    }
    snapshot["outlook"] = build_outlook(snapshot)
    return snapshot


def cmd_run_daily(root: Path, core_only: bool = False) -> int:
    snapshot = collect_snapshot(root, core_only=core_only)
    scores = snapshot["scores"]
    source_statuses = snapshot["source_statuses"]
    previous = root / "output/json/latest.json"
    if previous.is_file():
        from .reference_changes import build_reference_changes
        baseline = json.loads(previous.read_text(encoding="utf-8"))
        if baseline.get("investment_model", {}).get("weights") == snapshot.get("investment_model", {}).get("weights"):
            snapshot["reference_changes"] = build_reference_changes(baseline, snapshot)
    preserve_latest_run(root)
    snapshot["score_history"] = build_score_history(root, snapshot)
    snapshot["comparison_history"] = build_comparison_history(snapshot)
    report_text = render_daily_report(snapshot)
    json_path, report_path = persist_run(root, snapshot, report_text)
    html_path = export_html(root, snapshot)
    summary = {
        "status": "ok",
        "run_id": snapshot["run_id"],
        "stance": scores["stance"],
        "long_thesis_score": scores["long_thesis_score"],
        "risk_score": scores["risk_score"],
        "confidence": scores["confidence"],
        "json": str(json_path),
        "report": str(report_path),
        "html": str(html_path),
        "missing": [s["name"] for s in source_statuses if s["status"] == "missing"],
        "optional_missing": [
            s["name"] for s in source_statuses if s["status"] == "optional_missing"
        ],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not summary["missing"] else 1


def cmd_show_latest(root: Path) -> int:
    latest_json = root / "output" / "json" / "latest.json"
    latest_report = root / "reports" / "daily" / "latest.md"
    if not latest_json.exists():
        print("No latest run found. Run: python -m xiaomi_group_monitor run-daily", file=sys.stderr)
        return 1
    payload = json.loads(latest_json.read_text(encoding="utf-8"))
    print(
        json.dumps(
            {
                "report": str(latest_report),
                "run_id": payload.get("run_id"),
                "generated_at": payload.get("generated_at"),
                "stance": payload.get("scores", {}).get("stance"),
                "long_thesis_score": payload.get("scores", {}).get("long_thesis_score"),
                "risk_score": payload.get("scores", {}).get("risk_score"),
                "confidence": payload.get("scores", {}).get("confidence"),
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    return 0
