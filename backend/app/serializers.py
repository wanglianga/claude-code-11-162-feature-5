"""行序列化与领域查询辅助：把 sqlite Row 组装成前端需要的 JSON 结构。"""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from .money import cents_to_yuan


def jloads(value: Any, default: Any = None) -> Any:
    if value is None or value == "":
        return default if default is not None else []
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return default if default is not None else value


def user_brief(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    return {
        "id": row["id"],
        "username": row["username"],
        "name": row["name"],
        "role": row["role"],
        "department": row["department"],
        "manager_id": row["manager_id"],
    }


def user_by_id(conn: sqlite3.Connection, uid: int | None) -> sqlite3.Row | None:
    if uid is None:
        return None
    return conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()


def money_fields(row: sqlite3.Row, keys: list[str]) -> dict[str, Any]:
    """为 *_cents 字段附加 yuan 字符串。"""
    out: dict[str, Any] = {}
    for k in keys:
        v = row[k] if k in row.keys() else None
        out[k] = v
        if v is not None and k.endswith("_cents"):
            out[k.replace("_cents", "_yuan")] = cents_to_yuan(int(v))
    return out


def receipt_dict(conn: sqlite3.Connection, row: sqlite3.Row, *, with_occupancy: bool = True) -> dict:
    d = dict(row)
    d["file_aliases"] = jloads(row["file_aliases"], [])
    d["sample"] = jloads(row["sample_json"], {})
    d["total_yuan"] = cents_to_yuan(row["total_cents"])
    reg = user_by_id(conn, row["registered_by"])
    d["registered_by_name"] = reg["name"] if reg else ""
    if with_occupancy:
        occ = find_occupancy(conn, row["id"])
        d["occupancy"] = occ  # None 或 {line_id, report_code, status, report_status, employee_name}
    return d


def find_occupancy(conn: sqlite3.Connection, receipt_id: int) -> dict | None:
    """返回票据当前有效占用（服务层完整判定，比部分唯一索引更宽）。"""
    row = conn.execute(
        """SELECT l.id AS line_id, l.status AS line_status, l.report_id,
                  r.code AS report_code, r.status AS report_status, r.employee_id,
                  u.name AS employee_name
           FROM expense_lines l
           JOIN reports r ON r.id = l.report_id
           JOIN users u ON u.id = r.employee_id
           WHERE l.receipt_id=?
             AND l.status NOT IN ('rejected','cancelled')
             AND r.status != 'cancelled'
           ORDER BY l.id DESC LIMIT 1""",
        (receipt_id,),
    ).fetchone()
    if not row:
        return None
    return dict(row)


def line_dict(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    d = dict(row)
    d["paid_yuan"] = cents_to_yuan(row["paid_cents"])
    d["business_yuan"] = cents_to_yuan(row["business_cents"])
    d["private_yuan"] = cents_to_yuan(row["private_cents"])
    d["recognized_yuan"] = cents_to_yuan(row["recognized_cents"]) if row["recognized_cents"] is not None else None
    rcpt = conn.execute("SELECT * FROM receipts WHERE id=?", (row["receipt_id"],)).fetchone()
    d["receipt"] = receipt_dict(conn, rcpt) if rcpt else None
    verifier = user_by_id(conn, row["verified_by"])
    d["verified_by_name"] = verifier["name"] if verifier else None
    # 受托申报：逐票核实状态与实际填稿操作者
    v = conn.execute(
        "SELECT * FROM line_verifications WHERE line_id=? AND status='verified' ORDER BY id DESC LIMIT 1",
        (row["id"],),
    ).fetchone()
    d["employee_verified"] = bool(v)
    d["employee_verified_at"] = v["created_at"] if v else None
    d["employee_verify_note"] = v["note"] if v else ""
    if v:
        fp = jloads(v["fingerprint_json"], {})
        d["verification_stale"] = fp != {k: (row[k] if k in row.keys() else None)
                                         for k in fp.keys()}
    else:
        d["verification_stale"] = False
    d["last_edited_by_name"] = row["last_edited_by_name"] if "last_edited_by_name" in row.keys() else ""
    d["last_edit_source"] = row["last_edit_source"] if "last_edit_source" in row.keys() else "self"
    d["assistant_filled"] = d["last_edit_source"] != "self"
    return d


def report_dict(conn: sqlite3.Connection, row: sqlite3.Row, *, include_lines: bool = True) -> dict:
    d = dict(row)
    emp = user_by_id(conn, row["employee_id"])
    d["employee"] = user_brief(emp)
    trip = conn.execute("SELECT * FROM trips WHERE id=?", (row["trip_id"],)).fetchone()
    d["trip"] = dict(trip) if trip else None
    if d["trip"]:
        d["trip"]["destinations"] = jloads(trip["destinations"], [])
        d["trip"]["approved_scope"] = jloads(trip["approved_scope_json"], {})
    lines = conn.execute(
        "SELECT * FROM expense_lines WHERE report_id=? ORDER BY seq, id", (row["id"],)
    ).fetchall()
    d["lines"] = [line_dict(conn, l) for l in lines] if include_lines else []
    d["totals"] = report_totals(conn, row["id"])
    stl = conn.execute("SELECT * FROM settlements WHERE report_id=?", (row["id"],)).fetchone()
    d["settlement"] = settlement_dict(conn, stl) if stl else None
    adjs = conn.execute("SELECT * FROM adjustments WHERE report_id=? ORDER BY id", (row["id"],)).fetchall()
    d["adjustments"] = [adjustment_dict(conn, a) for a in adjs]
    pays = conn.execute(
        "SELECT * FROM payment_orders WHERE report_id=? ORDER BY id", (row["id"],)
    ).fetchall()
    d["payments"] = [payment_dict(conn, p) for p in pays]
    d["closure"] = closure_status(conn, row["id"])
    # 受托申报：助理代填来源、逐票核实进度与员工本人真实性声明
    d["assistant_filled_seqs"] = [
        l["seq"] for l in lines if l["last_edit_source"] not in ("self", "", None)
    ] if lines else []
    d["verified_line_ids"] = [
        r["line_id"] for r in conn.execute(
            "SELECT line_id FROM line_verifications WHERE report_id=? AND status='verified'", (row["id"],)
        ).fetchall()
    ]
    decl = conn.execute(
        "SELECT * FROM truth_declarations WHERE report_id=? ORDER BY id DESC LIMIT 1", (row["id"],)
    ).fetchone()
    d["truth_declaration"] = dict(decl) if decl else None
    delegs = conn.execute(
        "SELECT dg.*, u.name AS assistant_name FROM delegations dg "
        "JOIN users u ON u.id=dg.assistant_id WHERE dg.report_id=? ORDER BY dg.id", (row["id"],)
    ).fetchall()
    d["delegations"] = [
        {k: x[k] for k in ("id", "code", "status", "assistant_id", "assistant_name", "expires_at",
                           "revoke_reason", "revoked_at")}
        for x in delegs
    ]
    return d


def report_totals(conn: sqlite3.Connection, report_id: int) -> dict:
    rows = conn.execute(
        """SELECT
             COALESCE(SUM(paid_cents),0) AS paid_total,
             COALESCE(SUM(business_cents),0) AS business_total,
             COALESCE(SUM(private_cents),0) AS private_total,
             COALESCE(SUM(CASE WHEN status='approved' THEN recognized_cents ELSE 0 END),0) AS recognized_total,
             SUM(CASE WHEN status IN ('draft','submitted','returned') THEN 1 ELSE 0 END) AS open_lines,
             SUM(CASE WHEN status='returned' THEN 1 ELSE 0 END) AS returned_lines,
             SUM(CASE WHEN status='approved' THEN 1 ELSE 0 END) AS approved_lines,
             SUM(CASE WHEN status='rejected' THEN 1 ELSE 0 END) AS rejected_lines,
             SUM(CASE WHEN status='denied' THEN 1 ELSE 0 END) AS denied_lines,
             COUNT(*) AS line_count
           FROM expense_lines WHERE report_id=?""",
        (report_id,),
    ).fetchone()
    return {k: (int(v) if v is not None else 0) for k, v in dict(rows).items()}


def loan_dict(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    d = dict(row)
    d["requested_yuan"] = cents_to_yuan(row["requested_cents"])
    d["approved_yuan"] = cents_to_yuan(row["approved_cents"]) if row["approved_cents"] is not None else None
    emp = user_by_id(conn, row["employee_id"])
    d["employee"] = user_brief(emp)
    trip = conn.execute("SELECT * FROM trips WHERE id=?", (row["trip_id"],)).fetchone()
    d["trip_code"] = trip["code"] if trip else None
    d["trip_purpose"] = trip["purpose"] if trip else None
    pays = conn.execute(
        "SELECT * FROM payment_orders WHERE loan_id=? ORDER BY id", (row["id"],)
    ).fetchall()
    d["payments"] = [payment_dict(conn, p) for p in pays]
    # 从事实计算：已到账（成功的放款）、已还（成功的还款，含结算抵扣见 settlement）
    disbursed = conn.execute(
        "SELECT COALESCE(SUM(amount_cents),0) s FROM payment_orders WHERE loan_id=? AND kind='loan_disbursement' AND status='succeeded'",
        (row["id"],),
    ).fetchone()["s"]
    repaid = conn.execute(
        "SELECT COALESCE(SUM(amount_cents),0) s FROM payment_orders WHERE loan_id=? AND kind='repayment' AND status='succeeded'",
        (row["id"],),
    ).fetchone()["s"]
    offset = conn.execute(
        "SELECT COALESCE(SUM(offset_cents),0) s FROM settlements WHERE loan_id=?", (row["id"],)
    ).fetchone()["s"]
    d["disbursed_cents"] = int(disbursed)
    d["repaid_cents"] = int(repaid)
    d["offset_cents"] = int(offset)
    d["outstanding_cents"] = int(disbursed) - int(repaid) - int(offset)
    d["disbursed_yuan"] = cents_to_yuan(d["disbursed_cents"])
    d["repaid_yuan"] = cents_to_yuan(d["repaid_cents"])
    d["offset_yuan"] = cents_to_yuan(d["offset_cents"])
    d["outstanding_yuan"] = cents_to_yuan(d["outstanding_cents"])
    approver = user_by_id(conn, row["approved_by"])
    d["approved_by_name"] = approver["name"] if approver else None
    return d


def payment_dict(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    d = dict(row)
    d["amount_yuan"] = cents_to_yuan(row["amount_cents"])
    emp = user_by_id(conn, row["employee_id"])
    d["employee_name"] = emp["name"] if emp else ""
    d["employee"] = user_brief(emp)
    creator = user_by_id(conn, row["created_by"])
    d["created_by_name"] = creator["name"] if creator else ""
    executor = user_by_id(conn, row["executed_by"])
    d["executed_by_name"] = executor["name"] if executor else ""
    return d


def settlement_dict(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    d = dict(row)
    for k in ("recognized_total_cents", "loan_balance_cents", "offset_cents",
              "net_payable_cents", "repayment_due_cents"):
        d[k.replace("_cents", "_yuan")] = cents_to_yuan(row[k])
    return d


def adjustment_dict(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    d = dict(row)
    d["amount_yuan"] = cents_to_yuan(row["amount_cents"])
    d["repaid_yuan"] = cents_to_yuan(row["repaid_cents"])
    d["outstanding_cents"] = int(row["amount_cents"]) - int(row["repaid_cents"])
    d["outstanding_yuan"] = cents_to_yuan(d["outstanding_cents"])
    creator = user_by_id(conn, row["created_by"])
    d["created_by_name"] = creator["name"] if creator else ""
    line = conn.execute("SELECT id, description, receipt_id FROM expense_lines WHERE id=?", (row["line_id"],)).fetchone() if row["line_id"] else None
    d["line"] = dict(line) if line else None
    return d


def closure_status(conn: sqlite3.Connection, report_id: int) -> dict:
    """关单闸门：费用行全部终态 + 结算资金清结 + 追偿清结。返回 blockers。"""
    totals = report_totals(conn, report_id)
    blockers: list[dict] = []
    if totals["line_count"] == 0:
        blockers.append({"code": "no_lines", "message": "报销单没有费用行"})
    open_lines = totals["open_lines"]
    if open_lines:
        blockers.append({
            "code": "lines_open",
            "message": f"还有 {open_lines} 条费用行处于草稿/待核定/退回补证状态",
            "count": open_lines,
        })
    stl = conn.execute("SELECT * FROM settlements WHERE report_id=?", (report_id,)).fetchone()
    if not stl:
        blockers.append({"code": "no_settlement", "message": "尚未生成结算单"})
    else:
        if stl["net_payable_cents"] > 0:
            pay = conn.execute(
                "SELECT * FROM payment_orders WHERE settlement_id=? AND kind='net_settlement'",
                (stl["id"],),
            ).fetchone()
            if not pay or pay["status"] != "succeeded":
                status = pay["status"] if pay else "missing"
                blockers.append({"code": "net_payment_unpaid",
                                 "message": f"净额付款 {cents_to_yuan(stl['net_payable_cents'])} 元尚未到账（付款单状态：{status}）"})
        if stl["repayment_due_cents"] > 0:
            paid = conn.execute(
                "SELECT COALESCE(SUM(amount_cents),0) s FROM payment_orders "
                "WHERE settlement_id=? AND kind='repayment' AND status='succeeded'",
                (stl["id"],),
            ).fetchone()["s"]
            if int(paid) < int(stl["repayment_due_cents"]):
                blockers.append({
                    "code": "repayment_due_unpaid",
                    "message": f"员工应还差额 {cents_to_yuan(stl['repayment_due_cents'])} 元尚未到账（已到账 {cents_to_yuan(int(paid))}）",
                })
    adj_rows = conn.execute(
        "SELECT * FROM adjustments WHERE report_id=? AND status!='repaid'", (report_id,)
    ).fetchall()
    for a in adj_rows:
        blockers.append({"code": "adjustment_open",
                         "message": f"追偿调整 {a['code']} 尚有 {cents_to_yuan(a['amount_cents'] - a['repaid_cents'])} 元未追回"})
    return {"can_close": len(blockers) == 0, "blockers": blockers}
