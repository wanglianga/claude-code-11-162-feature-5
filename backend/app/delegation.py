"""受托申报（限定单据的部门助理代整理）领域服务。

协作协议（本实现唯一选择）：**建议制（suggestion）**
  - 助理只能在员工逐单授权范围内，提交独立的代整理建议（草稿分类、公务范围关联、缺材料问题）；
  - 员工始终可以编辑本人稿，双方并行，不需要等待锁；
  - 每条建议携带“建议所依据的员工稿原值快照”；员工稿已变 → 并列冲突，由员工裁决，
    绝不“最后保存者赢”；未变且无依赖变化的其他票可继续采用，不整包作废；
  - 助理代填无论是否存在技术冲突，都必须员工逐票核实后才能正式提交；
  - 服务端按授权字段白名单裁剪后才把票面/付款依据发给助理（私人消费行、完整卡号、
    其他单据内容不下发），不是前端遮罩。

受托边界：助理不能作真实性声明、不能经理批准、不能领取借款、不能修改收款账户。
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime
from typing import Any

from .audit import audit
from .errors import ConflictError, NotFoundError, PermissionError_, ValidationError_
from .services import gen_code, line_fingerprint
from .timeutil import iso

# 助理可被授权看到的“票面字段”目录（receipts 表）
RECEIPT_FIELD_CATALOG: dict[str, str] = {
    "receipt_no": "票据号码",
    "issuer": "开票方",
    "kind": "票据种类",
    "title": "票据标题",
    "total_cents": "票面总额",
    "service_dates": "服务期间（起止日期）",
    "period_evidence": "期间依据",
    "file_name": "文件名",
    "sample": "结构化票面明细",
}
# 助理可被授权看到的“员工稿字段”目录（expense_lines 表）
LINE_FIELD_CATALOG: dict[str, str] = {
    "category": "公务分类",
    "description": "用途说明",
    "business_cents": "公务金额（不含私人拆分）",
    "payer_type": "付款人类型",
    "payer_name": "付款人姓名",
    "service_dates": "服务期间",
    "period_basis": "期间依据",
    "payment_evidence": "付款依据（支付凭证/流水，卡号自动裁剪）",
}
DEFAULT_RECEIPT_FIELDS = list(RECEIPT_FIELD_CATALOG.keys())
DEFAULT_LINE_FIELDS = list(LINE_FIELD_CATALOG.keys())
# 无论授权如何都不下发给助理的字段
ALWAYS_HIDDEN_LINE_FIELDS = {"private_cents", "recognized_cents", "verify_note",
                             "supplement_evidence", "supplement_file"}

# 建议快照/载荷涉及的员工稿字段
SNAPSHOT_KEYS = (
    "category", "description", "payer_type", "payer_name", "paid_cents", "business_cents",
    "private_cents", "service_start", "service_end", "period_basis", "payment_evidence",
)

_CARD_RE = re.compile(r"\b(\d[ -]?){13,19}\b")


def mask_card_numbers(value: Any) -> Any:
    """完整卡号/长账号一律裁剪为尾号四位（私人卡号不下发给助理）。"""
    if not isinstance(value, str) or not value:
        return value

    def _sub(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        return f"****{digits[-4:]}" if len(digits) >= 4 else "****"

    return _CARD_RE.sub(_sub, value)


# ---------------------------------------------------------------- 授权查询

def sweep_expired(conn: sqlite3.Connection) -> int:
    """到期授权自动失效；返回失效条数。"""
    now = iso()
    cur = conn.execute(
        "UPDATE delegations SET status='expired', updated_at=? WHERE status='active' AND expires_at<=?",
        (now, now),
    )
    return cur.rowcount


def get_active_delegation(conn, delegation_id: int) -> sqlite3.Row:
    sweep_expired(conn)
    d = conn.execute("SELECT * FROM delegations WHERE id=?", (delegation_id,)).fetchone()
    if not d:
        raise NotFoundError("受托授权")
    return d


def _assistant_can_access(conn, delegation: sqlite3.Row, user: sqlite3.Row) -> None:
    if user["role"] != "assistant" or delegation["assistant_id"] != user["id"]:
        raise PermissionError_("该受托授权不属于当前助理，无权访问")
    if delegation["status"] != "active":
        raise ConflictError(f"受托授权当前状态为 {delegation['status']}，助理不能再取材料或提交建议",
                            code="delegation_not_active")
    if user["active"] != 1:
        raise PermissionError_("助理账号已停用，所有受托操作终止")


def _employee_owns(conn, delegation: sqlite3.Row, user: sqlite3.Row) -> None:
    if delegation["employee_id"] != user["id"] and user["role"] != "admin":
        raise PermissionError_("只能操作本人发出的受托授权")


def _log_event(conn, delegation_id: int | None, report_id: int, user: sqlite3.Row | None,
               event_type: str, detail: dict[str, Any]) -> None:
    conn.execute(
        """INSERT INTO collaboration_events
               (delegation_id, report_id, actor_id, actor_name, actor_role, event_type, detail_json, created_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (delegation_id, report_id, user["id"] if user else None,
         user["name"] if user else "系统", user["role"] if user else "system",
         event_type, json.dumps(detail, ensure_ascii=False), iso()),
    )


