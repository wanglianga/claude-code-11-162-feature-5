"""数据可见范围：员工仅本人；经理本人+直属下属；财务/出纳/管理员全部。"""
from __future__ import annotations

import sqlite3


def visible_owner_ids(conn: sqlite3.Connection, user: sqlite3.Row) -> set[int] | None:
    """返回允许访问的 owner（employee/registered_by）id 集合；None 表示全部。"""
    role = user["role"]
    if role in ("finance", "cashier", "admin"):
        return None
    if role == "manager":
        rows = conn.execute("SELECT id FROM users WHERE manager_id=?", (user["id"],)).fetchall()
        return {user["id"]} | {r["id"] for r in rows}
    return {user["id"]}
