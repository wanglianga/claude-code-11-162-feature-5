"""领域服务：行程、票据、报销行、核定、借款、结算、收付款模拟、关单、追偿。

结算组织协议（本公司唯一实现）：**净额结清（net-offset）**
  报销单全部费用行核定终态后，按核定合计 E 与该行程已到账借款余额 L 一次性轧差：
    offset = min(E, L)；E > L 时仅生成一笔 E-L 的净额付款；
    L > E 时建立 L-E 的员工应还差额（还款到账前借款不清偿）；
  原始借款发放、逐行核定、补证、真实还款、追偿调整、关单均保留事实，不删任何转账。
"""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from typing import Any

from . import ledger as L
from .audit import audit
from .errors import ApiError, ConflictError, NotFoundError, PermissionError_, ValidationError_
from .security import verify_password
from .timeutil import iso, now_cst

# ---------------------------------------------------------------- 基础工具

def gen_code(prefix: str) -> str:
    return f"{prefix}-{now_cst().strftime('%Y%m%d')}-{secrets.token_hex(2).upper()}"


def get_user(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row:
    u = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if not u:
        raise NotFoundError("用户")
    return u


def authenticate(conn: sqlite3.Connection, username: str, password: str) -> sqlite3.Row | None:
    u = conn.execute("SELECT * FROM users WHERE username=? AND active=1", (username,)).fetchone()
    if not u or not verify_password(password, u["password_hash"]):
        return None
    return u


def payout_label(user: sqlite3.Row) -> str:
    tail = f"{1000 + int(user['id']):04d}"[-4:]
    return f"模拟银行·招商银行储蓄卡 ****{tail}（{user['name']}）"


def ensure_owner(conn: sqlite3.Connection, row: sqlite3.Row, user: sqlite3.Row, what: str = "资源") -> None:
    if row["employee_id"] != user["id"] and user["role"] not in ("admin", "finance"):
        raise PermissionError_(f"只能操作本人的{what}")


# ---------------------------------------------------------------- 组织 / 登录

def change_manager(
    conn: sqlite3.Connection, actor: sqlite3.Row, employee_id: int,
    new_manager_id: int, reason: str, *, at: str | None = None,
) -> dict:
    if actor["role"] != "admin":
        raise PermissionError_("只有管理员/HR 模拟入口可以变更汇报关系")
    emp = get_user(conn, employee_id)
    new_mgr = get_user(conn, new_manager_id)
    if new_mgr["role"] != "manager":
        raise ValidationError_("新直属经理必须具有 manager 角色")
    if new_manager_id == employee_id:
        raise ValidationError_("不能把员工本人设为自己的直属经理")
    old_id = emp["manager_id"]
    if old_id == new_manager_id:
        raise ConflictError("该员工的直属经理已经是所选经理", code="same_manager")
    ts = at or iso()
    conn.execute(
        "INSERT INTO org_changes (employee_id, old_manager_id, new_manager_id, reason, changed_by, created_at)"
        " VALUES (?,?,?,?,?,?)",
        (employee_id, old_id, new_manager_id, reason or "组织调整（虚构演示）", actor["id"], ts),
    )
    conn.execute("UPDATE users SET manager_id=? WHERE id=?", (new_manager_id, employee_id))
    audit(conn, actor_id=actor["id"], actor_name=actor["name"], action="org.change_manager",
          entity_type="user", entity_id=employee_id,
          detail={"old": old_id, "new": new_manager_id, "reason": reason}, at=ts)
    return {"employee_id": employee_id, "old_manager_id": old_id,
            "new_manager_id": new_manager_id, "created_at": ts}


# ---------------------------------------------------------------- 行程

def create_trip(conn: sqlite3.Connection, user: sqlite3.Row, data: dict[str, Any]) -> sqlite3.Row:
    if user["role"] != "employee":
        raise PermissionError_("只有员工可以提交行程申请")
    if data["end_date"] < data["start_date"]:
        raise ValidationError_("结束日期不能早于开始日期")
    code = gen_code("TRIP")
    ts = iso()
    cur = conn.execute(
        """INSERT INTO trips (code, employee_id, purpose, destinations, start_date, end_date,
                              status, submitted_manager_id, submitted_at, created_at, updated_at)
           VALUES (?,?,?,?,?,?, 'submitted', ?, ?, ?, ?)""",
        (code, user["id"], data["purpose"],
         json.dumps(data.get("destinations", []), ensure_ascii=False),
         data["start_date"], data["end_date"], user["manager_id"], ts, ts, ts),
    )
    trip_id = cur.lastrowid
    audit(conn, actor_id=user["id"], actor_name=user["name"], action="trip.submit",
          entity_type="trip", entity_id=trip_id, detail={"code": code, "purpose": data["purpose"]})
    return conn.execute("SELECT * FROM trips WHERE id=?", (trip_id,)).fetchone()


def approve_trip(
    conn: sqlite3.Connection, actor: sqlite3.Row, trip_id: int,
    scope_note: str, approved_scope: dict, note: str, *, at: str | None = None,
) -> sqlite3.Row:
    trip = conn.execute("SELECT * FROM trips WHERE id=?", (trip_id,)).fetchone()
    if not trip:
        raise NotFoundError("行程")
    if actor["role"] not in ("manager", "admin"):
        raise PermissionError_("只有直属经理可以批准行程范围")
    # 经理不能批准本人的行程/费用
    if trip["employee_id"] == actor["id"]:
        raise PermissionError_("经理不能批准本人提交的行程（职责分离）", code="self_approval_blocked")
    emp = get_user(conn, trip["employee_id"])
    if actor["role"] == "manager":
        current_mgr = emp["manager_id"]
        if current_mgr != actor["id"] and trip["submitted_manager_id"] != actor["id"]:
            raise PermissionError_("该行程不在你的直属团队审批范围内")
    if trip["status"] != "submitted":
        raise ConflictError(f"行程当前状态为 {trip['status']}，不能批准", code="bad_trip_status")
    ts = at or iso()
    conn.execute(
        """UPDATE trips SET status='approved', scope_note=?, approved_scope_json=?,
               approved_by=?, approved_at=?, approve_note=?, updated_at=? WHERE id=?""",
        (scope_note, json.dumps(approved_scope or {}, ensure_ascii=False),
         actor["id"], ts, note, ts, trip_id),
    )
    audit(conn, actor_id=actor["id"], actor_name=actor["name"], action="trip.approve",
          entity_type="trip", entity_id=trip_id, detail={"scope_note": scope_note, "at": ts}, at=ts)
    return conn.execute("SELECT * FROM trips WHERE id=?", (trip_id,)).fetchone()


def reject_trip(conn: sqlite3.Connection, actor: sqlite3.Row, trip_id: int, reason: str) -> sqlite3.Row:
    trip = conn.execute("SELECT * FROM trips WHERE id=?", (trip_id,)).fetchone()
    if not trip:
        raise NotFoundError("行程")
    if actor["role"] not in ("manager", "admin"):
        raise PermissionError_()
    if trip["employee_id"] == actor["id"]:
        raise PermissionError_("经理不能驳回本人提交的行程")
    if trip["status"] != "submitted":
        raise ConflictError(f"行程当前状态为 {trip['status']}")
    ts = iso()
    conn.execute(
        "UPDATE trips SET status='rejected', rejected_by=?, rejected_at=?, reject_reason=?, updated_at=? WHERE id=?",
        (actor["id"], ts, reason, ts, trip_id),
    )
    audit(conn, actor_id=actor["id"], actor_name=actor["name"], action="trip.reject",
          entity_type="trip", entity_id=trip_id, detail={"reason": reason})
    return conn.execute("SELECT * FROM trips WHERE id=?", (trip_id,)).fetchone()


# ---------------------------------------------------------------- 票据

def _hash_content(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def register_receipt(conn: sqlite3.Connection, user: sqlite3.Row, data: dict[str, Any]) -> tuple[sqlite3.Row, bool, str]:
    """登记票据。返回 (receipt, created, dedup_reason)。

    身份规则：
      1) 内容哈希相同（电子文件改名/另存）→ 认定同一张票，只追加文件名别名；
      2) (票据号码, 开票方) 相同 → 同一原票据身份；
      3) 否则新建。改名不生成新票。
    """
    import json
    file_name = (data.get("file_name") or "").strip()
    content_hash = (data.get("content_sha256") or "").strip()
    file_content = data.get("file_content")
    if file_content is not None and file_content != "":
        content_hash = _hash_content(file_content)
    if not content_hash and file_name:
        # 没有真实文件内容时，用“票号+总额+文件名”构造稳定指纹，保证改名场景可演示
        content_hash = _hash_content(f"{data['receipt_no']}|{data.get('issuer','')}|{data['total_cents']}")

    existing = None
    dedup = ""
    if content_hash:
        existing = conn.execute("SELECT * FROM receipts WHERE content_sha256=?", (content_hash,)).fetchone()
        if existing:
            dedup = "content_hash"
    if not existing:
        existing = conn.execute(
            "SELECT * FROM receipts WHERE receipt_no=? AND issuer=?",
            (data["receipt_no"], data.get("issuer", "")),
        ).fetchone()
        if existing:
            dedup = "receipt_identity"

    if existing:
        aliases = json.loads(existing["file_aliases"] or "[]")
        names = [existing["file_name"]] + aliases
        if file_name and file_name not in names:
            aliases.append(file_name)
            conn.execute("UPDATE receipts SET file_aliases=? WHERE id=?",
                        (json.dumps(aliases, ensure_ascii=False), existing["id"]))
        if not existing["content_sha256"] and content_hash:
            conn.execute("UPDATE receipts SET content_sha256=? WHERE id=?", (content_hash, existing["id"]))
        audit(conn, actor_id=user["id"], actor_name=user["name"], action="receipt.dedup",
              entity_type="receipt", entity_id=existing["id"],
              detail={"reason": dedup, "file_name": file_name, "receipt_no": data["receipt_no"]})
        return conn.execute("SELECT * FROM receipts WHERE id=?", (existing["id"],)).fetchone(), False, dedup

    ts = iso()
    aliases = [file_name] if file_name else []
    cur = conn.execute(
        """INSERT INTO receipts (receipt_no, issuer, kind, title, total_cents, currency,
              service_start, service_end, period_evidence, file_name, file_aliases,
              content_sha256, sample_json, registered_by, created_at)
           VALUES (?,?,?,?,?,'CNY',?,?,?,?,?,?,?,?,?)""",
        (data["receipt_no"], data.get("issuer", ""), data.get("kind", "other"),
         data.get("title", ""), int(data["total_cents"]),
         data.get("service_start"), data.get("service_end"), data.get("period_evidence", ""),
         file_name, json.dumps(aliases, ensure_ascii=False), content_hash,
         json.dumps(data.get("sample", {}), ensure_ascii=False), user["id"], ts),
    )
    rid = cur.lastrowid
    audit(conn, actor_id=user["id"], actor_name=user["name"], action="receipt.register",
          entity_type="receipt", entity_id=rid, detail={"receipt_no": data["receipt_no"], "total_cents": data["total_cents"]})
    return conn.execute("SELECT * FROM receipts WHERE id=?", (rid,)).fetchone(), True, "new"


# ---------------------------------------------------------------- 报销单与费用行

def create_report(conn: sqlite3.Connection, user: sqlite3.Row, trip_id: int, title: str) -> sqlite3.Row:
    trip = conn.execute("SELECT * FROM trips WHERE id=?", (trip_id,)).fetchone()
    if not trip:
        raise NotFoundError("行程")
    if trip["employee_id"] != user["id"] and user["role"] != "admin":
        raise PermissionError_("只能为本人行程创建报销单")
    if trip["status"] != "approved":
        raise ConflictError("行程尚未经经理批准范围，不能创建报销单", code="trip_not_approved")
    dup = conn.execute(
        "SELECT id FROM reports WHERE trip_id=? AND status!='cancelled'", (trip_id,)
    ).fetchone()
    if dup:
        raise ConflictError("该行程已存在报销单（一份行程对应一份报销单，逐行登记费用）",
                            code="report_exists", details={"report_id": dup["id"]})
    code = gen_code("RB")
    ts = iso()
    cur = conn.execute(
        """INSERT INTO reports (code, employee_id, trip_id, title, status, created_at, updated_at)
           VALUES (?,?,?,?, 'draft', ?, ?)""",
        (code, trip["employee_id"], trip_id, title or f"{trip['purpose']}报销", ts, ts),
    )
    rid = cur.lastrowid
    audit(conn, actor_id=user["id"], actor_name=user["name"], action="report.create",
          entity_type="report", entity_id=rid, detail={"code": code})
    return conn.execute("SELECT * FROM reports WHERE id=?", (rid,)).fetchone()


def _get_report_owned(conn, user, report_id) -> sqlite3.Row:
    r = conn.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
    if not r:
        raise NotFoundError("报销单")
    ensure_owner(conn, r, user, "报销单")
    return r


def add_line(conn: sqlite3.Connection, user: sqlite3.Row, report_id: int, data: dict[str, Any]) -> sqlite3.Row:
    r = _get_report_owned(conn, user, report_id)
    if r["status"] != "draft":
        raise ConflictError("报销单已提交，不能再新增费用行；如需变更请联系财务退回", code="report_locked")
    receipt = conn.execute("SELECT * FROM receipts WHERE id=?", (data["receipt_id"],)).fetchone()
    if not receipt:
        raise NotFoundError("票据")
    # 票据占用判定（服务层宽判定 + 数据库部分唯一索引双保险）
    from .serializers import find_occupancy
    occ = find_occupancy(conn, receipt["id"])
    if occ and occ["report_id"] != report_id:
        raise ConflictError(
            f"票据 {receipt['receipt_no']} 已被报销单 {occ['report_code']}（{occ['employee_name']}）"
            f"以状态「{occ['line_status']}」有效占用，不能重复认领",
            code="receipt_occupied", details={"occupancy": occ},
        )
    paid = int(data["paid_cents"])
    biz = int(data["business_cents"])
    priv = int(data["private_cents"])
    if biz + priv != paid:
        raise ValidationError_(
            f"公务部分 {biz} 分 + 私人部分 {priv} 分必须等于实付 {paid} 分（原票金额与个人负担都要保留）"
        )
    if data.get("payer_type") == "third_party" and not (data.get("payer_name") or "").strip():
        raise ValidationError_("别人代付时必须登记真实付款人姓名")
    seq_row = conn.execute("SELECT COALESCE(MAX(seq),0)+1 s FROM expense_lines WHERE report_id=?", (report_id,)).fetchone()
    ts = iso()
    try:
        cur = conn.execute(
            """INSERT INTO expense_lines (report_id, seq, receipt_id, category, description,
                  payer_type, payer_name, paid_cents, business_cents, private_cents,
                  service_start, service_end, period_basis, status, payment_evidence,
                  last_edited_by, last_edited_by_name, last_edit_source, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?, 'draft', ?,?,?, 'self', ?, ?)""",
            (report_id, seq_row["s"], receipt["id"], data.get("category", "其他"),
             data.get("description", ""), data.get("payer_type", "self"), data.get("payer_name", ""),
             paid, biz, priv, data.get("service_start") or receipt["service_start"],
             data.get("service_end") or receipt["service_end"], data.get("period_basis", ""),
             data.get("payment_evidence", ""), user["id"], user["name"], ts, ts),
        )
    except sqlite3.IntegrityError as exc:
        raise ConflictError("该票据已有有效占用行，不能重复认领", code="receipt_occupied") from exc
    lid = cur.lastrowid
    conn.execute("UPDATE reports SET updated_at=? WHERE id=?", (ts, report_id))
    audit(conn, actor_id=user["id"], actor_name=user["name"], action="line.add",
          entity_type="expense_line", entity_id=lid,
          detail={"receipt_no": receipt["receipt_no"], "paid_cents": paid, "business_cents": biz,
                  "payment_evidence": data.get("payment_evidence", "")})
    return conn.execute("SELECT * FROM expense_lines WHERE id=?", (lid,)).fetchone()


# 进入逐票核实指纹的字段；其中任一变化都要求员工重新核实
LINE_FINGERPRINT_KEYS = (
    "receipt_id", "category", "description", "payer_type", "payer_name",
    "paid_cents", "business_cents", "private_cents", "service_start", "service_end",
    "period_basis", "payment_evidence",
)


def line_fingerprint(line: sqlite3.Row | dict) -> dict[str, Any]:
    d = dict(line)
    return {k: d.get(k) for k in LINE_FINGERPRINT_KEYS}


def _reset_line_verifications(conn, report_id: int, line_id: int, reason: str) -> None:
    """费用行相关内容变更后，旧核实失效（需员工逐票重核）。"""
    cur = conn.execute(
        "UPDATE line_verifications SET status='reset', reset_at=? WHERE line_id=? AND status='verified'",
        (iso(), line_id),
    )
    if cur.rowcount > 0:
        conn.execute(
            "INSERT INTO collaboration_events (report_id, actor_id, actor_name, actor_role, event_type, detail_json, created_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (report_id, None, "系统", "system", "verification.reset",
             json.dumps({"line_id": line_id, "reason": reason}, ensure_ascii=False), iso()),
        )


def update_line(conn, user, line_id: int, data: dict[str, Any]) -> sqlite3.Row:
    line = conn.execute("SELECT * FROM expense_lines WHERE id=?", (line_id,)).fetchone()
    if not line:
        raise NotFoundError("费用行")
    r = conn.execute("SELECT * FROM reports WHERE id=?", (line["report_id"],)).fetchone()
    ensure_owner(conn, r, user, "报销单")
    if r["status"] != "draft" or line["status"] != "draft":
        raise ConflictError("只有草稿状态的费用行可以修改")
    paid = int(data["paid_cents"]); biz = int(data["business_cents"]); priv = int(data["private_cents"])
    if biz + priv != paid:
        raise ValidationError_("公务+私人拆分必须等于实付金额")
    before = line_fingerprint(line)
    ts = iso()
    conn.execute(
        """UPDATE expense_lines SET receipt_id=?, category=?, description=?, payer_type=?, payer_name=?,
               paid_cents=?, business_cents=?, private_cents=?, service_start=?, service_end=?,
               period_basis=?, payment_evidence=?, last_edited_by=?, last_edited_by_name=?,
               last_edit_source='self', updated_at=? WHERE id=?""",
        (data["receipt_id"], data.get("category", "其他"), data.get("description", ""),
         data.get("payer_type", "self"), data.get("payer_name", ""), paid, biz, priv,
         data.get("service_start"), data.get("service_end"), data.get("period_basis", ""),
         data.get("payment_evidence", ""), user["id"], user["name"], ts, line_id),
    )
    updated = conn.execute("SELECT * FROM expense_lines WHERE id=?", (line_id,)).fetchone()
    if line_fingerprint(updated) != before:
        _reset_line_verifications(conn, r["id"], line_id, "员工本人修改了费用行内容")
    return updated


def delete_line(conn, user, line_id: int) -> None:
    line = conn.execute("SELECT * FROM expense_lines WHERE id=?", (line_id,)).fetchone()
    if not line:
        raise NotFoundError("费用行")
    r = conn.execute("SELECT * FROM reports WHERE id=?", (line["report_id"],)).fetchone()
    ensure_owner(conn, r, user, "报销单")
    if r["status"] != "draft":
        raise ConflictError("报销单已提交，不能删除费用行")
    conn.execute("DELETE FROM line_verifications WHERE line_id=?", (line_id,))
    conn.execute("DELETE FROM assistant_suggestions WHERE line_id=?", (line_id,))
    conn.execute("DELETE FROM expense_lines WHERE id=?", (line_id,))
    audit(conn, actor_id=user["id"], actor_name=user["name"], action="line.delete",
          entity_type="expense_line", entity_id=line_id)


def submit_report(conn, user, report_id: int, declaration_text: str = "") -> sqlite3.Row:
    r = _get_report_owned(conn, user, report_id)
    if r["status"] != "draft":
        raise ConflictError(f"报销单状态为 {r['status']}，不能提交")
    lines = conn.execute(
        "SELECT * FROM expense_lines WHERE report_id=? ORDER BY seq", (report_id,)
    ).fetchall()
    cnt = len(lines)
    if cnt == 0:
        raise ValidationError_("报销单至少需要一条费用行")
    # 受托申报闸门 1：每张票都必须由员工本人逐票核实（含助理代填与无技术冲突的行）
    verified_line_ids = {
        row["line_id"] for row in conn.execute(
            "SELECT line_id FROM line_verifications WHERE report_id=? AND status='verified'", (report_id,)
        ).fetchall()
    }
    unverified = [l for l in lines if l["id"] not in verified_line_ids]
    if unverified:
        raise ConflictError(
            "还有费用行未经员工本人逐票核实，不能正式申报；助理代填无论是否冲突都必须本人核实",
            code="lines_not_verified",
            details={"unverified_line_ids": [l["id"] for l in unverified],
                     "unverified_seq": [l["seq"] for l in unverified]},
        )
    # 核实后内容又被改动 → 指纹失效，必须重核
    stale = []
    for l in lines:
        v = conn.execute(
            "SELECT fingerprint_json FROM line_verifications WHERE line_id=? AND status='verified'",
            (l["id"],),
        ).fetchone()
        if v and json.loads(v["fingerprint_json"]) != line_fingerprint(l):
            stale.append(l["seq"])
    if stale:
        raise ConflictError(
            f"第 {stale} 行核实后票/金额/用途/付款依据发生变化，必须重新逐票核实",
            code="verification_stale", details={"stale_seq": stale},
        )
    # 受托申报闸门 2：不得有未决助理建议（并列冲突未裁决，本票不能进入正式申报）
    pending = conn.execute(
        "SELECT id, receipt_id, kind FROM assistant_suggestions WHERE report_id=? AND status='pending'",
        (report_id,),
    ).fetchall()
    if pending:
        raise ConflictError(
            "有助理建议/缺材料问题尚未由员工处理，未决票据不能进入正式申报",
            code="suggestions_pending",
            details={"pending_suggestion_ids": [p["id"] for p in pending]},
        )
    ts = iso()
    # 员工本人真实性声明（助理不能代作）
    fingerprints = [line_fingerprint(l) for l in lines]
    decl = (declaration_text or "").strip() or (
        "本人声明：本报销单全部票据、金额、公务/私人用途与付款依据均经本人逐票核实为真实、完整、与批准公务范围一致；"
        "助理代填内容仅为整理辅助，已由本人核实采用，本人承担真实性责任。"
    )
    conn.execute(
        "INSERT INTO truth_declarations (report_id, employee_id, declaration_text, line_fingerprints_json, created_at)"
        " VALUES (?,?,?,?,?)",
        (report_id, user["id"], decl, json.dumps(fingerprints, ensure_ascii=False), ts),
    )
    conn.execute("UPDATE expense_lines SET status='submitted', updated_at=? WHERE report_id=? AND status='draft'",
                 (ts, report_id))
    conn.execute("UPDATE reports SET status='submitted', submitted_at=?, updated_at=? WHERE id=?",
                 (ts, ts, report_id))
    # 受托授权随正式提交闭环
    conn.execute(
        "UPDATE delegations SET status='closed', updated_at=? WHERE report_id=? AND status='active'",
        (ts, report_id),
    )
    audit(conn, actor_id=user["id"], actor_name=user["name"], action="report.submit",
          entity_type="report", entity_id=report_id,
          detail={"lines": cnt, "truth_declared": True,
                  "assistant_filled_lines": [l["seq"] for l in lines if l["last_edit_source"] != "self"]})
    return conn.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()


def supplement_line(conn, user, line_id: int, evidence: str, file_name: str) -> sqlite3.Row:
    """退回补证：保留原费用行与原票据身份，只补充依据并重新提交。"""
    line = conn.execute("SELECT * FROM expense_lines WHERE id=?", (line_id,)).fetchone()
    if not line:
        raise NotFoundError("费用行")
    r = conn.execute("SELECT * FROM reports WHERE id=?", (line["report_id"],)).fetchone()
    ensure_owner(conn, r, user, "报销单")
    if line["status"] != "returned":
        raise ConflictError(f"该费用行状态为 {line['status']}，只有被退回补证的行可以补充材料")
    ts = iso()
    conn.execute(
        """UPDATE expense_lines SET status='submitted', supplement_evidence=?, supplement_file=?,
               return_count=return_count+1, updated_at=? WHERE id=?""",
        (evidence, file_name or "", ts, line_id),
    )
    # 若所有退回行都已补回，则报销单回到待复核
    still = conn.execute(
        "SELECT COUNT(*) c FROM expense_lines WHERE report_id=? AND status='returned'", (r["id"],)
    ).fetchone()["c"]
    if still == 0:
        conn.execute("UPDATE reports SET status='submitted', updated_at=? WHERE id=?", (ts, r["id"]))
    audit(conn, actor_id=user["id"], actor_name=user["name"], action="line.supplement",
          entity_type="expense_line", entity_id=line_id,
          detail={"evidence": evidence[:120], "return_count": line["return_count"] + 1})
    return conn.execute("SELECT * FROM expense_lines WHERE id=?", (line_id,)).fetchone()


# ---------------------------------------------------------------- 财务核定

def _recompute_report_status(conn, report_id: int) -> str:
    rows = conn.execute("SELECT status, COUNT(*) c FROM expense_lines WHERE report_id=? GROUP BY status",
                        (report_id,)).fetchall()
    counts = {r["status"]: r["c"] for r in rows}
    total = sum(counts.values())
    open_states = counts.get("draft", 0) + counts.get("submitted", 0)
    returned = counts.get("returned", 0)
    if returned > 0:
        new_status = "needs_supplement"
    elif open_states == 0 and total > 0:
        new_status = "verified"
    else:
        new_status = "submitted"
    cur = conn.execute("SELECT status FROM reports WHERE id=?", (report_id,)).fetchone()["status"]
    if cur in ("submitted", "needs_supplement", "verified"):
        conn.execute("UPDATE reports SET status=?, updated_at=? WHERE id=?", (new_status, iso(), report_id))
    return new_status


def approve_line(conn, actor, line_id: int, recognized_cents: int, note: str) -> sqlite3.Row:
    if actor["role"] not in ("finance", "admin"):
        raise PermissionError_("只有财务复核可以认定可报金额；出纳不能改可报金额")
    line = conn.execute("SELECT * FROM expense_lines WHERE id=?", (line_id,)).fetchone()
    if not line:
        raise NotFoundError("费用行")
    if line["status"] not in ("submitted",):
        raise ConflictError(f"费用行状态为 {line['status']}，不能核定（退回补证后需重新提交）")
    if recognized_cents < 0 or recognized_cents > line["paid_cents"]:
        raise ValidationError_(
            f"认定可报金额必须在 0 与实付 {line['paid_cents']} 分之间；不能把上传票据总额直接当应收"
        )
    ts = iso()
    conn.execute(
        """UPDATE expense_lines SET status='approved', recognized_cents=?, verify_note=?,
               verified_by=?, verified_at=?, updated_at=? WHERE id=?""",
        (recognized_cents, note, actor["id"], ts, ts, line_id),
    )
    # 核定即确认公司费用与对员工的应付（按认定金额，而非票据总额）
    r = conn.execute("SELECT * FROM reports WHERE id=?", (line["report_id"],)).fetchone()
    L.post_entries(
        conn,
        [
            (L.ACCOUNT_EXPENSE, "debit", recognized_cents, "expense_line", line_id,
             f"差旅费用认定：{r['code']} 第{line['seq']}行 {line['category']}（{line['description'][:40]}）"),
            (L.sub(L.ACCOUNT_PAYABLE, r["employee_id"]), "credit", recognized_cents,
             "expense_line", line_id, f"应付员工报销款 {r['code']}"),
        ],
        occurred_at=ts, event_key=f"LINE-APPROVE-{line_id}-{secrets.token_hex(3)}",
    )
    _recompute_report_status(conn, r["id"])
    audit(conn, actor_id=actor["id"], actor_name=actor["name"], action="line.approve",
          entity_type="expense_line", entity_id=line_id,
          detail={"recognized_cents": recognized_cents, "note": note})
    return conn.execute("SELECT * FROM expense_lines WHERE id=?", (line_id,)).fetchone()


def return_line(conn, actor, line_id: int, reason: str) -> sqlite3.Row:
    if actor["role"] not in ("finance", "admin"):
        raise PermissionError_()
    line = conn.execute("SELECT * FROM expense_lines WHERE id=?", (line_id,)).fetchone()
    if not line:
        raise NotFoundError("费用行")
    if line["status"] != "submitted":
        raise ConflictError(f"费用行状态为 {line['status']}，不能退回")
    ts = iso()
    conn.execute(
        "UPDATE expense_lines SET status='returned', supplement_request=?, returned_at=?, updated_at=? WHERE id=?",
        (reason, ts, ts, line_id),
    )
    r = conn.execute("SELECT * FROM reports WHERE id=?", (line["report_id"],)).fetchone()
    conn.execute("UPDATE reports SET status='needs_supplement', updated_at=? WHERE id=?", (ts, r["id"]))
    audit(conn, actor_id=actor["id"], actor_name=actor["name"], action="line.return",
          entity_type="expense_line", entity_id=line_id, detail={"reason": reason})
    return conn.execute("SELECT * FROM expense_lines WHERE id=?", (line_id,)).fetchone()


def reject_line(conn, actor, line_id: int, reason: str) -> sqlite3.Row:
    if actor["role"] not in ("finance", "admin"):
        raise PermissionError_()
    line = conn.execute("SELECT * FROM expense_lines WHERE id=?", (line_id,)).fetchone()
    if not line:
        raise NotFoundError("费用行")
    if line["status"] != "submitted":
        raise ConflictError(f"费用行状态为 {line['status']}，不能驳回")
    ts = iso()
    conn.execute(
        "UPDATE expense_lines SET status='rejected', verify_note=?, verified_by=?, verified_at=?, updated_at=? WHERE id=?",
        (reason, actor["id"], ts, ts, line_id),
    )
    _recompute_report_status(conn, line["report_id"])
    audit(conn, actor_id=actor["id"], actor_name=actor["name"], action="line.reject",
          entity_type="expense_line", entity_id=line_id, detail={"reason": reason})
    return conn.execute("SELECT * FROM expense_lines WHERE id=?", (line_id,)).fetchone()


def deny_line_after_settlement(conn, actor, line_id: int, reason: str, evidence: str,
                               *, at: str | None = None) -> sqlite3.Row:
    """已核定且已结算/支付的费用被后证据否认：开追偿调整，不删真实转账与原分录。"""
    if actor["role"] not in ("finance", "admin"):
        raise PermissionError_()
    line = conn.execute("SELECT * FROM expense_lines WHERE id=?", (line_id,)).fetchone()
    if not line:
        raise NotFoundError("费用行")
    if line["status"] != "approved" or line["recognized_cents"] is None:
        raise ConflictError("只有已核定（approved）的费用行才能在结算后被新证据否认")
    r = conn.execute("SELECT * FROM reports WHERE id=?", (line["report_id"],)).fetchone()
    stl = conn.execute("SELECT * FROM settlements WHERE report_id=?", (r["id"],)).fetchone()
    if not stl:
        raise ConflictError("该报销单尚未结算，直接改核定即可，无需追偿调整")
    if stl["status"] not in ("completed",) and r["status"] not in ("settled", "closed"):
        raise ConflictError("结算资金尚未清结，暂不适用事后否认追偿流程")
    existing = conn.execute(
        "SELECT * FROM adjustments WHERE line_id=? AND status!='repaid'", (line_id,)
    ).fetchone()
    if existing:
        raise ConflictError(f"该费用行已有未结清追偿调整 {existing['code']}")
    ts = at or iso()
    amt = int(line["recognized_cents"])
    code = gen_code("ADJ")
    cur = conn.execute(
        """INSERT INTO adjustments (code, report_id, line_id, employee_id, amount_cents, kind,
              reason, evidence, status, created_by, created_at, repaid_cents)
           VALUES (?,?,?,?,?, 'recovery', ?, ?, 'open', ?, ?, 0)""",
        (code, r["id"], line_id, r["employee_id"], amt, reason, evidence, actor["id"], ts),
    )
    adj_id = cur.lastrowid
    # 冲回费用、确认追偿应收；原核定/结算/付款分录全部保留
    L.post_entries(
        conn,
        [
            (L.sub(L.ACCOUNT_RECOVERY_RECV, r["employee_id"]), "debit", amt,
             "adjustment", adj_id, f"事后证据否认追偿 {code}：{reason[:50]}"),
            (L.ACCOUNT_EXPENSE, "credit", amt, "adjustment", adj_id,
             f"冲回被否认费用 {r['code']} 第{line['seq']}行"),
        ],
        occurred_at=ts, event_key=f"ADJ-DENY-{adj_id}",
    )
    conn.execute(
        "UPDATE expense_lines SET status='denied', denied_reason=?, denied_by=?, denied_at=?, updated_at=? WHERE id=?",
        (reason, actor["id"], ts, ts, line_id),
    )
    conn.execute("UPDATE reports SET reopen_count=reopen_count+1, updated_at=? WHERE id=?", (ts, r["id"]))
    audit(conn, actor_id=actor["id"], actor_name=actor["name"], action="line.deny_after_settlement",
          entity_type="expense_line", entity_id=line_id,
          detail={"adjustment": code, "amount_cents": amt, "reason": reason, "evidence": evidence}, at=ts)
    return conn.execute("SELECT * FROM adjustments WHERE id=?", (adj_id,)).fetchone()


# ---------------------------------------------------------------- 借款

def create_loan(conn, user: sqlite3.Row, trip_id: int, requested_cents: int, reason: str) -> sqlite3.Row:
    if user["role"] != "employee":
        raise PermissionError_()
    trip = conn.execute("SELECT * FROM trips WHERE id=?", (trip_id,)).fetchone()
    if not trip or trip["employee_id"] != user["id"]:
        raise NotFoundError("行程")
    if trip["status"] != "approved":
        raise ConflictError("经理批准行程范围后，财务才可审批借款", code="trip_not_approved")
    active = conn.execute(
        "SELECT id, code FROM loans WHERE trip_id=? AND status NOT IN ('rejected','cancelled')",
        (trip_id,),
    ).fetchone()
    if active:
        raise ConflictError(f"该行程已有借款单 {active['code']}，不能重复申请", code="loan_exists",
                            details={"loan_id": active["id"]})
    code = gen_code("LN")
    ts = iso()
    cur = conn.execute(
        """INSERT INTO loans (code, trip_id, employee_id, requested_cents, status, reason,
              submitted_at, created_at, updated_at)
           VALUES (?,?,?,?,'submitted', ?, ?, ?, ?)""",
        (code, trip_id, user["id"], requested_cents, reason or "差旅备用金借款", ts, ts, ts),
    )
    lid = cur.lastrowid
    audit(conn, actor_id=user["id"], actor_name=user["name"], action="loan.apply",
          entity_type="loan", entity_id=lid, detail={"code": code, "requested_cents": requested_cents})
    return conn.execute("SELECT * FROM loans WHERE id=?", (lid,)).fetchone()


def approve_loan(conn, actor, loan_id: int, approved_cents: int | None, note: str,
                 *, at: str | None = None) -> tuple[sqlite3.Row, sqlite3.Row]:
    """财务批准借款（批准 ≠ 到账）。批准后生成一笔待出纳执行的放款指令。"""
    if actor["role"] not in ("finance", "admin"):
        raise PermissionError_("只有财务可以审批借款")
    loan = conn.execute("SELECT * FROM loans WHERE id=?", (loan_id,)).fetchone()
    if not loan:
        raise NotFoundError("借款单")
    trip = conn.execute("SELECT * FROM trips WHERE id=?", (loan["trip_id"],)).fetchone()
    if not trip or trip["status"] != "approved":
        raise ConflictError("行程尚未获经理批准，财务不能审批借款", code="trip_not_approved")
    if loan["status"] != "submitted":
        raise ConflictError(f"借款单状态为 {loan['status']}，不能批准")
    amt = int(approved_cents) if approved_cents is not None else int(loan["requested_cents"])
    if amt <= 0 or amt > int(loan["requested_cents"]):
        raise ValidationError_(f"批准金额须在 1 与申请金额 {loan['requested_cents']} 分之间")
    ts = at or iso()
    conn.execute(
        """UPDATE loans SET status='approved', approved_cents=?, approved_by=?, approved_at=?,
               approve_note=?, updated_at=? WHERE id=?""",
        (amt, actor["id"], ts, note, ts, loan_id),
    )
    emp = get_user(conn, loan["employee_id"])
    pay_code = gen_code("PAY")
    cur = conn.execute(
        """INSERT INTO payment_orders (code, direction, kind, employee_id, amount_cents, status,
              account_label, sim_script, loan_id, created_by, created_at, updated_at)
           VALUES (?, 'out', 'loan_disbursement', ?, ?, 'pending', ?, 'normal', ?, ?, ?, ?)""",
        (pay_code, loan["employee_id"], amt, payout_label(emp), loan_id, actor["id"], ts, ts),
    )
    pay_id = cur.lastrowid
    audit(conn, actor_id=actor["id"], actor_name=actor["name"], action="loan.approve",
          entity_type="loan", entity_id=loan_id,
          detail={"approved_cents": amt, "payment_order": pay_code}, at=ts)
    return conn.execute("SELECT * FROM loans WHERE id=?", (loan_id,)).fetchone(), \
        conn.execute("SELECT * FROM payment_orders WHERE id=?", (pay_id,)).fetchone()


def reject_loan(conn, actor, loan_id: int, reason: str) -> sqlite3.Row:
    if actor["role"] not in ("finance", "admin"):
        raise PermissionError_()
    loan = conn.execute("SELECT * FROM loans WHERE id=?", (loan_id,)).fetchone()
    if not loan:
        raise NotFoundError("借款单")
    if loan["status"] != "submitted":
        raise ConflictError(f"借款单状态为 {loan['status']}")
    ts = iso()
    conn.execute(
        "UPDATE loans SET status='rejected', rejected_by=?, rejected_at=?, reject_reason=?, updated_at=? WHERE id=?",
        (actor["id"], ts, reason, ts, loan_id),
    )
    audit(conn, actor_id=actor["id"], actor_name=actor["name"], action="loan.reject",
          entity_type="loan", entity_id=loan_id, detail={"reason": reason})
    return conn.execute("SELECT * FROM loans WHERE id=?", (loan_id,)).fetchone()


# ---------------------------------------------------------------- 收付款模拟

def _gateway_ref() -> str:
    return f"GW{now_cst().strftime('%Y%m%d%H%M%S')}{secrets.token_hex(3).upper()}"


def mark_payment_succeeded(conn: sqlite3.Connection, pay: sqlite3.Row, *, at: str | None = None) -> sqlite3.Row:
    ts = at or iso()
    ref = pay["gateway_ref"] or _gateway_ref()
    conn.execute(
        "UPDATE payment_orders SET status='succeeded', gateway_ref=?, settled_at=?, updated_at=? WHERE id=?",
        (ref, ts, ts, pay["id"]),
    )
    pay = conn.execute("SELECT * FROM payment_orders WHERE id=?", (pay["id"],)).fetchone()
    kind = pay["kind"]
    amt = int(pay["amount_cents"])
    if kind == "loan_disbursement":
        L.post_entries(conn, [
            (L.sub(L.ACCOUNT_LOAN_RECV, pay["employee_id"]), "debit", amt, "loan", pay["loan_id"],
             f"借款实际到账 {pay['code']}（{pay['account_label']}）"),
            (L.ACCOUNT_CASH, "credit", amt, "payment", pay["id"], f"模拟资金账户放款 {pay['code']}"),
        ], occurred_at=ts, event_key=f"PAY-OK-{pay['code']}")
        conn.execute("UPDATE loans SET status='disbursed', updated_at=? WHERE id=? AND status='approved'",
                     (ts, pay["loan_id"]))
    elif kind == "net_settlement":
        L.post_entries(conn, [
            (L.sub(L.ACCOUNT_PAYABLE, pay["employee_id"]), "debit", amt, "settlement", pay["settlement_id"],
             f"净额付款到账 {pay['code']}（轧差后实付）"),
            (L.ACCOUNT_CASH, "credit", amt, "payment", pay["id"], f"模拟资金账户支付净额 {pay['code']}"),
        ], occurred_at=ts, event_key=f"PAY-OK-{pay['code']}")
        _refresh_settlement(conn, pay["settlement_id"], at=ts)
    elif kind == "repayment":
        L.post_entries(conn, [
            (L.ACCOUNT_CASH, "debit", amt, "payment", pay["id"], f"员工还款到账 {pay['code']}（回执 {pay['receipt_ref'] or '—'}）"),
            (L.sub(L.ACCOUNT_LOAN_RECV, pay["employee_id"]), "credit", amt, "loan", pay["loan_id"],
             f"员工真实还款冲抵借款 {pay['code']}"),
        ], occurred_at=ts, event_key=f"PAY-OK-{pay['code']}")
        if pay["settlement_id"]:
            _refresh_settlement(conn, pay["settlement_id"], at=ts)
    elif kind == "recovery_repayment":
        L.post_entries(conn, [
            (L.ACCOUNT_CASH, "debit", amt, "adjustment", pay["adjustment_id"],
             f"追偿款到账 {pay['code']}（回执 {pay['receipt_ref'] or '—'}）"),
            (L.sub(L.ACCOUNT_RECOVERY_RECV, pay["employee_id"]), "credit", amt, "adjustment", pay["adjustment_id"],
             f"追偿调整收回 {pay['code']}"),
        ], occurred_at=ts, event_key=f"PAY-OK-{pay['code']}")
        adj = conn.execute("SELECT * FROM adjustments WHERE id=?", (pay["adjustment_id"],)).fetchone()
        repaid = int(adj["repaid_cents"]) + amt
        status = "repaid" if repaid >= int(adj["amount_cents"]) else "partially_repaid"
        conn.execute("UPDATE adjustments SET repaid_cents=?, status=?, resolved_at=? WHERE id=?",
                     (repaid, status, ts if status == "repaid" else adj["resolved_at"], adj["id"]))
    audit(conn, actor_id=pay["executed_by"], actor_name="出纳/渠道模拟", action="payment.succeeded",
          entity_type="payment", entity_id=pay["id"], detail={"code": pay["code"], "gateway_ref": ref}, at=ts)
    return pay


def _refresh_settlement(conn: sqlite3.Connection, settlement_id: int | None, *, at: str | None = None) -> None:
    if not settlement_id:
        return
    stl = conn.execute("SELECT * FROM settlements WHERE id=?", (settlement_id,)).fetchone()
    if not stl or stl["status"] == "completed":
        return
    net_ok = True
    if stl["net_payable_cents"] > 0:
        p = conn.execute("SELECT status FROM payment_orders WHERE settlement_id=? AND kind='net_settlement'",
                         (settlement_id,)).fetchone()
        net_ok = bool(p and p["status"] == "succeeded")
    repay_paid = conn.execute(
        "SELECT COALESCE(SUM(amount_cents),0) s FROM payment_orders WHERE settlement_id=? AND kind='repayment' AND status='succeeded'",
        (settlement_id,)).fetchone()["s"]
    repay_ok = int(repay_paid) >= int(stl["repayment_due_cents"])
    if net_ok and repay_ok:
        ts = at or iso()
        conn.execute("UPDATE settlements SET status='completed', completed_at=? WHERE id=?", (ts, settlement_id))
        conn.execute("UPDATE reports SET status='settled', updated_at=? WHERE id=? AND status IN ('settling','verified')",
                     (ts, stl["report_id"]))
        # 借款余额为 0 时标记 settled（关单时再置 closed）
        loan = conn.execute("SELECT * FROM loans WHERE id=?", (stl["loan_id"],)).fetchone()
        disb = conn.execute("SELECT COALESCE(SUM(amount_cents),0) s FROM payment_orders WHERE loan_id=? AND kind='loan_disbursement' AND status='succeeded'",
                            (stl["loan_id"],)).fetchone()["s"]
        rep = conn.execute("SELECT COALESCE(SUM(amount_cents),0) s FROM payment_orders WHERE loan_id=? AND kind='repayment' AND status='succeeded'",
                           (stl["loan_id"],)).fetchone()["s"]
        off = conn.execute("SELECT COALESCE(SUM(offset_cents),0) s FROM settlements WHERE loan_id=?", (stl["loan_id"],)).fetchone()["s"]
        if int(disb) - int(rep) - int(off) <= 0 and loan["status"] in ("disbursed", "approved"):
            conn.execute("UPDATE loans SET status='settled', updated_at=? WHERE id=?", (ts, stl["loan_id"]))


def execute_payment(conn, actor, payment_id: int, sim_script: str | None = None) -> sqlite3.Row:
    """出纳执行一笔公司对外付款（放款/净额）。未知状态必须走 query，不能重复发起。"""
    if actor["role"] not in ("cashier", "admin"):
        raise PermissionError_("只有出纳可以执行收付款")
    pay = conn.execute("SELECT * FROM payment_orders WHERE id=?", (payment_id,)).fetchone()
    if not pay:
        raise NotFoundError("付款单")
    if pay["direction"] != "out":
        raise ValidationError_("收款单（员工还款）由员工发起、出纳查询到账，无需执行付款")
    if pay["status"] == "succeeded":
        return pay
    if pay["status"] == "unknown":
        raise ConflictError("该付款操作状态未知，请使用「查询渠道」核实原操作，不能重新发起或换号支付",
                            code="payment_unknown", details={"payment_code": pay["code"]})
    if pay["status"] == "failed":
        raise ConflictError("该付款单已失败；请由业务流程重新发起付款指令（不得直接改金额/账号）",
                            code="payment_failed")
    script = sim_script or pay["sim_script"] or "normal"
    ts = iso()
    conn.execute("UPDATE payment_orders SET executed_by=?, executed_at=?, sim_script=?, updated_at=? WHERE id=?",
                 (actor["id"], ts, script, ts, payment_id))
    if script == "fail":
        conn.execute("UPDATE payment_orders SET status='failed', fail_reason='模拟渠道：账户信息校验失败/余额不足', updated_at=? WHERE id=?",
                     (ts, payment_id))
        audit(conn, actor_id=actor["id"], actor_name=actor["name"], action="payment.fail",
              entity_type="payment", entity_id=payment_id, detail={"code": pay["code"]})
        return conn.execute("SELECT * FROM payment_orders WHERE id=?", (payment_id,)).fetchone()
    if script in ("unknown_then_ok", "unknown_always"):
        # 渠道超时：结果未知，保留原操作，等待查询
        conn.execute("UPDATE payment_orders SET status='unknown', sim_step=0, updated_at=? WHERE id=?",
                     (ts, payment_id))
        audit(conn, actor_id=actor["id"], actor_name=actor["name"], action="payment.unknown",
              entity_type="payment", entity_id=payment_id, detail={"code": pay["code"], "script": script})
        return conn.execute("SELECT * FROM payment_orders WHERE id=?", (payment_id,)).fetchone()
    pay = conn.execute("SELECT * FROM payment_orders WHERE id=?", (payment_id,)).fetchone()
    return mark_payment_succeeded(conn, pay, at=ts)


def query_payment(conn, actor, payment_id: int) -> sqlite3.Row:
    """查询渠道状态。未知操作只能查询原单；模拟渠道按脚本给出最终结果。"""
    if actor["role"] not in ("cashier", "admin", "finance"):
        raise PermissionError_("只有出纳/财务可以查询收付款渠道")
    pay = conn.execute("SELECT * FROM payment_orders WHERE id=?", (payment_id,)).fetchone()
    if not pay:
        raise NotFoundError("付款单")
    ts = iso()
    qc = int(pay["query_count"]) + 1
    conn.execute("UPDATE payment_orders SET query_count=?, updated_at=? WHERE id=?", (qc, ts, payment_id))
    pay = conn.execute("SELECT * FROM payment_orders WHERE id=?", (payment_id,)).fetchone()
    if pay["status"] in ("succeeded", "failed"):
        return pay
    script = pay["sim_script"]
    if pay["status"] == "unknown":
        step = int(pay["sim_step"]) + 1
        conn.execute("UPDATE payment_orders SET sim_step=? WHERE id=?", (step, payment_id))
        pay = conn.execute("SELECT * FROM payment_orders WHERE id=?", (payment_id,)).fetchone()
        if script == "unknown_always":
            audit(conn, actor_id=actor["id"], actor_name=actor["name"], action="payment.query_unknown",
                  entity_type="payment", entity_id=payment_id, detail={"query_count": qc})
            return pay
        # unknown_then_ok：第二次渠道查询确认到账（种子丢失回执场景预置 step=1）
        if step >= 2:
            return mark_payment_succeeded(conn, pay)
        audit(conn, actor_id=actor["id"], actor_name=actor["name"], action="payment.query_still_unknown",
              entity_type="payment", entity_id=payment_id, detail={"query_count": qc, "step": step})
        return pay
    # pending：对外付款尚未执行；对内还款（员工已转账）查询渠道流水
    if pay["direction"] == "in":
        if script == "unknown_then_ok":
            step = int(pay["sim_step"]) + 1
            conn.execute("UPDATE payment_orders SET sim_step=? WHERE id=?", (step, payment_id))
            pay = conn.execute("SELECT * FROM payment_orders WHERE id=?", (payment_id,)).fetchone()
            if step >= 2:
                return mark_payment_succeeded(conn, pay)
            return pay
        return mark_payment_succeeded(conn, pay)
    return pay


def create_repayment(conn, user: sqlite3.Row, data: dict[str, Any]) -> sqlite3.Row:
    """员工发起真实还款（应还差额或追偿款）。还款未到账不计清偿。"""
    if user["role"] != "employee":
        raise PermissionError_()
    amount = int(data["amount_cents"])
    if data.get("settlement_id"):
        stl = conn.execute("SELECT * FROM settlements WHERE id=?", (data["settlement_id"],)).fetchone()
        if not stl:
            raise NotFoundError("结算单")
        if stl["employee_id"] != user["id"]:
            raise PermissionError_("只能偿还本人的应还差额")
        paid = conn.execute(
            "SELECT COALESCE(SUM(amount_cents),0) s FROM payment_orders WHERE settlement_id=? AND kind='repayment' AND status='succeeded'",
            (stl["id"],)).fetchone()["s"]
        active = conn.execute(
            "SELECT id, code, status FROM payment_orders WHERE settlement_id=? AND kind='repayment' AND status IN ('pending','unknown')",
            (stl["id"],)).fetchone()
        if active:
            raise ConflictError(
                f"已有还款操作 {active['code']}（状态 {active['status']}）在途；请等待/查询原回执，不能重复发起或换号",
                code="repayment_in_flight", details={"payment_id": active["id"]})
        remaining = int(stl["repayment_due_cents"]) - int(paid)
        if amount > remaining:
            raise ValidationError_(f"还款金额超过应还差额剩余 {remaining} 分")
        loan_id = stl["loan_id"]; settlement_id = stl["id"]; adj_id = None
        kind = "repayment"
    elif data.get("adjustment_id"):
        adj = conn.execute("SELECT * FROM adjustments WHERE id=?", (data["adjustment_id"],)).fetchone()
        if not adj:
            raise NotFoundError("追偿调整")
        if adj["employee_id"] != user["id"]:
            raise PermissionError_("只能偿还本人的追偿款")
        if adj["status"] == "repaid":
            raise ConflictError("该追偿调整已结清")
        active = conn.execute(
            "SELECT id, code, status FROM payment_orders WHERE adjustment_id=? AND kind='recovery_repayment' AND status IN ('pending','unknown')",
            (adj["id"],)).fetchone()
        if active:
            raise ConflictError(f"已有追偿还款操作 {active['code']}（状态 {active['status']}）在途，请查询原操作",
                                code="repayment_in_flight", details={"payment_id": active["id"]})
        remaining = int(adj["amount_cents"]) - int(adj["repaid_cents"])
        if amount > remaining:
            raise ValidationError_(f"还款金额超过追偿剩余 {remaining} 分")
        loan_id = None; settlement_id = None; adj_id = adj["id"]; kind = "recovery_repayment"
    else:
        raise ValidationError_("必须指定 settlement_id 或 adjustment_id")
    code = gen_code("PAY")
    ts = iso()
    script = data.get("sim_script") or "normal"
    if settlement_id:
        report_id = conn.execute(
            "SELECT report_id FROM settlements WHERE id=?", (settlement_id,)).fetchone()["report_id"]
    else:
        report_id = conn.execute(
            "SELECT report_id FROM adjustments WHERE id=?", (adj_id,)).fetchone()["report_id"]
    cur = conn.execute(
        """INSERT INTO payment_orders (code,direction,kind,employee_id,amount_cents,status,
              account_label,receipt_ref,sim_script,sim_step,query_count,gateway_ref,fail_reason,
              loan_id,report_id,settlement_id,adjustment_id,created_by,executed_by,executed_at,
              settled_at,created_at,updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (code, "in", kind, user["id"], amount, "pending",
         payout_label(user) + "（员工汇入公司模拟账户）", data.get("receipt_ref", ""),
         script, 0, 0, "", "", loan_id, report_id, settlement_id, adj_id,
         user["id"], None, None, None, ts, ts),
    )
    pid = cur.lastrowid
    audit(conn, actor_id=user["id"], actor_name=user["name"], action="repayment.submit",
          entity_type="payment", entity_id=pid,
          detail={"code": code, "amount_cents": amount, "receipt_ref": data.get("receipt_ref", "")})
    return conn.execute("SELECT * FROM payment_orders WHERE id=?", (pid,)).fetchone()


# ---------------------------------------------------------------- 结算与关单

def create_settlement(conn, actor, report_id: int) -> sqlite3.Row:
    """净额结算：全部核定终态后一次性轧差，只产生一笔净额付款或一笔应还差额。"""
    if actor["role"] not in ("finance", "admin"):
        raise PermissionError_("只有财务可以执行结算")
    r = conn.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
    if not r:
        raise NotFoundError("报销单")
    existing = conn.execute("SELECT * FROM settlements WHERE report_id=?", (report_id,)).fetchone()
    if existing:
        raise ConflictError("该报销单已生成结算单", code="settlement_exists",
                            details={"settlement_id": existing["id"]})
    totals = conn.execute(
        """SELECT
             SUM(CASE WHEN status='approved' THEN recognized_cents ELSE 0 END) AS recognized,
             SUM(CASE WHEN status IN ('draft','submitted','returned') THEN 1 ELSE 0 END) AS open_cnt,
             COUNT(*) AS line_cnt
           FROM expense_lines WHERE report_id=?""", (report_id,)).fetchone()
    if int(totals["line_cnt"]) == 0:
        raise ValidationError_("报销单没有费用行")
    if int(totals["open_cnt"]) > 0:
        raise ConflictError("仍有费用行未完成财务核定或补证，不能结算（净额协议要求整单核定后轧差）",
                            code="lines_not_terminal")
    loan = conn.execute(
        "SELECT * FROM loans WHERE trip_id=? AND status NOT IN ('rejected','cancelled') ORDER BY id DESC LIMIT 1",
        (r["trip_id"],)).fetchone()
    if not loan:
        raise ConflictError("该行程没有借款单；无借款可抵，核定合计将全额作为报销款支付")
    disb = conn.execute(
        "SELECT COALESCE(SUM(amount_cents),0) s FROM payment_orders WHERE loan_id=? AND kind='loan_disbursement' AND status='succeeded'",
        (loan["id"],)).fetchone()["s"]
    if int(disb) <= 0:
        raise ConflictError("借款尚未实际到账（只有批准没有放款），不能用借款抵扣；请先完成出纳放款",
                            code="loan_not_disbursed")
    rep = conn.execute(
        "SELECT COALESCE(SUM(amount_cents),0) s FROM payment_orders WHERE loan_id=? AND kind='repayment' AND status='succeeded'",
        (loan["id"],)).fetchone()["s"]
    off = conn.execute("SELECT COALESCE(SUM(offset_cents),0) s FROM settlements WHERE loan_id=?", (loan["id"],)).fetchone()["s"]
    loan_balance = int(disb) - int(rep) - int(off)
    if loan_balance < 0:
        loan_balance = 0
    E = int(totals["recognized"] or 0)
    offset = min(E, loan_balance)
    net_payable = E - offset
    due = loan_balance - offset
    code = gen_code("STL")
    ts = iso()
    status = "completed" if (net_payable == 0 and due == 0) else (
        "awaiting_payment" if net_payable > 0 else "awaiting_repayment")
    cur = conn.execute(
        """INSERT INTO settlements (code, report_id, trip_id, employee_id, loan_id,
              recognized_total_cents, loan_balance_cents, offset_cents, net_payable_cents,
              repayment_due_cents, status, created_by, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?, ?, ?)""",
        (code, r["id"], r["trip_id"], r["employee_id"], loan["id"], E, loan_balance,
         offset, net_payable, due, status, actor["id"], ts),
    )
    stl_id = cur.lastrowid
    # 轧差分录：报销应付 与 借款应收 对冲（事实保留，可从台账重算）
    if offset > 0:
        L.post_entries(conn, [
            (L.sub(L.ACCOUNT_PAYABLE, r["employee_id"]), "debit", offset,
             "settlement", stl_id, f"净额轧差：合规费用抵已到账借款 {code}"),
            (L.sub(L.ACCOUNT_LOAN_RECV, r["employee_id"]), "credit", offset,
             "settlement", stl_id, f"借款被合规报销抵偿 {code}"),
        ], occurred_at=ts, event_key=f"SETTLE-OFFSET-{stl_id}")
    emp = get_user(conn, r["employee_id"])
    if net_payable > 0:
        pay_code = gen_code("PAY")
        conn.execute(
            """INSERT INTO payment_orders (code, direction, kind, employee_id, amount_cents, status,
                  account_label, sim_script, loan_id, report_id, settlement_id, created_by, created_at, updated_at)
               VALUES (?, 'out', 'net_settlement', ?, ?, 'pending', ?, 'normal', ?, ?, ?, ?, ?, ?)""",
            (pay_code, r["employee_id"], net_payable, payout_label(emp), loan["id"], r["id"],
             stl_id, actor["id"], ts, ts),
        )
        conn.execute("UPDATE reports SET status='settling', updated_at=? WHERE id=?", (ts, r["id"]))
    elif due > 0:
        conn.execute("UPDATE reports SET status='settling', updated_at=? WHERE id=?", (ts, r["id"]))
    else:
        conn.execute("UPDATE reports SET status='settled', updated_at=? WHERE id=?", (ts, r["id"]))
        conn.execute("UPDATE loans SET status='settled', updated_at=? WHERE id=? AND status='disbursed'",
                     (ts, loan["id"]))
        conn.execute("UPDATE settlements SET completed_at=? WHERE id=?", (ts, stl_id))
    audit(conn, actor_id=actor["id"], actor_name=actor["name"], action="settlement.create",
          entity_type="settlement", entity_id=stl_id,
          detail={"code": code, "recognized": E, "loan_balance": loan_balance, "offset": offset,
                  "net_payable": net_payable, "repayment_due": due})
    return conn.execute("SELECT * FROM settlements WHERE id=?", (stl_id,)).fetchone()


def close_report(conn, actor, report_id: int) -> dict[str, Any]:
    """最终关单闸门：费用行、结算资金、借款、追偿全部结清。"""
    if actor["role"] not in ("finance", "admin"):
        raise PermissionError_("只有财务/管理员可以执行关单")
    from .serializers import closure_status
    r = conn.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
    if not r:
        raise NotFoundError("报销单")
    closure = closure_status(conn, report_id)
    if not closure["can_close"]:
        raise ConflictError("关单条件未满足：" + "；".join(b["message"] for b in closure["blockers"]),
                            code="close_blocked", details=closure)
    ts = iso()
    conn.execute("UPDATE reports SET status='closed', closed_at=COALESCE(closed_at,?), updated_at=? WHERE id=?",
                 (ts, ts, report_id))
    stl = conn.execute("SELECT * FROM settlements WHERE report_id=?", (report_id,)).fetchone()
    if stl:
        conn.execute("UPDATE loans SET status='closed', updated_at=? WHERE id=? AND status IN ('disbursed','settled')",
                     (ts, stl["loan_id"]))
        conn.execute("UPDATE trips SET status='completed', updated_at=? WHERE id=?", (ts, stl["trip_id"]))
    audit(conn, actor_id=actor["id"], actor_name=actor["name"], action="report.close",
          entity_type="report", entity_id=report_id, detail={"closed_at": ts})
    tb = L.trial_balance(conn)
    return {"report_id": report_id, "closed_at": ts, "closure": closure, "trial_balance": tb}
