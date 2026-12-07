"""财务复核：借款审批、费用行核定/退回/驳回/事后否认、净额结算、关单。"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends

from ..db import get_db
from ..deps import require_roles
from ..serializers import loan_dict, line_dict, report_dict, settlement_dict, adjustment_dict
from .. import services
from ..schemas import (LoanApproveIn, LoanRejectIn, VerifyIn, ReturnIn, DenyIn)

router = APIRouter(prefix="/api/finance", tags=["finance"])

FINANCE = require_roles("finance", "admin")


@router.get("/queue")
def queue(user: sqlite3.Row = Depends(FINANCE), conn: sqlite3.Connection = Depends(get_db)):
    loan_rows = conn.execute(
        "SELECT * FROM loans WHERE status='submitted' ORDER BY id"
    ).fetchall()
    line_rows = conn.execute(
        """SELECT l.* FROM expense_lines l
           JOIN reports r ON r.id=l.report_id
           WHERE l.status IN ('submitted','returned')
           ORDER BY l.updated_at, l.id"""
    ).fetchall()
    report_rows = conn.execute(
        "SELECT * FROM reports WHERE status IN ('submitted','needs_supplement','verified','settling') ORDER BY id"
    ).fetchall()
    settlement_rows = conn.execute(
        "SELECT * FROM settlements WHERE status IN ('open','awaiting_payment','awaiting_repayment') ORDER BY id"
    ).fetchall()
    adj_rows = conn.execute(
        "SELECT * FROM adjustments WHERE status!='repaid' ORDER BY id"
    ).fetchall()
    return {
        "loan_approvals": [loan_dict(conn, r) for r in loan_rows],
        "line_reviews": [line_dict(conn, r) for r in line_rows],
        "reports": [report_dict(conn, r, include_lines=False) for r in report_rows],
        "settlements": [settlement_dict(conn, r) for r in settlement_rows],
        "adjustments": [adjustment_dict(conn, r) for r in adj_rows],
    }


@router.post("/loans/{loan_id}/approve")
def approve_loan(loan_id: int, body: LoanApproveIn,
                  user: sqlite3.Row = Depends(FINANCE), conn: sqlite3.Connection = Depends(get_db)):
    loan, pay = services.approve_loan(conn, user, loan_id, body.approved_cents, body.note)
    return {"loan": loan_dict(conn, loan), "payment": _pay(conn, pay)}


@router.post("/loans/{loan_id}/reject")
def reject_loan(loan_id: int, body: LoanRejectIn,
               user: sqlite3.Row = Depends(FINANCE), conn: sqlite3.Connection = Depends(get_db)):
    loan = services.reject_loan(conn, user, loan_id, body.reason)
    return {"loan": loan_dict(conn, loan)}


@router.post("/lines/{line_id}/approve")
def approve_line(line_id: int, body: VerifyIn,
                  user: sqlite3.Row = Depends(FINANCE), conn: sqlite3.Connection = Depends(get_db)):
    line = services.approve_line(conn, user, line_id, body.recognized_cents, body.note)
    return {"line": line_dict(conn, line)}


@router.post("/lines/{line_id}/return")
def return_line(line_id: int, body: ReturnIn,
                user: sqlite3.Row = Depends(FINANCE), conn: sqlite3.Connection = Depends(get_db)):
    line = services.return_line(conn, user, line_id, body.reason)
    return {"line": line_dict(conn, line)}


@router.post("/lines/{line_id}/reject")
def reject_line(line_id: int, body: ReturnIn,
                user: sqlite3.Row = Depends(FINANCE), conn: sqlite3.Connection = Depends(get_db)):
    line = services.reject_line(conn, user, line_id, body.reason)
    return {"line": line_dict(conn, line)}


@router.post("/lines/{line_id}/deny")
def deny_line(line_id: int, body: DenyIn,
              user: sqlite3.Row = Depends(FINANCE), conn: sqlite3.Connection = Depends(get_db)):
    adj = services.deny_line_after_settlement(conn, user, line_id, body.reason, body.evidence)
    return {"adjustment": adjustment_dict(conn, adj)}


@router.post("/reports/{report_id}/settle")
def settle(report_id: int, user: sqlite3.Row = Depends(FINANCE),
           conn: sqlite3.Connection = Depends(get_db)):
    stl = services.create_settlement(conn, user, report_id)
    row = conn.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
    return {"settlement": settlement_dict(conn, stl), "report": report_dict(conn, row)}


@router.post("/reports/{report_id}/close")
def close(report_id: int, user: sqlite3.Row = Depends(FINANCE),
          conn: sqlite3.Connection = Depends(get_db)):
    cert = services.close_report(conn, user, report_id)
    row = conn.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
    return {"certificate": cert, "report": report_dict(conn, row)}


def _pay(conn, row):
    from ..serializers import payment_dict
    return payment_dict(conn, row)
