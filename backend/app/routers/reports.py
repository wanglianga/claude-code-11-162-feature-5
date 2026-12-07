"""报销单与逐行费用：创建、行增改删、提交、退回补证、详情（含台账结算视图）。"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends

from ..db import get_db
from ..deps import current_user
from ..errors import NotFoundError
from ..scope import visible_owner_ids
from ..serializers import report_dict, line_dict
from .. import services
from ..schemas import ReportIn, ReportSubmitIn, LineIn, LineUpdateIn, SupplementIn

router = APIRouter(prefix="/api", tags=["reports"])


@router.get("/reports")
def list_reports(user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    ids = visible_owner_ids(conn, user)
    if ids is None:
        rows = conn.execute("SELECT * FROM reports ORDER BY id DESC").fetchall()
    else:
        q = ",".join("?" * len(ids))
        rows = conn.execute(
            f"SELECT * FROM reports WHERE employee_id IN ({q}) ORDER BY id DESC", tuple(ids)
        ).fetchall()
    return {"reports": [report_dict(conn, r, include_lines=False) for r in rows]}


@router.post("/reports")
def create_report(body: ReportIn, user: sqlite3.Row = Depends(current_user),
                 conn: sqlite3.Connection = Depends(get_db)):
    row = services.create_report(conn, user, body.trip_id, body.title)
    return {"report": report_dict(conn, row)}


@router.get("/reports/{report_id}")
def get_report(report_id: int, user: sqlite3.Row = Depends(current_user),
               conn: sqlite3.Connection = Depends(get_db)):
    row = conn.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
    if not row:
        raise NotFoundError("报销单")
    ids = visible_owner_ids(conn, user)
    if ids is not None and row["employee_id"] not in ids:
        raise NotFoundError("报销单")
    return {"report": report_dict(conn, row)}


@router.post("/reports/{report_id}/lines")
def add_line(report_id: int, body: LineIn, user: sqlite3.Row = Depends(current_user),
             conn: sqlite3.Connection = Depends(get_db)):
    row = services.add_line(conn, user, report_id, body.model_dump())
    return {"line": line_dict(conn, row)}


@router.put("/lines/{line_id}")
def update_line(line_id: int, body: LineUpdateIn, user: sqlite3.Row = Depends(current_user),
                conn: sqlite3.Connection = Depends(get_db)):
    row = services.update_line(conn, user, line_id, body.model_dump())
    return {"line": line_dict(conn, row)}


@router.delete("/lines/{line_id}")
def delete_line(line_id: int, user: sqlite3.Row = Depends(current_user),
                conn: sqlite3.Connection = Depends(get_db)):
    services.delete_line(conn, user, line_id)
    return {"ok": True}


@router.post("/reports/{report_id}/submit")
def submit_report(report_id: int, body: ReportSubmitIn | None = None,
                  user: sqlite3.Row = Depends(current_user),
                  conn: sqlite3.Connection = Depends(get_db)):
    declaration = body.declaration_text if body else ""
    row = services.submit_report(conn, user, report_id, declaration)
    return {"report": report_dict(conn, row)}


@router.post("/lines/{line_id}/supplement")
def supplement_line(line_id: int, body: SupplementIn,
                   user: sqlite3.Row = Depends(current_user),
                   conn: sqlite3.Connection = Depends(get_db)):
    row = services.supplement_line(conn, user, line_id, body.evidence, body.file_name)
    return {"line": line_dict(conn, row)}