# ---------------------------------------------------------------- 员工：委托/撤权

def create_delegation(conn, user: sqlite3.Row, data: dict[str, Any]) -> sqlite3.Row:
    if user["role"] != "employee":
        raise PermissionError_("只有员工可以为本人的报销单指定受托助理")
    report = conn.execute("SELECT * FROM reports WHERE id=?", (data["report_id"],)).fetchone()
    if not report:
        raise NotFoundError("报销单")
    if report["employee_id"] != user["id"]:
        raise PermissionError_("只能为本人的报销单创建受托授权")
    if report["status"] != "draft":
        raise ConflictError("报销单已正式提交，不能再追加受托授权", code="report_locked")
    assistant = conn.execute(
        "SELECT * FROM users WHERE id=? AND active=1", (data["assistant_id"],)
    ).fetchone()
    if not assistant:
        raise ValidationError_("所选助理不存在或已停用")
    if assistant["role"] != "assistant":
        raise ValidationError_("被授权人必须具有部门助理（assistant）角色")
    if assistant["id"] == user["id"]:
        raise ValidationError_("不能委托给自己")
    # 票据白名单：必须属于本单草稿已认领的票，或员工本人登记的票
    receipt_ids = sorted(set(int(x) for x in data.get("receipt_ids", [])))
    if not receipt_ids:
        raise ValidationError_("必须至少指定一张受托整理的票据")
    placeholders = ",".join("?" * len(receipt_ids))
    rows = conn.execute(
        f"SELECT id, receipt_no, registered_by FROM receipts WHERE id IN ({placeholders})",
        tuple(receipt_ids),
    ).fetchall()
    found = {r["id"]: r for r in rows}
    for rid in receipt_ids:
        rc = found.get(rid)
        if not rc:
            raise ValidationError_(f"票据 id={rid} 不存在")
        if rc["registered_by"] != user["id"] and user["role"] != "admin":
            raise PermissionError_(f"票据 {rc['receipt_no']} 不属于本人，不能纳入受托范围")
    visible = data.get("visible_fields") or DEFAULT_RECEIPT_FIELDS + DEFAULT_LINE_FIELDS
    unknown = set(visible) - set(RECEIPT_FIELD_CATALOG) - set(LINE_FIELD_CATALOG)
    if unknown:
        raise ValidationError_(f"未知的可见字段：{sorted(unknown)}")
    expires_at = _normalize_expiry(data["expires_at"])
    if expires_at <= iso():
        raise ValidationError_("到期日必须晚于当前时间")
    # 同一报销单对同一助理只能有一份有效授权
    dup = conn.execute(
        "SELECT id FROM delegations WHERE report_id=? AND assistant_id=? AND status='active'",
        (report["id"], assistant["id"]),
    ).fetchone()
    if dup:
        raise ConflictError("该助理对本报销单已有有效受托授权，请勿重复创建", code="delegation_exists")
    code = gen_code("DLG")
    ts = iso()
    cur = conn.execute(
        """INSERT INTO delegations
               (code, report_id, employee_id, assistant_id, visible_fields_json, receipt_scope_json,
                expires_at, status, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?, 'active', ?, ?)""",
        (code, report["id"], user["id"], assistant["id"],
         json.dumps(visible, ensure_ascii=False), json.dumps(receipt_ids), expires_at, ts, ts),
    )
    did = cur.lastrowid
    _log_event(conn, did, report["id"], user, "delegation.create",
               {"code": code, "assistant": assistant["name"], "receipt_ids": receipt_ids,
                "visible_fields": visible, "expires_at": expires_at,
                "note": data.get("note", "")})
    audit(conn, actor_id=user["id"], actor_name=user["name"], action="delegation.create",
          entity_type="delegation", entity_id=did,
          detail={"code": code, "report_id": report["id"], "assistant_id": assistant["id"],
                  "receipt_ids": receipt_ids, "expires_at": expires_at})
    return conn.execute("SELECT * FROM delegations WHERE id=?", (did,)).fetchone()


def revoke_delegation(conn, user: sqlite3.Row, delegation_id: int, reason: str) -> sqlite3.Row:
    d = get_active_delegation(conn, delegation_id)
    _employee_owns(conn, d, user)
    if d["status"] != "active":
        raise ConflictError(f"授权状态为 {d['status']}，无需撤销", code="delegation_not_active")
    ts = iso()
    conn.execute(
        "UPDATE delegations SET status='revoked', revoke_reason=?, revoked_at=?, updated_at=? WHERE id=?",
        (reason or "员工主动撤权", ts, ts, delegation_id),
    )
    # 已有建议保留为受限记录，由员工明确处理；不恢复旧会话继续代报
    _log_event(conn, delegation_id, d["report_id"], user, "delegation.revoke",
               {"reason": reason, "kept_suggestions": "已有建议保留为受限记录，需员工明确处理"})
    audit(conn, actor_id=user["id"], actor_name=user["name"], action="delegation.revoke",
          entity_type="delegation", entity_id=delegation_id, detail={"reason": reason})
    return conn.execute("SELECT * FROM delegations WHERE id=?", (delegation_id,)).fetchone()


