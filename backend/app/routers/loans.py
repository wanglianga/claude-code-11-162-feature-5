"""借款申请/详情与员工还款入口。批准/驳回在 finance 路由；放款在 cashier 路由。"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends

from ..db import get_db
from ..deps import current_user
from ..errors import NotFoundError
from ..scope import visible_owner_ids
from ..serializers import loan_dict, payment_dict
from .. import services
from ..schemas import LoanIn, RepaymentIn

router = APIRouter(prefix="/api", tags=["loans"])


@router.get("/loans")
def list_loans(user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    ids = visible_owner_ids(conn, user)
    if ids is None:
        rows = conn.execute("SELECT * FROM loans ORDER BY id DESC").fetchall()
    else:
        q = ",".join("?" * len(ids))
        rows = conn.execute(
            f"SELECT * FROM loans WHERE employee_id IN ({q}) ORDER BY id DESC", tuple(ids)
        ).fetchall()
    return {"loans": [loan_dict(conn, r) for r in rows]}


@router.post("/loans")
def create_loan(body: LoanIn, user: sqlite3.Row = Depends(current_user),
                conn: sqlite3.Connection = Depends(get_db)):
    row = services.create_loan(conn, user, body.trip_id, body.requested_cents, body.reason)
    return {"loan": loan_dict(conn, row)}


@router.get("/loans/{loan_id}")
def get_loan(loan_id: int, user: sqlite3.Row = Depends(current_user),
             conn: sqlite3.Connection = Depends(get_db)):
    row = conn.execute("SELECT * FROM loans WHERE id=?", (loan_id,)).fetchone()
    if not row:
        raise NotFoundError("借款单")
    ids = visible_owner_ids(conn, user)
    if ids is not None and row["employee_id"] not in ids:
        raise NotFoundError("借款单")
    return {"loan": loan_dict(conn, row)}


@router.post("/repayments")
def create_repayment(body: RepaymentIn, user: sqlite3.Row = Depends(current_user),
                     conn: sqlite3.Connection = Depends(get_db)):
    row = services.create_repayment(conn, user, body.model_dump())
    return {"payment": payment_dict(conn, row)}
