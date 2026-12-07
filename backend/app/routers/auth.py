"""认证：登录签发会话令牌、当前用户。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
import sqlite3

from ..db import get_db
from ..deps import current_user
from ..errors import ApiError
from ..security import new_token
from ..serializers import user_brief
from ..services import authenticate
from ..timeutil import iso
from ..schemas import LoginIn

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
def login(body: LoginIn, conn: sqlite3.Connection = Depends(get_db)):
    user = authenticate(conn, body.username.strip(), body.password)
    if not user:
        raise ApiError(401, "bad_credentials", "用户名或密码错误（演示账号见登录页/README）")
    token = new_token()
    ts = iso()
    conn.execute(
        "INSERT INTO sessions (token, user_id, created_at, last_seen) VALUES (?,?,?,?)",
        (token, user["id"], ts, ts),
    )
    return {"token": token, "user": user_brief(user)}


@router.get("/me")
def me(user: sqlite3.Row = Depends(current_user)):
    return {"user": user_brief(user)}
