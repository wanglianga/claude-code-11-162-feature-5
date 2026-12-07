"""票据库：结构化登记、改名去重、占用状态查询。"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends

from ..db import get_db
from ..deps import current_user
from ..errors import NotFoundError, PermissionError_
from ..scope import visible_owner_ids
from ..serializers import receipt_dict
from .. import services
from ..schemas import ReceiptIn

router = APIRouter(prefix="/api/receipts", tags=["receipts"])


@router.get("")
def list_receipts(user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    ids = visible_owner_ids(conn, user)
    if ids is None:
        rows = conn.execute("SELECT * FROM receipts ORDER BY id DESC").fetchall()
    else:
        q = ",".join("?" * len(ids))
        rows = conn.execute(
            f"SELECT * FROM receipts WHERE registered_by IN ({q}) ORDER BY id DESC", tuple(ids)
        ).fetchall()
    return {"receipts": [receipt_dict(conn, r) for r in rows]}


@router.post("")
def register_receipt(body: ReceiptIn, user: sqlite3.Row = Depends(current_user),
                     conn: sqlite3.Connection = Depends(get_db)):
    # 部门助理只能在受托授权内提建议，不能自行登记票据
    if user["role"] == "assistant":
        raise PermissionError_("部门助理无权登记票据，只能在受托范围内提交代整理建议")
    row, created, reason = services.register_receipt(conn, user, body.model_dump())
    return {"receipt": receipt_dict(conn, row), "created": created, "dedup_reason": reason}


@router.get("/{receipt_id}")
def get_receipt(receipt_id: int, user: sqlite3.Row = Depends(current_user),
                conn: sqlite3.Connection = Depends(get_db)):
    row = conn.execute("SELECT * FROM receipts WHERE id=?", (receipt_id,)).fetchone()
    if not row:
        raise NotFoundError("票据")
    ids = visible_owner_ids(conn, user)
    if ids is not None and row["registered_by"] not in ids:
        raise NotFoundError("票据")
    return {"receipt": receipt_dict(conn, row)}
