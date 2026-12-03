"""Small shared bits for stages: totals, the spend summary line."""
from __future__ import annotations

from .common import say


def add(total: dict, part: dict) -> None:
    for k, v in part.items():
        total[k] = total.get(k, 0) + v


def pending_summary(stage: str, pending: dict, unit: str = "records") -> None:
    if not pending:
        return
    parts = ", ".join(f"{p} up to {n}" for p, n in pending.items())
    say(f"   paid providers not run yet: {parts} calls ({unit} still missing fields).")
    say(f"   STOPPED before spending. Continue with: python run.py stage {stage} --spend  (add --limit 10 to test)")