def deactivate_assistant(conn, actor: sqlite3.Row, assistant_id: int, reason: str) -> dict:
    """助理离职/停用：终止其全部授权；已有建议保留为受限记录。"""
    if actor["role"] != "admin":
        raise PermissionError_("只有管理员可以停用助理账号")
    a = conn.execute("SELECT * FROM users WHERE id=?", (assistant_id,)).fetchone()
    if not a:
        raise NotFoundError("用户")
    if a["role"] != "assistant":
        raise ValidationError_("该用户不是部门助理")
    ts = iso()
    conn.execute("UPDATE users SET active=0, deactivated_at=? WHERE id=?", (ts, assistant_id))
    cur = conn.execute(
        "UPDATE delegations SET status='revoked', revoke_reason=?, revoked_at=?, updated_at=?"
        " WHERE assistant_id=? AND status='active'",
        (f"助理离职/停用：{reason or '账号停用'}", ts, ts, assistant_id),
    )
    for d in conn.execute("SELECT * FROM delegations WHERE assistant_id=?", (assistant_id,)).fetchall():
        _log_event(conn, d["id"], d["report_id"], actor, "delegation.assistant_deactivated",
                   {"assistant": a["name"], "reason": reason})
    audit(conn, actor_id=actor["id"], actor_name=actor["name"], action="assistant.deactivate",
          entity_type="user", entity_id=assistant_id,
          detail={"revoked_delegations": cur.rowcount, "reason": reason})
    return {"assistant_id": assistant_id, "revoked_delegations": cur.rowcount, "deactivated_at": ts}


# ---------------------------------------------------------------- 服务端裁剪

def _visible_fields(delegation: sqlite3.Row) -> set[str]:
    return set(json.loads(delegation["visible_fields_json"] or "[]"))


def crop_receipt(conn, delegation: sqlite3.Row, receipt: sqlite3.Row) -> dict[str, Any]:
    """按授权字段白名单裁剪票面；白名单之外的字段根本不进入响应（非前端遮罩）。"""
    fields = _visible_fields(delegation)
    d = dict(receipt)
    out: dict[str, Any] = {"id": receipt["id"], "_cropped": True}
    mapping = {
        "receipt_no": "receipt_no", "issuer": "issuer", "kind": "kind", "title": "title",
        "total_cents": "total_cents", "period_evidence": "period_evidence", "file_name": "file_name",
    }
    for f, col in mapping.items():
        if f in fields and col in d:
            out[col] = mask_card_numbers(d[col])
    if "service_dates" in fields:
        out["service_start"] = d.get("service_start")
        out["service_end"] = d.get("service_end")
    if "sample" in fields:
        sample = json.loads(d.get("sample_json") or "{}")
        out["sample"] = _crop_sample(sample)
    out["_allowed_fields"] = sorted(f for f in fields if f in RECEIPT_FIELD_CATALOG)
    return out


def _crop_sample(sample: Any) -> Any:
    """结构化票面明细中的长账号裁剪；私人延住标注保留（属于票面事实，不是费用行私人金额）。"""
    if isinstance(sample, dict):
        return {k: _crop_sample(v) for k, v in sample.items()}
    if isinstance(sample, list):
        return [_crop_sample(v) for v in sample]
    return mask_card_numbers(sample)


def crop_line(delegation: sqlite3.Row, line: sqlite3.Row) -> dict[str, Any]:
    """裁剪员工稿：私人消费行金额等始终隐藏，其余按白名单，文本中的完整卡号裁剪。"""
    fields = _visible_fields(delegation)
    d = dict(line)
    out: dict[str, Any] = {"id": line["id"], "seq": line["seq"], "receipt_id": line["receipt_id"],
                          "_cropped": True}
    simple = {
        "category": "category", "description": "description", "business_cents": "business_cents",
        "payer_type": "payer_type", "payer_name": "payer_name", "period_basis": "period_basis",
        "payment_evidence": "payment_evidence",
    }
    for f, col in simple.items():
        if f in fields and col in d:
            v = d[col]
            out[col] = mask_card_numbers(v) if isinstance(v, str) else v
    if "service_dates" in fields:
        out["service_start"] = d.get("service_start")
        out["service_end"] = d.get("service_end")
    # 私人消费行、核定信息、补证附件等无论如何都不发给助理
    out["private_cents"] = None
    out["_private_cents_hidden"] = True
    out["_allowed_fields"] = sorted(f for f in fields if f in LINE_FIELD_CATALOG)
    return out


# ---------------------------------------------------------------- 助理工作台

