"""SQLite store (data/<config name>.db) plus the small helpers every stage uses.

Records keep their enriched fields in a JSON `data` column and, next to it, a JSON `sources`
column saying which provider supplied each field. That pair is what makes the export's
`<field>_source` columns possible.
"""
from __future__ import annotations

import json
import sqlite3
import uuid

from .common import ROOT, now


def j(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def unj(value, default=None):
    try:
        return json.loads(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


class DB:
    def __init__(self, name: str):
        self.path = ROOT / "data" / f"{name}.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript((ROOT / "db" / "schema.sql").read_text())

    def q(self, sql: str, params=()) -> list[dict]:
        return [dict(r) for r in self.conn.execute(sql, tuple(params)).fetchall()]

    def one(self, sql: str, params=()):
        rows = self.q(sql, params)
        return rows[0] if rows else None

    def x(self, sql: str, params=()) -> None:
        self.conn.execute(sql, tuple(params))

    def commit(self) -> None:
        self.conn.commit()

    def next_id(self, table: str, prefix: str) -> int:
        row = self.one(f"SELECT MAX(id) AS m FROM {table} WHERE id LIKE ?", (f"{prefix}%",))
        return int(row["m"][len(prefix):]) + 1 if row and row["m"] else 1

    # ---- the attempts cache --------------------------------------------------------------
    def attempt(self, entity_id: str, provider: str, step: str):
        row = self.one("SELECT result FROM attempts WHERE entity_id = ? AND provider = ? AND step = ?",
                       (entity_id, provider, step))
        return None if row is None else unj(row["result"], {})

    def save_attempt(self, entity_id: str, provider: str, step: str, result) -> None:
        self.x("INSERT INTO attempts (entity_id, provider, step, result, at) VALUES (?, ?, ?, ?, ?) "
               "ON CONFLICT (entity_id, provider, step) DO UPDATE SET result = excluded.result, at = excluded.at",
               (entity_id, provider, step, j(result or {}), now()))

    def forget_attempts(self, step: str) -> None:
        self.x("DELETE FROM attempts WHERE step = ?", (step,))

    def log_run(self, stage: str, counts: dict, cost: dict) -> None:
        self.x("INSERT INTO stage_runs (id, stage, at, counts, cost) VALUES (?, ?, ?, ?, ?)",
               (uuid.uuid4().hex, stage, now(), j(counts), j(cost)))
        self.commit()
