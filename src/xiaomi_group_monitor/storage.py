from __future__ import annotations

import json
import datetime as dt
import os
import re
import sqlite3
import tempfile
from pathlib import Path
from typing import Any


def _archive_identity(snapshot: dict[str, Any]) -> tuple[str, str]:
    """Use the real query identity, never an assessment/market cutoff date."""
    run_date, run_id = str(snapshot.get("run_date", "")), str(snapshot.get("run_id", ""))
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", run_date) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", run_id):
        raise ValueError("A valid run date and safe run ID are required for archival")
    timestamp = dt.datetime.fromisoformat(str(snapshot.get("generated_at", "")).replace("Z", "+00:00"))
    if timestamp.tzinfo is None:
        raise ValueError("Archival requires a timezone-aware generation timestamp")
    stamp = timestamp.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return run_date, f"{stamp}-{run_id}"


def archive_artifact(dated_path: Path, snapshot: dict[str, Any], text: str, *, create_canonical: bool = True) -> Path:
    """Append immutable artifact revisions; the first dated canonical never changes.

    Revisions of one run ID are artifacts, not additional historical queries.
    Identical re-writes are idempotent; history chooses the newest JSON revision.
    """
    run_date, stem = _archive_identity(snapshot)
    folder = dated_path.parent / "runs" / run_date
    folder.mkdir(parents=True, exist_ok=True)
    pattern = re.compile(re.escape(stem) + r"-r(\d{6})" + re.escape(dated_path.suffix) + r"$")
    versions = sorted((int(match.group(1)), path) for path in folder.glob(f"{stem}-r*{dated_path.suffix}")
                      if (match := pattern.fullmatch(path.name)))
    if versions and versions[-1][1].read_text(encoding="utf-8") == text:
        target = versions[-1][1]
    else:
        revision = versions[-1][0] + 1 if versions else 1
        while True:
            target = folder / f"{stem}-r{revision:06d}{dated_path.suffix}"
            try:
                with target.open("x", encoding="utf-8") as handle:
                    handle.write(text)
                break
            except FileExistsError:
                revision += 1
    if create_canonical:
        try:
            with dated_path.open("x", encoding="utf-8") as handle:
                handle.write(text)
        except FileExistsError:
            pass
    return target


def _replace_latest(path: Path, text: str) -> None:
    """Readers see either the previous complete alias or the new complete one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".latest-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def preserve_latest_run(root: Path) -> None:
    """Capture legacy latest-only data before replacing aliases, without a refetch."""
    latest = root / "output/json/latest.json"
    if not latest.exists():
        return
    text = latest.read_text(encoding="utf-8")
    snapshot = json.loads(text)
    run_date, _ = _archive_identity(snapshot)
    archive_artifact(latest.parent / f"{run_date}-xiaomi-monitor.json", snapshot, text, create_canonical=False)
    for relative, name in (("reports/daily/latest.md", f"{run_date}-xiaomi-monitor.md"),
                           ("output/html/latest.html", f"xiaomi-outlook-{run_date}.html")):
        path = root / relative
        if path.exists():
            archive_artifact(path.parent / name, snapshot, path.read_text(encoding="utf-8"), create_canonical=False)


def persist_run(root: Path, snapshot: dict[str, Any], report_text: str) -> tuple[Path, Path]:
    """Persist query/review revisions while preserving every existing dated file."""
    preserve_latest_run(root)
    run_date, _ = _archive_identity(snapshot)
    text = json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    json_path = archive_artifact(root / f"output/json/{run_date}-xiaomi-monitor.json", snapshot, text)
    report_path = archive_artifact(root / f"reports/daily/{run_date}-xiaomi-monitor.md", snapshot, report_text)
    save_run(root, snapshot)
    _replace_latest(root / "output/json/latest.json", text)
    _replace_latest(root / "reports/daily/latest.md", report_text)
    return json_path, report_path


def init_db(root: Path) -> Path:
    db_path = root / "data" / "monitor.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY,
                generated_at TEXT NOT NULL,
                run_date TEXT NOT NULL,
                long_thesis_score REAL,
                risk_score REAL,
                confidence REAL,
                stance TEXT,
                payload_json TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS source_status (
                run_id TEXT NOT NULL,
                name TEXT NOT NULL,
                status TEXT NOT NULL,
                source_url TEXT,
                error TEXT,
                fetched_at TEXT,
                PRIMARY KEY (run_id, name)
            )
            """
        )
    return db_path


def save_run(root: Path, snapshot: dict[str, Any]) -> None:
    db_path = init_db(root)
    scores = snapshot["scores"]
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO runs (
                run_id, generated_at, run_date, long_thesis_score, risk_score,
                confidence, stance, payload_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                snapshot["run_id"],
                snapshot["generated_at"],
                snapshot["run_date"],
                scores["long_thesis_score"],
                scores["risk_score"],
                scores["confidence"],
                scores["stance"],
                json.dumps(snapshot, ensure_ascii=False, sort_keys=True),
            ),
        )
        for source in snapshot.get("source_statuses", []):
            conn.execute(
                """
                INSERT OR REPLACE INTO source_status (
                    run_id, name, status, source_url, error, fetched_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot["run_id"],
                    source["name"],
                    source["status"],
                    source.get("source_url"),
                    source.get("error"),
                    source.get("fetched_at"),
                ),
            )