def assistant_workspace(conn, user: sqlite3.Row) -> dict[str, Any]:
    if user["role"] != "assistant":
        raise PermissionError_("只有部门助理可以访问受托工作台")
    sweep_expired(conn)
    delegations = conn.execute(
        "SELECT * FROM delegations WHERE assistant_id=? ORDER BY status='active' DESC, id DESC",
        (user["id"],),
    ).fetchall()
    items = []
    for d in delegations:
        items.append(_workspace_item(conn, user, d))
    return {"assistant": {"id": user["id"], "name": user["name"]}, "delegations": items}


def _workspace_item(conn, user: sqlite3.Row, d: sqlite3.Row) -> dict[str, Any]:
    report = conn.execute("SELECT * FROM reports WHERE id=?", (d["report_id"],)).fetchone()
    trip = conn.execute("SELECT * FROM trips WHERE id=?", (report["trip_id"],)).fetchone()
    employee = conn.execute("SELECT * FROM users WHERE id=?", (d["employee_id"],)).fetchone()
    receipt_ids = json.loads(d["receipt_scope_json"] or "[]")
    active = d["status"] == "active" and user["active"] == 1
    receipts = []
    if active:  # 撤权/到期/离职后停止新材料下发
        ph = ",".join("?" * len(receipt_ids))
        for rc in conn.execute(f"SELECT * FROM receipts WHERE id IN ({ph})", tuple(receipt_ids)).fetchall():
            receipts.append(crop_receipt(conn, d, rc))
    lines = []
    if active:
        for ln in conn.execute(
            "SELECT * FROM expense_lines WHERE report_id=? ORDER BY seq", (d["report_id"],)
        ).fetchall():
            if ln["receipt_id"] in receipt_ids:
                lines.append(crop_line(d, ln))
    pending = conn.execute(
        "SELECT COUNT(*) c FROM assistant_suggestions WHERE delegation_id=? AND status='pending'",
        (d["id"],),
    ).fetchone()["c"]
    return {
        "id": d["id"], "code": d["code"], "status": d["status"], "expires_at": d["expires_at"],
        "revoke_reason": d["revoke_reason"],
        "report": {"id": report["id"], "code": report["code"], "title": report["title"],
                   "status": report["status"]},
        "trip": {"code": trip["code"], "purpose": trip["purpose"],
                 "start_date": trip["start_date"], "end_date": trip["end_date"],
                 "approved_scope": json.loads(trip["approved_scope_json"] or "{}")},
        "employee": {"id": employee["id"], "name": employee["name"], "department": employee["department"]},
        "receipts": receipts, "lines": lines,
        "pending_suggestions": pending,
        "materials_stopped": not active,
        "visible_receipt_fields": sorted(f for f in _visible_fields(d) if f in RECEIPT_FIELD_CATALOG),
        "visible_line_fields": sorted(f for f in _visible_fields(d) if f in LINE_FIELD_CATALOG),
    }


def assistant_delegation_detail(conn, user: sqlite3.Row, delegation_id: int) -> dict[str, Any]:
    d = get_active_delegation(conn, delegation_id)
    _assistant_can_access(conn, d, user)
    item = _workspace_item(conn, user, d)
    suggs = conn.execute(
        "SELECT * FROM assistant_suggestions WHERE delegation_id=? ORDER BY id DESC", (delegation_id,)
    ).fetchall()
    item["suggestions"] = [suggestion_dict(conn, s) for s in suggs]
    item["questions"] = [suggestion_dict(conn, s) for s in suggs if s["kind"] == "question"]
    return item


# ---------------------------------------------------------------- 建议与问题

def _find_line_for_receipt(conn, report_id: int, receipt_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM expense_lines WHERE report_id=? AND receipt_id=? AND status='draft' ORDER BY id DESC LIMIT 1",
        (report_id, receipt_id),
    ).fetchone()


def _snapshot(line: sqlite3.Row | None) -> dict[str, Any] | None:
    if line is None:
        return None
    return {k: (line[k] if k in line.keys() else None) for k in SNAPSHOT_KEYS}


def recompute_conflict(conn, sugg: sqlite3.Row) -> str:
    """根据员工稿当前值与建议原值快照重新判定：员工稿已变 → conflict；行被删 → obsolete。"""
    if sugg["status"] != "pending":
        return sugg["conflict_state"]
    line = None
    if sugg["line_id"]:
        line = conn.execute("SELECT * FROM expense_lines WHERE id=?", (sugg["line_id"],)).fetchone()
    if line is None:
        line = _find_line_for_receipt(conn, sugg["report_id"], sugg["receipt_id"])
    base = json.loads(sugg["base_snapshot_json"] or "null")
    if line is None:
        state = "obsolete" if base is not None else "none"
    elif base is None:
        state = "conflict"  # 员工在建议之后已自行建行，助理建议需要员工对照裁决
    else:
        current = {k: (line[k] if k in line.keys() else None) for k in SNAPSHOT_KEYS}
        state = "conflict" if current != base else "none"
    if state != sugg["conflict_state"]:
        conn.execute("UPDATE assistant_suggestions SET conflict_state=? WHERE id=?",
                     (state, sugg["id"]))
    return state


