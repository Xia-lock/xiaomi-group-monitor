"""Separate actual query time from an explicitly requested retrospective cutoff."""
from __future__ import annotations

import datetime as dt
from typing import Any


def assessment_time(snapshot: dict[str, Any]) -> dt.datetime:
    generated = dt.datetime.fromisoformat(str(snapshot["generated_at"]).replace("Z", "+00:00"))
    raw = snapshot.get("assessment_as_of")
    if not raw:
        return generated
    assessed = dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    if generated.tzinfo is None or assessed.tzinfo is None:
        raise ValueError("A retrospective review requires timezone-aware timestamps")
    if assessed > generated:
        raise ValueError("Assessment cutoff must not be later than actual generation")
    if snapshot.get("report_kind") != "retrospective_close_review":
        raise ValueError("An assessment cutoff requires an explicit retrospective report kind")
    return assessed
