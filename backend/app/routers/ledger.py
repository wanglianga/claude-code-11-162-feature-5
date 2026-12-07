"""事实台账与审计日志查询：余额全部由分录实时汇总。"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends

from ..db import get_db
from ..deps import current_user
from ..errors import PermissionError_
from ..ledger import ACCOUNT_NAMES, account_balances, trial_balance
from ..scope import visible_owner_ids

router = APIRouter(prefix="/api/ledger", tags=["ledger"])


def _not_assistant(user: sqlite3.Row) -> None:
    # 部门助理只能在逐单授权范围内见裁剪材料，不开放公司台账/审计/余额
    if user["role"] == "assistant":
        raise PermissionError_("部门助理无权访问事实台账与审计日志")


@router.get("/entries")
def entries(limit: int = 500, user: sqlite3.Row = Depends(current_user),
            conn: sqlite3.Connection = Depends(get_db)):
    _not_assistant(user)
    # 员工只看与本人相关的分录（按账户后缀 uid 或 ref 关联）；管理/财务/出纳看全部
    rows = conn.execute(
        "SELECT * FROM ledger_entries ORDER BY occurred_at DESC, id DESC LIMIT ?",
        (min(max(limit, 1), 2000),),
    ).fetchall()
    out = []
    ids = visible_owner_ids(conn, user)
    for r in rows:
        d = dict(r)
        d["account_name"] = ACCOUNT_NAMES.get(r["account"].split(":")[0], r["account"])
        if ids is not None:
            owned = False
            acct = r["account"]
            if ":" in acct and int(acct.split(":")[1]) in ids:
                owned = True
            if r["ref_type"] in ("loan", "payment", "settlement", "adjustment", "expense_line"):
                # 通过业务实体反查 employee_id
                owned = _ref_owned(conn, r, ids) or owned
            if not owned:
                continue
        out.append(d)
    return {"entries": out}


def _ref_owned(conn: sqlite3.Connection, row: sqlite3.Row, ids: set[int]) -> bool:
    rt, rid = row["ref_type"], row["ref_id"]
    if rid is None:
        return False
    table_col = {
        "loan": ("loans", "employee_id"),
        "settlement": ("settlements", "employee_id"),
        "adjustment": ("adjustments", "employee_id"),
    }.get(rt)
    if table_col:
        t, col = table_col
        v = conn.execute(f"SELECT {col} v FROM {t} WHERE id=?", (rid,)).fetchone()
        return bool(v and v["v"] in ids)
    if rt == "payment":
        v = conn.execute("SELECT employee_id v FROM payment_orders WHERE id=?", (rid,)).fetchone()
        return bool(v and v["v"] in ids)
    if rt == "expense_line":
        v = conn.execute(
            "SELECT r.employee_id v FROM expense_lines l JOIN reports r ON r.id=l.report_id WHERE l.id=?",
            (rid,)).fetchone()
        return bool(v and v["v"] in ids)
    return False


@router.get("/balances")
def balances(user: sqlite3.Row = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    _not_assistant(user)
    bals = account_balances(conn)
    items = []
    for acct, net in sorted(bals.items()):
        base = acct.split(":")[0]
        uid = int(acct.split(":")[1]) if ":" in acct else None
        name = ACCOUNT_NAMES.get(base, acct)
        if uid is not None:
            u = conn.execute("SELECT name FROM users WHERE id=?", (uid,)).fetchone()
            name = f"{ACCOUNT_NAMES.get(base, base)} · {u['name'] if u else uid}"
        items.append({"account": acct, "name": name, "debit_minus_credit_cents": net,
                      "debit_minus_credit_yuan": f"{net/100:.2f}"})
    return {"balances": items, "trial_balance": trial_balance(conn)}


@router.get("/audit")
def audit_logs(limit: int = 200, user: sqlite3.Row = Depends(current_user),
                conn: sqlite3.Connection = Depends(get_db)):
    _not_assistant(user)
    if user["role"] == "employee":
        rows = conn.execute(
            "SELECT * FROM audit_logs WHERE actor_id=? ORDER BY id DESC LIMIT ?",
            (user["id"], min(limit, 500)),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?",
                            (min(limit, 1000),)).fetchall()
    import json
    out = []
    for r in rows:
        d = dict(r)
        d["detail"] = json.loads(r["detail_json"] or "{}")
        out.append(d)
    return {"logs": out}
