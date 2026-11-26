#!/usr/bin/env python3
"""Run the manually requested public market refresh without publishing raw inputs."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from xiaomi_group_monitor.public_site import refresh_public


def main() -> int:
    parser = argparse.ArgumentParser(description="手动更新公开小米监测报告")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--repository", required=True, help="Public OWNER/REPO")
    args = parser.parse_args()
    try:
        result = refresh_public(args.root.resolve(), args.repository)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        # Do not dump source responses, temporary paths or private configuration.
        print(json.dumps({"status": "failed", "reason": "行情日期/历史种子/公开输出校验未通过；旧页面未发布替换。", "error_type": type(exc).__name__}, ensure_ascii=False))
        return 1
    print(json.dumps({"status": "ok", **result}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