def create_suggestion(conn, user: sqlite3.Row, delegation_id: int, data: dict[str, Any]) -> sqlite3.Row:
    d = get_active_delegation(conn, delegation_id)
    _assistant_can_access(conn, d, user)
    receipt_ids = json.loads(d["receipt_scope_json"] or "[]")
    if int(data["receipt_id"]) not in receipt_ids:
        raise PermissionError_("该票据不在本报销单的受托票据范围内，助理无权整理")
    receipt = conn.execute("SELECT * FROM receipts WHERE id=?", (data["receipt_id"],)).fetchone()
    if not receipt:
        raise NotFoundError("票据")
    paid = int(data["paid_cents"]); biz = int(data["business_cents"])
    if biz < 0 or biz > paid:
        raise ValidationError_("公务金额不能为负且不能超过票面实付金额")
    priv = paid - biz  # 私人拆分由服务端推导，助理不接触私人消费行
    if data.get("payer_type") == "third_party" and not (data.get("payer_name") or "").strip():
        raise ValidationError_("他人代付必须登记真实付款人姓名")
    # 受托边界：助理不能改收款账户/借款人等，这里仅落草稿字段，无任何资金/审批动作
    line = _find_line_for_receipt(conn, d["report_id"], receipt["id"])
    if data.get("line_id") and (not line or line["id"] != int(data["line_id"])):
        raise ConflictError("指定的费用行不存在或不属于该票据的草稿行", code="line_mismatch")
    payload = {
        "category": data.get("category", "其他"), "description": data.get("description", ""),
        "payer_type": data.get("payer_type", "self"), "payer_name": data.get("payer_name", ""),
        "paid_cents": paid, "business_cents": biz, "private_cents": priv,
        "service_start": data.get("service_start") or receipt["service_start"],
        "service_end": data.get("service_end") or receipt["service_end"],
        "period_basis": data.get("period_basis", ""),
        "payment_evidence": mask_card_numbers(data.get("payment_evidence", "")),
        "note": data.get("note", ""),
    }
    # 同票旧的待处理建议被新建议取代（原值快照各自保留，仍可追查）
    conn.execute(
        "UPDATE assistant_suggestions SET status='superseded', updated_at=? "
        "WHERE delegation_id=? AND receipt_id=? AND kind='line_draft' AND status='pending'",
        (iso(), delegation_id, receipt["id"]),
    )
    ts = iso()
    cur = conn.execute(
        """INSERT INTO assistant_suggestions
               (delegation_id, report_id, receipt_id, line_id, kind, status, payload_json,
                base_snapshot_json, conflict_state, created_by, created_by_name, created_at, updated_at)
           VALUES (?,?,?,?, 'line_draft', 'pending', ?,?, 'none', ?, ?, ?, ?)""",
        (delegation_id, d["report_id"], receipt["id"], line["id"] if line else None,
         json.dumps(payload, ensure_ascii=False), json.dumps(_snapshot(line), ensure_ascii=False),
         user["id"], user["name"], ts, ts),
    )
    sid = cur.lastrowid
    state = recompute_conflict(conn, conn.execute("SELECT * FROM assistant_suggestions WHERE id=?", (sid,)).fetchone())
    _log_event(conn, delegation_id, d["report_id"], user, "suggestion.create",
               {"suggestion_id": sid, "receipt_no": receipt["receipt_no"],
                "paid_cents": paid, "business_cents": biz, "conflict_state": state})
    audit(conn, actor_id=user["id"], actor_name=user["name"], action="suggestion.create",
          entity_type="assistant_suggestion", entity_id=sid,
          detail={"delegation_id": delegation_id, "receipt_id": receipt["id"],
                  "paid_cents": paid, "business_cents": biz})
    return conn.execute("SELECT * FROM assistant_suggestions WHERE id=?", (sid,)).fetchone()


def ask_question(conn, user: sqlite3.Row, delegation_id: int, data: dict[str, Any]) -> sqlite3.Row:
    d = get_active_delegation(conn, delegation_id)
    _assistant_can_access(conn, d, user)
    receipt_ids = json.loads(d["receipt_scope_json"] or "[]")
    if int(data["receipt_id"]) not in receipt_ids:
        raise PermissionError_("该票据不在受托票据范围内")
    receipt = conn.execute("SELECT * FROM receipts WHERE id=?", (data["receipt_id"],)).fetchone()
    line = _find_line_for_receipt(conn, d["report_id"], receipt["id"])
    ts = iso()
    cur = conn.execute(
        """INSERT INTO assistant_suggestions
               (delegation_id, report_id, receipt_id, line_id, kind, status, payload_json,
                base_snapshot_json, conflict_state, created_by, created_by_name, created_at, updated_at)
           VALUES (?,?,?,?, 'question', 'pending', ?,?, 'none', ?, ?, ?, ?)""",
        (delegation_id, d["report_id"], receipt["id"], line["id"] if line else None,
         json.dumps({"question": data["question"]}, ensure_ascii=False),
         json.dumps(_snapshot(line), ensure_ascii=False), user["id"], user["name"], ts, ts),
    )
    sid = cur.lastrowid
    _log_event(conn, delegation_id, d["report_id"], user, "question.ask",
               {"suggestion_id": sid, "receipt_no": receipt["receipt_no"], "question": data["question"]})
    audit(conn, actor_id=user["id"], actor_name=user["name"], action="question.ask",
          entity_type="assistant_suggestion", entity_id=sid,
          detail={"receipt_id": receipt["id"], "question": data["question"]})
    return conn.execute("SELECT * FROM assistant_suggestions WHERE id=?", (sid,)).fetchone()


