"""受托申报路由：员工委托/撤权/逐票核实/裁决，助理受托工作台/建议/问题，责任追查。"""
from __future__ import annotations

import json
import sqlite3

from fastapi import APIRouter, Depends

from .. import delegation as D
from ..db import get_db
from ..deps import current_user
from ..errors import NotFoundError, PermissionError_
from ..scope import visible_owner_ids
from ..schemas import (
    AnswerQuestionIn, DelegationCreateIn, DelegationRevokeIn, QuestionIn,
    SuggestionDecisionIn, SuggestionIn, VerifyLineIn,
)

router = APIRouter(prefix="/api", tags=["delegation"])


# ---------------------------------------------------------------- 助理目录

@router.get("/assistants")
def list_assistants(user: sqlite3.Row = Depends(current_user),
                    conn: sqlite3.Connection = Depends(get_db)):
    """员工选择受托助理用的目录（只返回在职助理的基本信息）。"""
    rows = conn.execute(
        "SELECT id, username, name, role, department, active FROM users "
        "WHERE role='assistant' AND active=1 ORDER BY id"
    ).fetchall()
    return {"assistants": [dict(r) for r in rows]}


# ---------------------------------------------------------------- 员工：委托管理

@router.post("/delegations")
def create_delegation(body: DelegationCreateIn, user: sqlite3.Row = Depends(current_user),
                      conn: sqlite3.Connection = Depends(get_db)):
    row = D.create_delegation(conn, user, body.model_dump())
    return {"delegation": D.delegation_dict(conn, row)}


@router.get("/delegations")
def my_delegations(user: sqlite3.Row = Depends(current_user),
                   conn: sqlite3.Connection = Depends(get_db)):
    if user["role"] == "assistant":
        ws = D.assistant_workspace(conn, user)
        return {"delegations": ws["delegations"], "as": "assistant"}
    rows = conn.execute(
        "SELECT * FROM delegations WHERE employee_id=? ORDER BY id DESC", (user["id"],)
    ).fetchall()
    return {"delegations": [D.delegation_dict(conn, r) for r in rows], "as": "employee"}


@router.post("/delegations/{delegation_id}/revoke")
def revoke_delegation(delegation_id: int, body: DelegationRevokeIn,
                      user: sqlite3.Row = Depends(current_user),
                      conn: sqlite3.Connection = Depends(get_db)):
    row = D.revoke_delegation(conn, user, delegation_id, body.reason)
    return {"delegation": D.delegation_dict(conn, row)}


# ---------------------------------------------------------------- 助理：受托工作台

@router.get("/assistant/workspace")
def assistant_workspace(user: sqlite3.Row = Depends(current_user),
                        conn: sqlite3.Connection = Depends(get_db)):
    return D.assistant_workspace(conn, user)


@router.get("/assistant/delegations/{delegation_id}")
def assistant_delegation(delegation_id: int, user: sqlite3.Row = Depends(current_user),
                         conn: sqlite3.Connection = Depends(get_db)):
    return {"delegation": D.assistant_delegation_detail(conn, user, delegation_id)}


@router.post("/assistant/delegations/{delegation_id}/suggestions")
def create_suggestion(delegation_id: int, body: SuggestionIn,
                      user: sqlite3.Row = Depends(current_user),
                      conn: sqlite3.Connection = Depends(get_db)):
    row = D.create_suggestion(conn, user, delegation_id, body.model_dump())
    return {"suggestion": D.suggestion_dict(conn, row)}


@router.post("/assistant/delegations/{delegation_id}/questions")
def ask_question(delegation_id: int, body: QuestionIn,
                 user: sqlite3.Row = Depends(current_user),
                 conn: sqlite3.Connection = Depends(get_db)):
    row = D.ask_question(conn, user, delegation_id, body.model_dump())
    return {"suggestion": D.suggestion_dict(conn, row)}


# ---------------------------------------------------------------- 员工：裁决/答复/逐票核实

@router.post("/suggestions/{suggestion_id}/decide")
def decide_suggestion(suggestion_id: int, body: SuggestionDecisionIn,
                      user: sqlite3.Row = Depends(current_user),
                      conn: sqlite3.Connection = Depends(get_db)):
    row = D.decide_suggestion(conn, user, suggestion_id, body.action, body.note)
    return {"suggestion": D.suggestion_dict(conn, row)}


@router.post("/suggestions/{suggestion_id}/answer")
def answer_question(suggestion_id: int, body: AnswerQuestionIn,
                    user: sqlite3.Row = Depends(current_user),
                    conn: sqlite3.Connection = Depends(get_db)):
    row = D.answer_question(conn, user, suggestion_id, body.answer)
    return {"suggestion": D.suggestion_dict(conn, row)}


@router.post("/reports/{report_id}/lines/{line_id}/verify")
def verify_line(report_id: int, line_id: int, body: VerifyLineIn,
                user: sqlite3.Row = Depends(current_user),
                conn: sqlite3.Connection = Depends(get_db)):
    row = D.verify_line(conn, user, report_id, line_id, body.note)
    return {"verification": {**dict(row), "fingerprint": json.loads(row["fingerprint_json"])}}


# ---------------------------------------------------------------- 责任追查视图

@router.get("/reports/{report_id}/collaboration")
def collaboration(report_id: int, user: sqlite3.Row = Depends(current_user),
                  conn: sqlite3.Connection = Depends(get_db)):
    report = conn.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
    if not report:
        raise NotFoundError("报销单")
    ids = visible_owner_ids(conn, user)
    if ids is not None and report["employee_id"] not in ids and user["role"] != "assistant":
        raise NotFoundError("报销单")
    if user["role"] == "assistant":
        # 助理只能看本人受托单的裁剪版协作视图
        d = conn.execute(
            "SELECT * FROM delegations WHERE report_id=? AND assistant_id=?",
            (report_id, user["id"]),
        ).fetchone()
        if not d:
            raise PermissionError_("该报销单未授权给当前助理")
    view = D.collaboration_view(conn, report_id)
    if user["role"] == "assistant":
        # 助理侧不返回他人单据内容与完整指纹，只返回事件/建议状态
        view["verifications"] = [{k: v for k, v in v.items() if k != "fingerprint"} for v in view["verifications"]]
        view["declarations"] = [{k: v for k, v in x.items() if k != "line_fingerprints"} for x in view["declarations"]]
    return view
