"""审计日志：关键动作只追加，不修改。"""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from .timeutil import iso


def audit(
    conn: sqlite3.Connection,
    *,
    actor_id: int | None,
    actor_name: str,
    action: str,
    entity_type: str = "",
    entity_id: str | int = "",
    detail: dict[str, Any] | None = None,
    at: str | None = None,
) -> None:
    conn.execute(
        """INSERT INTO audit_logs (actor_id, actor_name, action, entity_type, entity_id,
                                   detail_json, created_at)
           VALUES (?,?,?,?,?,?,?)""",
        (
            actor_id,
            actor_name,
            action,
            entity_type,
            str(entity_id),
            json.dumps(detail or {}, ensure_ascii=False),
            at or iso(),
        ),
    )