def answer_question(conn, user: sqlite3.Row, suggestion_id: int, answer: str) -> sqlite3.Row:
    s = conn.execute("SELECT * FROM assistant_suggestions WHERE id=?", (suggestion_id,)).fetchone()
    if not s:
        raise NotFoundError("缺材料问题")
    d = get_active_delegation(conn, s["delegation_id"])
    if s["kind"] != "question":
        raise ValidationError_("该建议不是缺材料问题")
    if d["employee_id"] != user["id"] and user["role"] != "admin":
        raise PermissionError_("只有委托员工本人可以答复助理的问题")
    if s["status"] != "pending":
        raise ConflictError(f"问题状态为 {s['status']}，不能重复答复", code="suggestion_decided")
    payload = json.loads(s["payload_json"] or "{}")
    payload["answer"] = answer
    ts = iso()
    conn.execute(
        "UPDATE assistant_suggestions SET status='answered', payload_json=?, decided_by=?, decided_at=?, updated_at=? WHERE id=?",
        (json.dumps(payload, ensure_ascii=False), user["id"], ts, ts, suggestion_id),
    )
    _log_event(conn, d["id"], d["report_id"], user, "question.answer",
               {"suggestion_id": suggestion_id, "answer": answer})
    audit(conn, actor_id=user["id"], actor_name=user["name"], action="question.answer",
          entity_type="assistant_suggestion", entity_id=suggestion_id, detail={})
    return conn.execute("SELECT * FROM assistant_suggestions WHERE id=?", (suggestion_id,)).fetchone()


# ---------------------------------------------------------------- 员工裁决建议

def decide_suggestion(conn, user: sqlite3.Row, suggestion_id: int, action: str, note: str) -> sqlite3.Row:
    s = conn.execute("SELECT * FROM assistant_suggestions WHERE id=?", (suggestion_id,)).fetchone()
    if not s:
        raise NotFoundError("助理建议")
    d = get_active_delegation(conn, s["delegation_id"])
    if d["employee_id"] != user["id"] and user["role"] != "admin":
        raise PermissionError_("只有委托员工本人可以裁决助理建议")
    if s["kind"] != "line_draft":
        raise ValidationError_("缺材料问题请走答复接口")
    if s["status"] != "pending":
        raise ConflictError(f"建议状态为 {s['status']}，已裁决过", code="suggestion_decided")
    if action not in ("accept", "reject"):
        raise ValidationError_("裁决动作必须是 accept 或 reject")
    state = recompute_conflict(conn, s)
    ts = iso()
    if action == "reject":
        conn.execute(
            "UPDATE assistant_suggestions SET status='rejected', conflict_state=?, employee_decision_note=?,"
            " decided_by=?, decided_at=?, updated_at=? WHERE id=?",
            (state, note, user["id"], ts, ts, suggestion_id),
        )
        _log_event(conn, d["id"], d["report_id"], user, "suggestion.reject",
                   {"suggestion_id": suggestion_id, "note": note, "conflict_state": state})
        audit(conn, actor_id=user["id"], actor_name=user["name"], action="suggestion.reject",
              entity_type="assistant_suggestion", entity_id=suggestion_id,
              detail={"note": note, "conflict_state": state})
        return conn.execute("SELECT * FROM assistant_suggestions WHERE id=?", (suggestion_id,)).fetchone()
    # 采纳：把助理建议写入员工稿（实际操作者标注为助理代填，采纳动作为员工本人）
    payload = json.loads(s["payload_json"] or "{}")
    line = _apply_suggestion_to_line(conn, d, s, payload)
    conn.execute(
        "UPDATE assistant_suggestions SET status='accepted', conflict_state=?, employee_decision_note=?,"
        " line_id=?, decided_by=?, decided_at=?, updated_at=? WHERE id=?",
        (state, note, line["id"], user["id"], ts, ts, suggestion_id),
    )
    _log_event(conn, d["id"], d["report_id"], user, "suggestion.accept",
               {"suggestion_id": suggestion_id, "line_id": line["id"],
                "assistant": s["created_by_name"], "conflict_state": state,
                "note": "员工本人核实后采纳助理代填，真实性责任仍在员工"})
    audit(conn, actor_id=user["id"], actor_name=user["name"], action="suggestion.accept",
          entity_type="assistant_suggestion", entity_id=suggestion_id,
          detail={"line_id": line["id"], "assistant_id": s["created_by"], "conflict_state": state})
    return conn.execute("SELECT * FROM assistant_suggestions WHERE id=?", (suggestion_id,)).fetchone()


