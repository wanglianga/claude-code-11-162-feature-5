"""出纳：收付款指令队列、执行模拟付款、渠道查询（未知只查原单）。"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends

from ..db import get_db
from ..deps import current_user, require_roles
from ..errors import NotFoundError
from ..serializers import payment_dict
from .. import services
from ..schemas import ExecuteIn

router = APIRouter(prefix="/api/cashier", tags=["cashier"])

CASHIER = require_roles("cashier", "admin")


@router.get("/payments")
def list_payments(status: str | None = None,
                  user: sqlite3.Row = Depends(CASHIER), conn: sqlite3.Connection = Depends(get_db)):
    if status:
        rows = conn.execute("SELECT * FROM payment_orders WHERE status=? ORDER BY id DESC", (status,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM payment_orders ORDER BY id DESC").fetchall()
    return {"payments": [payment_dict(conn, r) for r in rows]}


@router.get("/payments/{payment_id}")
def get_payment(payment_id: int, user: sqlite3.Row = Depends(current_user),
                conn: sqlite3.Connection = Depends(get_db)):
    row = conn.execute("SELECT * FROM payment_orders WHERE id=?", (payment_id,)).fetchone()
    if not row:
        raise NotFoundError("付款单")
    # 出纳/财务/管理员可看全部；员工只能看与本人相关的
    if user["role"] == "employee" and row["employee_id"] != user["id"]:
        raise NotFoundError("付款单")
    return {"payment": payment_dict(conn, row)}


@router.post("/payments/{payment_id}/execute")
def execute(payment_id: int, body: ExecuteIn | None = None,
            user: sqlite3.Row = Depends(CASHIER), conn: sqlite3.Connection = Depends(get_db)):
    script = body.sim_script if body else None
    row = services.execute_payment(conn, user, payment_id, script)
    return {"payment": payment_dict(conn, row)}


@router.post("/payments/{payment_id}/query")
def query(payment_id: int, user: sqlite3.Row = Depends(CASHIER),
          conn: sqlite3.Connection = Depends(get_db)):
    row = services.query_payment(conn, user, payment_id)
    return {"payment": payment_dict(conn, row)}
