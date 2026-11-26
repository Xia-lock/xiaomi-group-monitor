from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import mimetypes
import os
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .config import ensure_project_dirs
from .score_history import build_score_history
from .comparison_history import build_comparison_history


refresh_lock = threading.Lock()
refresh_state_lock = threading.Lock()
refresh_state: dict[str, Any] = {
    "status": "idle",
    "message": "ready",
    "job_id": None,
    "started_at": None,
    "finished_at": None,
    "duration_seconds": None,
    "summary": None,
    "error": None,
}


class FastThreadingHTTPServer(ThreadingHTTPServer):
    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = host
        self.server_port = port


def read_latest_snapshot(root: Path) -> dict[str, Any]:
    latest_json = root / "output" / "json" / "latest.json"
    if not latest_json.exists():
        raise FileNotFoundError("latest.json not found; run run-daily first")
    with latest_json.open("r", encoding="utf-8") as f:
        snapshot = json.load(f)
    snapshot["score_history"] = build_score_history(root, snapshot)
    snapshot["comparison_history"] = build_comparison_history(snapshot)
    return snapshot


def source_counts(snapshot: dict[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for source in snapshot.get("source_statuses", []):
        status = source.get("status", "unknown")
        counts[status] = counts.get(status, 0) + 1
    return counts


def snapshot_freshness(snapshot: dict[str, Any], max_age_hours: int = 36) -> dict[str, Any]:
    generated_at = snapshot.get("generated_at")
    if not generated_at:
        return {"status": "unknown", "age_hours": None, "message": "缺少生成时间"}
    try:
        parsed = dt.datetime.fromisoformat(str(generated_at).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        age_hours = (dt.datetime.now(dt.timezone.utc) - parsed).total_seconds() / 3600
    except ValueError:
        return {"status": "unknown", "age_hours": None, "message": "生成时间无法解析"}
    status = "stale" if age_hours > max_age_hours else "fresh"
    if status == "stale":
        message = f"数据已约 {age_hours / 24:.1f} 天未更新，建议刷新"
    else:
        message = f"数据约 {age_hours:.1f} 小时前更新"
    from .investment_model import market_freshness
    market = market_freshness(snapshot.get("price_metrics") or {})
    if not market.get("core_current"):
        status = "stale"
        message += "；核心行情日期未达最新，需查看行情截点"
    return {"status": status, "age_hours": round(age_hours, 1), "message": message, "market": market}


def get_refresh_state() -> dict[str, Any]:
    with refresh_state_lock:
        return dict(refresh_state)


def _set_refresh_state(**updates: Any) -> dict[str, Any]:
    with refresh_state_lock:
        refresh_state.update(updates)
        return dict(refresh_state)


def run_server(root: Path, host: str, port: int, open_browser: bool) -> int:
    ensure_project_dirs(root)
    server = _make_server(root, host, port)
    actual_port = server.server_address[1]
    display_host = "127.0.0.1" if host in {"", "0.0.0.0"} else host
    url = f"http://{display_host}:{actual_port}"
    print(json.dumps({"status": "ok", "url": url, "root": str(root)}, ensure_ascii=False), flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        print("stopped")
    finally:
        server.server_close()
    return 0


def _make_server(root: Path, host: str, port: int) -> ThreadingHTTPServer:
    handler = _handler_factory(root.resolve())
    for candidate_port in range(port, port + 20):
        try:
            return FastThreadingHTTPServer((host, candidate_port), handler)
        except OSError:
            continue
    raise OSError(f"No free port found from {port} to {port + 19}")


def _handler_factory(root: Path) -> type[BaseHTTPRequestHandler]:
    web_dir = root / "web"

    class DashboardHandler(BaseHTTPRequestHandler):
        server_version = "XiaomiMonitorHTTP/0.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:
            self._route_get(include_body=True)

        def do_HEAD(self) -> None:
            self._route_get(include_body=False)

        def _route_get(self, include_body: bool) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if path in {"", "/", "/index.html"}:
                self._serve_file(web_dir / "index.html", "text/html; charset=utf-8", include_body)
                return
            if path == "/api/latest":
                self._send_json(_latest_payload(root), include_body=include_body)
                return
            if path == "/api/refresh-status":
                self._send_json(_refresh_status_payload(root), include_body=include_body)
                return
            if path == "/api/report":
                report = root / "reports" / "daily" / "latest.md"
                if not report.exists():
                    self._send_json({"error": "latest report not found"}, status=404, include_body=include_body)
                    return
                self._send_bytes(report.read_bytes(), "text/markdown; charset=utf-8", include_body=include_body)
                return
            self._serve_static(path, include_body)

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != "/api/refresh":
                self._send_json({"error": "not found"}, status=404)
                return
            if not refresh_lock.acquire(blocking=False):
                self._send_json(
                    {
                        "status": "busy",
                        "message": "refresh already running",
                        "refresh_state": get_refresh_state(),
                    },
                    status=202,
                )
                return
            job_id = str(int(time.time() * 1000))
            _set_refresh_state(
                status="running",
                message="正在拉取行情、新闻、机器人仓库和观察池",
                job_id=job_id,
                started_at=_utc_now(),
                finished_at=None,
                duration_seconds=None,
                summary=None,
                error=None,
            )
            thread = threading.Thread(target=_run_refresh_job, args=(root, job_id), daemon=True)
            thread.start()
            self._send_json(
                {
                    "status": "started",
                    "message": "refresh started",
                    "refresh_state": get_refresh_state(),
                },
                status=202,
            )

        def _serve_static(self, request_path: str, include_body: bool = True) -> None:
            rel = request_path.lstrip("/")
            path = (web_dir / rel).resolve()
            try:
                path.relative_to(web_dir.resolve())
            except ValueError:
                self._send_json({"error": "invalid path"}, status=403, include_body=include_body)
                return
            self._serve_file(path, include_body=include_body)

        def _serve_file(
            self, path: Path, content_type: str | None = None, include_body: bool = True
        ) -> None:
            if not path.exists() or not path.is_file():
                self._send_json({"error": "not found"}, status=404, include_body=include_body)
                return
            guessed = content_type or mimetypes.guess_type(str(path))[0] or "application/octet-stream"
            self._send_bytes(path.read_bytes(), guessed, include_body=include_body)

        def _send_json(
            self, payload: dict[str, Any], status: int = 200, include_body: bool = True
        ) -> None:
            body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if include_body:
                self.wfile.write(body)

        def _send_bytes(
            self, body: bytes, content_type: str, status: int = 200, include_body: bool = True
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if include_body:
                self.wfile.write(body)

    return DashboardHandler


def _latest_payload(root: Path) -> dict[str, Any]:
    snapshot = read_latest_snapshot(root)
    return {
        "snapshot": snapshot,
        "source_counts": source_counts(snapshot),
        "freshness": snapshot_freshness(snapshot),
        "refresh_state": get_refresh_state(),
        "report_url": "/api/report",
    }


def _refresh_status_payload(root: Path) -> dict[str, Any]:
    payload: dict[str, Any] = {"refresh_state": get_refresh_state()}
    with contextlib.suppress(FileNotFoundError):
        payload.update(_latest_payload(root))
    return payload


def _run_refresh_job(root: Path, job_id: str) -> None:
    started = time.time()
    try:
        env = os.environ.copy()
        src = str(root / "src")
        env["PYTHONPATH"] = src + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        completed = subprocess.run(
            [sys.executable, "-m", "xiaomi_group_monitor", "run-daily"],
            cwd=root,
            env=env,
            check=False,
            capture_output=True,
            text=True,
            timeout=360,
        )
        raw_output = completed.stdout.strip()
        try:
            summary = json.loads(raw_output)
        except json.JSONDecodeError:
            raise RuntimeError("刷新未生成有效摘要：" + completed.stderr.strip()[-1500:])
        if completed.returncode not in (0, 1) or (completed.returncode == 1 and not summary.get("missing")):
            raise RuntimeError("刷新进程失败：" + completed.stderr.strip()[-1500:])
        summary["exit_code"] = completed.returncode
        summary["duration_seconds"] = round(time.time() - started, 1)
        status = "ok" if not summary.get("missing") else "core_missing"
        message = "核心数据已更新" if status == "ok" else "刷新完成，但存在核心数据缺口"
        optional_missing = summary.get("optional_missing") or []
        if status == "ok" and optional_missing:
            message = f"核心数据已更新；可选缺口 {len(optional_missing)} 项"
        _set_refresh_state(
            status=status,
            message=message,
            job_id=job_id,
            finished_at=_utc_now(),
            duration_seconds=summary["duration_seconds"],
            summary=summary,
            error=None,
        )
    except Exception as exc:  # noqa: BLE001 - surface refresh failure to UI
        _set_refresh_state(
            status="failed",
            message="刷新失败，已保留当前快照",
            job_id=job_id,
            finished_at=_utc_now(),
            duration_seconds=round(time.time() - started, 1),
            summary=None,
            error=repr(exc),
        )
    finally:
        refresh_lock.release()


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