def _apply_suggestion_to_line(conn, d: sqlite3.Row, s: sqlite3.Row, payload: dict[str, Any]) -> sqlite3.Row:
    """采纳建议：新建或更新员工稿费用行；实际填稿人记为助理，采纳后该行需员工重新逐票核实。"""
    from .services import _reset_line_verifications  # 避免循环导入

    assistant = conn.execute("SELECT * FROM users WHERE id=?", (s["created_by"],)).fetchone()
    ts = iso()
    source = f"assistant_suggestion:{s['id']}"
    existing = None
    if s["line_id"]:
        existing = conn.execute("SELECT * FROM expense_lines WHERE id=?", (s["line_id"],)).fetchone()
    if existing is None:
        existing = _find_line_for_receipt(conn, d["report_id"], s["receipt_id"])
    if existing is not None:
        before = line_fingerprint(existing)
        conn.execute(
            """UPDATE expense_lines SET category=?, description=?, payer_type=?, payer_name=?,
                   paid_cents=?, business_cents=?, private_cents=?, service_start=?, service_end=?,
                   period_basis=?, payment_evidence=?, last_edited_by=?, last_edited_by_name=?,
                   last_edit_source=?, updated_at=? WHERE id=?""",
            (payload["category"], payload["description"], payload["payer_type"], payload["payer_name"],
             payload["paid_cents"], payload["business_cents"], payload["private_cents"],
             payload["service_start"], payload["service_end"], payload["period_basis"],
             payload["payment_evidence"], assistant["id"], assistant["name"], source, ts, existing["id"]),
        )
        line = conn.execute("SELECT * FROM expense_lines WHERE id=?", (existing["id"],)).fetchone()
        if line_fingerprint(line) != before:
            _reset_line_verifications(conn, d["report_id"], line["id"], "员工采纳助理建议，代填内容变更")
        return line
    # 员工尚未建行：采纳时以助理代填身份建行
    seq_row = conn.execute(
        "SELECT COALESCE(MAX(seq),0)+1 s FROM expense_lines WHERE report_id=?", (d["report_id"],)
    ).fetchone()
    cur = conn.execute(
        """INSERT INTO expense_lines (report_id, seq, receipt_id, category, description, payer_type,
               payer_name, paid_cents, business_cents, private_cents, service_start, service_end,
               period_basis, status, payment_evidence, last_edited_by, last_edited_by_name,
               last_edit_source, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?, 'draft', ?,?,?, ?, ?, ?)""",
        (d["report_id"], seq_row["s"], s["receipt_id"], payload["category"], payload["description"],
         payload["payer_type"], payload["payer_name"], payload["paid_cents"], payload["business_cents"],
         payload["private_cents"], payload["service_start"], payload["service_end"],
         payload["period_basis"], payload["payment_evidence"],
         assistant["id"], assistant["name"], source, ts, ts),
    )
    return conn.execute("SELECT * FROM expense_lines WHERE id=?", (cur.lastrowid,)).fetchone()


# ---------------------------------------------------------------- 员工逐票核实

def verify_line(conn, user: sqlite3.Row, report_id: int, line_id: int, note: str) -> sqlite3.Row:
    report = conn.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
    if not report:
        raise NotFoundError("报销单")
    if report["employee_id"] != user["id"] and user["role"] != "admin":
        raise PermissionError_("只有员工本人可以逐票核实本人费用行")
    if report["status"] != "draft":
        raise ConflictError("报销单不在草稿状态，不能核实")
    line = conn.execute("SELECT * FROM expense_lines WHERE id=?", (line_id,)).fetchone()
    if not line or line["report_id"] != report_id:
        raise NotFoundError("费用行")
    ts = iso()
    conn.execute("UPDATE line_verifications SET status='reset', reset_at=? WHERE line_id=? AND status='verified'",
                 (ts, line_id))
    cur = conn.execute(
        """INSERT INTO line_verifications
               (report_id, line_id, fingerprint_json, status, verified_by, verified_by_name, note, created_at)
           VALUES (?,?,?, 'verified', ?,?,?,?)""",
        (report_id, line_id, json.dumps(line_fingerprint(line), ensure_ascii=False),
         user["id"], user["name"], note or "员工本人逐票核实：票、金额、用途与付款依据一致", ts),
    )
    _log_event(conn, None, report_id, user, "line.verify",
               {"line_id": line_id, "seq": line["seq"], "verification_id": cur.lastrowid,
                "source": line["last_edit_source"], "filled_by": line["last_edited_by_name"]})
    audit(conn, actor_id=user["id"], actor_name=user["name"], action="line.verify",
          entity_type="expense_line", entity_id=line_id,
          detail={"source": line["last_edit_source"], "filled_by": line["last_edited_by_name"]})
    return conn.execute("SELECT * FROM line_verifications WHERE id=?", (cur.lastrowid,)).fetchone()


