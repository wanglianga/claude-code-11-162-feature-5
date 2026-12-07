"""行程：员工提交、经理批准范围/驳回、按角色范围查询。"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends

from ..db import get_db
from ..deps import current_user, require_roles
from ..errors import NotFoundError
from ..scope import visible_owner_ids
from ..serializers import user_brief, jloads
from .. import services
from ..schemas import TripIn, TripApproveIn, TripRejectIn

router = APIRouter(prefix="/api/trips", tags=["trips"])


def _trip_json(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    d = dict(row)
    d["destinations"] = jloads(row["destinations"], [])
    d["approved_scope"] = jloads(row["approved_scope_json"], {})
    emp = conn.execute("SELECT * FROM users WHERE id=?", (row["employee_id"],)).fetchone()
    d["employee"] = user_brief(emp)
    mgr = conn.execute("SELECT * FROM users WHERE id=?", (row["submitted_manager_id"],)).fetchone()
    d["submitted_manager"] = user_brief(mgr)
    approver = conn.execute("SELECT * FROM users WHERE id=?", (row["approved_by"],)).fetchone()
    d["approved_by_name"] = approver["name"] if approver else None
    return d


@router.get("")
def list_trips(user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    ids = visible_owner_ids(conn, user)
    if ids is None:
        rows = conn.execute("SELECT * FROM trips ORDER BY id DESC").fetchall()
    else:
        q = ",".join("?" * len(ids))
        rows = conn.execute(
            f"SELECT * FROM trips WHERE employee_id IN ({q}) ORDER BY id DESC", tuple(ids)
        ).fetchall()
    return {"trips": [_trip_json(conn, r) for r in rows]}


@router.post("")
def create_trip(body: TripIn, user: sqlite3.Row = Depends(current_user),
               conn: sqlite3.Connection = Depends(get_db)):
    row = services.create_trip(conn, user, body.model_dump())
    return {"trip": _trip_json(conn, row)}


@router.get("/{trip_id}")
def get_trip(trip_id: int, user: sqlite3.Row = Depends(current_user),
             conn: sqlite3.Connection = Depends(get_db)):
    row = conn.execute("SELECT * FROM trips WHERE id=?", (trip_id,)).fetchone()
    if not row:
        raise NotFoundError("行程")
    ids = visible_owner_ids(conn, user)
    if ids is not None and row["employee_id"] not in ids:
        raise NotFoundError("行程")
    return {"trip": _trip_json(conn, row)}


@router.post("/{trip_id}/approve")
def approve_trip(trip_id: int, body: TripApproveIn,
                 user: sqlite3.Row = Depends(require_roles("manager", "admin")),
                 conn: sqlite3.Connection = Depends(get_db)):
    row = services.approve_trip(conn, user, trip_id, body.scope_note, body.approved_scope, body.note)
    return {"trip": _trip_json(conn, row)}


@router.post("/{trip_id}/reject")
def reject_trip(trip_id: int, body: TripRejectIn,
                user: sqlite3.Row = Depends(require_roles("manager", "admin")),
                conn: sqlite3.Connection = Depends(get_db)):
    row = services.reject_trip(conn, user, trip_id, body.reason)
    return {"trip": _trip_json(conn, row)}
