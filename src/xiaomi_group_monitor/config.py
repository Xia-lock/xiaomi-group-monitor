from __future__ import annotations

import json
from pathlib import Path
from typing import Any


REQUIRED_DIRS = [
    "data/cache",
    "output/json",
    "reports/daily",
    "logs",
]


def discover_project_root(start: Path | None = None) -> Path:
    current = (start or Path.cwd()).resolve()
    for candidate in [current, *current.parents]:
        if (candidate / "config" / "watchlist.json").exists():
            return candidate
    raise FileNotFoundError("Could not find config/watchlist.json from current path.")


def load_config(root: Path) -> dict[str, Any]:
    config_path = root / "config" / "watchlist.json"
    with config_path.open("r", encoding="utf-8") as f:
        config = json.load(f)
    model_path = root / "config" / "investment_model_v2.json"
    if model_path.exists():
        with model_path.open("r", encoding="utf-8") as f:
            config["investment_model"] = json.load(f)
    evidence_files = sorted((root / "config").glob("reviewed_events_*.json"))
    if evidence_files:
        config["reviewed_evidence"] = json.loads(evidence_files[-1].read_text(encoding="utf-8"))
    return config


def ensure_project_dirs(root: Path) -> None:
    for rel in REQUIRED_DIRS:
        (root / rel).mkdir(parents=True, exist_ok=True)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
