"""认证与授权依赖。"""
from __future__ import annotations

import sqlite3

from fastapi import Depends, Header, Request

from .db import get_db
from .errors import ApiError, PermissionError_
from .timeutil import iso

ROLES = ("employee", "manager", "finance", "cashier", "admin", "assistant")
STAFF_ROLES = ("manager", "finance", "cashier", "admin")


def _bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return authorization.strip()


def current_user(
    authorization: str | None = Header(default=None),
    conn: sqlite3.Connection = Depends(get_db),
) -> sqlite3.Row:
    token = _bearer(authorization)
    if not token:
        raise ApiError(401, "unauthorized", "未登录或缺少会话令牌")
    row = conn.execute(
        """SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id
           WHERE s.token = ? AND u.active = 1""",
        (token,),
    ).fetchone()
    if not row:
        raise ApiError(401, "unauthorized", "会话无效或已失效，请重新登录")
    conn.execute("UPDATE sessions SET last_seen=? WHERE token=?", (iso(), token))
    return row


def require_roles(*roles: str):
    allowed = set(roles)

    def guard(user: sqlite3.Row = Depends(current_user)) -> sqlite3.Row:
        if user["role"] not in allowed:
            raise PermissionError_(f"该操作需要角色：{', '.join(roles)}")
        return user

    return guard


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""