# ---------------------------------------------------------------- 序列化与责任视图

def suggestion_dict(conn, s: sqlite3.Row) -> dict[str, Any]:
    state = recompute_conflict(conn, s)
    d = dict(s)
    d["payload"] = json.loads(s["payload_json"] or "{}")
    d["base_snapshot"] = json.loads(s["base_snapshot_json"] or "null")
    d["conflict_state"] = state
    receipt = conn.execute("SELECT receipt_no, issuer, total_cents FROM receipts WHERE id=?",
                           (s["receipt_id"],)).fetchone()
    d["receipt_no"] = receipt["receipt_no"] if receipt else ""
    d["issuer"] = receipt["issuer"] if receipt else ""
    d["receipt_total_cents"] = receipt["total_cents"] if receipt else None
    decider = conn.execute("SELECT name FROM users WHERE id=?", (s["decided_by"],)).fetchone() if s["decided_by"] else None
    d["decided_by_name"] = decider["name"] if decider else None
    # 助理侧响应同样裁剪卡号
    if isinstance(d["payload"], dict):
        d["payload"] = {k: (mask_card_numbers(v) if isinstance(v, str) else v) for k, v in d["payload"].items()}
    return d


def delegation_dict(conn, d: sqlite3.Row) -> dict[str, Any]:
    out = dict(d)
    out["visible_fields"] = json.loads(d["visible_fields_json"] or "[]")
    out["receipt_scope"] = json.loads(d["receipt_scope_json"] or "[]")
    assistant = conn.execute("SELECT id, name, username, role, active FROM users WHERE id=?",
                             (d["assistant_id"],)).fetchone()
    out["assistant"] = dict(assistant) if assistant else None
    employee = conn.execute("SELECT id, name FROM users WHERE id=?", (d["employee_id"],)).fetchone()
    out["employee"] = dict(employee) if employee else None
    suggs = conn.execute(
        "SELECT * FROM assistant_suggestions WHERE delegation_id=? ORDER BY id", (d["id"],)
    ).fetchall()
    out["suggestions"] = [suggestion_dict(conn, s) for s in suggs]
    out["pending_count"] = sum(1 for s in suggs if s["status"] == "pending")
    out["conflict_count"] = sum(1 for s in suggs if s["status"] == "pending"
                                and recompute_conflict(conn, s) == "conflict")
    return out


def collaboration_view(conn, report_id: int) -> dict[str, Any]:
    """责任追查页：委托、建议/问题、逐票核实、本人声明、协作事件（含真实操作者）。"""
    report = conn.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
    if not report:
        raise NotFoundError("报销单")
    delegations = conn.execute(
        "SELECT * FROM delegations WHERE report_id=? ORDER BY id", (report_id,)
    ).fetchall()
    suggs = conn.execute(
        "SELECT * FROM assistant_suggestions WHERE report_id=? ORDER BY id", (report_id,)
    ).fetchall()
    verifs = conn.execute(
        "SELECT * FROM line_verifications WHERE report_id=? ORDER BY id", (report_id,)
    ).fetchall()
    decls = conn.execute(
        "SELECT * FROM truth_declarations WHERE report_id=? ORDER BY id DESC", (report_id,)
    ).fetchall()
    events = conn.execute(
        "SELECT * FROM collaboration_events WHERE report_id=? ORDER BY id", (report_id,)
    ).fetchall()
    return {
        "report_id": report_id,
        "delegations": [delegation_dict(conn, d) for d in delegations],
        "suggestions": [suggestion_dict(conn, s) for s in suggs],
        "verifications": [
            {**dict(v), "fingerprint": json.loads(v["fingerprint_json"] or "{}")} for v in verifs
        ],
        "declarations": [
            {**dict(x), "line_fingerprints": json.loads(x["line_fingerprints_json"] or "[]")} for x in decls
        ],
        "events": [
            {**dict(e), "detail": json.loads(e["detail_json"] or "{}")} for e in events
        ],
    }


def employee_delegations(conn, user: sqlite3.Row) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM delegations WHERE employee_id=? ORDER BY id DESC", (user["id"],)
    ).fetchall()
    return [delegation_dict(conn, d) for d in rows]


def _normalize_expiry(value: str) -> str:
    value = (value or "").strip()
    if not value:
        raise ValidationError_("到期日不能为空")
    if len(value) == 10:  # yyyy-mm-dd → 当天 23:59:59 +08:00
        try:
            dt = datetime.strptime(value, "%Y-%m-%d")
        except ValueError as exc:
            raise ValidationError_("到期日格式应为 yyyy-mm-dd 或 ISO 时间") from exc
        return dt.strftime(f"%Y-%m-%dT23:59:59+08:00")
    # 已是 ISO 串
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationError_("到期日格式无法解析") from exc
    return value
