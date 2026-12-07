"""SQLite 连接与 schema。所有金额列为 INTEGER，单位：人民币分。"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "app.db"


def db_path() -> Path:
    p = Path(os.environ.get("APP_DB_PATH", str(DEFAULT_DB_PATH)))
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


SCHEMA_SQL = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS app_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('employee','manager','finance','cashier','admin','assistant')),
    department TEXT NOT NULL DEFAULT '',
    manager_id INTEGER REFERENCES users(id),
    active INTEGER NOT NULL DEFAULT 1,
    deactivated_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS org_changes (
    id INTEGER PRIMARY KEY,
    employee_id INTEGER NOT NULL REFERENCES users(id),
    old_manager_id INTEGER REFERENCES users(id),
    new_manager_id INTEGER NOT NULL REFERENCES users(id),
    reason TEXT NOT NULL DEFAULT '',
    changed_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    last_seen TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS trips (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    employee_id INTEGER NOT NULL REFERENCES users(id),
    purpose TEXT NOT NULL,
    destinations TEXT NOT NULL DEFAULT '[]',
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK(status IN ('draft','submitted','approved','rejected','cancelled','completed')),
    scope_note TEXT NOT NULL DEFAULT '',
    approved_scope_json TEXT NOT NULL DEFAULT '{}',
    submitted_manager_id INTEGER REFERENCES users(id),
    submitted_at TEXT,
    approved_by INTEGER REFERENCES users(id),
    approved_at TEXT,
    approve_note TEXT NOT NULL DEFAULT '',
    rejected_by INTEGER REFERENCES users(id),
    rejected_at TEXT,
    reject_reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_trips_employee ON trips(employee_id);
CREATE INDEX IF NOT EXISTS idx_trips_status ON trips(status);

CREATE TABLE IF NOT EXISTS receipts (
    id INTEGER PRIMARY KEY,
    receipt_no TEXT NOT NULL,
    issuer TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'other',
    title TEXT NOT NULL DEFAULT '',
    total_cents INTEGER NOT NULL CHECK(total_cents >= 0),
    currency TEXT NOT NULL DEFAULT 'CNY',
    service_start TEXT,
    service_end TEXT,
    period_evidence TEXT NOT NULL DEFAULT '',
    file_name TEXT NOT NULL DEFAULT '',
    file_aliases TEXT NOT NULL DEFAULT '[]',
    content_sha256 TEXT NOT NULL DEFAULT '',
    sample_json TEXT NOT NULL DEFAULT '{}',
    registered_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    UNIQUE(receipt_no, issuer)
);
CREATE INDEX IF NOT EXISTS idx_receipts_hash ON receipts(content_sha256);

CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    employee_id INTEGER NOT NULL REFERENCES users(id),
    trip_id INTEGER NOT NULL REFERENCES trips(id),
    title TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK(status IN ('draft','submitted','needs_supplement','verified','settling','settled','closed','cancelled')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    submitted_at TEXT,
    closed_at TEXT,
    reopen_count INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_reports_employee ON reports(employee_id);
CREATE INDEX IF NOT EXISTS idx_reports_trip ON reports(trip_id);

CREATE TABLE IF NOT EXISTS expense_lines (
    id INTEGER PRIMARY KEY,
    report_id INTEGER NOT NULL REFERENCES reports(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL DEFAULT 1,
    receipt_id INTEGER NOT NULL REFERENCES receipts(id),
    category TEXT NOT NULL DEFAULT '其他',
    description TEXT NOT NULL DEFAULT '',
    payer_type TEXT NOT NULL DEFAULT 'self'
        CHECK(payer_type IN ('self','company','third_party')),
    payer_name TEXT NOT NULL DEFAULT '',
    paid_cents INTEGER NOT NULL CHECK(paid_cents >= 0),
    business_cents INTEGER NOT NULL DEFAULT 0 CHECK(business_cents >= 0),
    private_cents INTEGER NOT NULL DEFAULT 0 CHECK(private_cents >= 0),
    service_start TEXT,
    service_end TEXT,
    period_basis TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK(status IN ('draft','submitted','approved','returned','rejected','denied','cancelled')),
    recognized_cents INTEGER,
    verify_note TEXT NOT NULL DEFAULT '',
    verified_by INTEGER REFERENCES users(id),
    verified_at TEXT,
    supplement_request TEXT NOT NULL DEFAULT '',
    supplement_evidence TEXT NOT NULL DEFAULT '',
    supplement_file TEXT NOT NULL DEFAULT '',
    returned_at TEXT,
    return_count INTEGER NOT NULL DEFAULT 0,
    denied_reason TEXT NOT NULL DEFAULT '',
    denied_by INTEGER REFERENCES users(id),
    denied_at TEXT,
    -- 受托申报：付款依据（支付凭证/流水描述）；每次更换都进入核实指纹
    payment_evidence TEXT NOT NULL DEFAULT '',
    -- 该行最后一次内容的实际操作者（员工本人，或采纳建议时代填的助理）
    last_edited_by INTEGER REFERENCES users(id),
    last_edited_by_name TEXT NOT NULL DEFAULT '',
    -- 最后内容来源：self 员工本人 | assistant_suggestion:<id> 助理代填建议
    last_edit_source TEXT NOT NULL DEFAULT 'self',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lines_report ON expense_lines(report_id);
-- 一张票据在“有效占用”状态下只能被一条费用行认领（硬约束兜底；服务层另有完整占用判定）
CREATE UNIQUE INDEX IF NOT EXISTS ux_lines_receipt_active
    ON expense_lines(receipt_id)
    WHERE status IN ('draft','submitted','approved','returned');

CREATE TABLE IF NOT EXISTS loans (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    trip_id INTEGER NOT NULL REFERENCES trips(id),
    employee_id INTEGER NOT NULL REFERENCES users(id),
    requested_cents INTEGER NOT NULL CHECK(requested_cents > 0),
    approved_cents INTEGER,
    status TEXT NOT NULL DEFAULT 'submitted'
        CHECK(status IN ('submitted','approved','disbursed','settled','closed','rejected','cancelled')),
    reason TEXT NOT NULL DEFAULT '',
    submitted_at TEXT NOT NULL,
    approved_by INTEGER REFERENCES users(id),
    approved_at TEXT,
    approve_note TEXT NOT NULL DEFAULT '',
    rejected_by INTEGER REFERENCES users(id),
    rejected_at TEXT,
    reject_reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_loans_employee ON loans(employee_id);
CREATE INDEX IF NOT EXISTS idx_loans_trip ON loans(trip_id);

CREATE TABLE IF NOT EXISTS settlements (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    report_id INTEGER NOT NULL UNIQUE REFERENCES reports(id),
    trip_id INTEGER NOT NULL REFERENCES trips(id),
    employee_id INTEGER NOT NULL REFERENCES users(id),
    loan_id INTEGER NOT NULL REFERENCES loans(id),
    recognized_total_cents INTEGER NOT NULL,
    loan_balance_cents INTEGER NOT NULL,
    offset_cents INTEGER NOT NULL,
    net_payable_cents INTEGER NOT NULL,
    repayment_due_cents INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'open'
        CHECK(status IN ('open','awaiting_payment','awaiting_repayment','completed')),
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS adjustments (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    report_id INTEGER NOT NULL REFERENCES reports(id),
    line_id INTEGER REFERENCES expense_lines(id),
    employee_id INTEGER NOT NULL REFERENCES users(id),
    amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
    kind TEXT NOT NULL DEFAULT 'recovery',
    reason TEXT NOT NULL,
    evidence TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open'
        CHECK(status IN ('open','partially_repaid','repaid')),
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL,
    repaid_cents INTEGER NOT NULL DEFAULT 0,
    resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_adjustments_report ON adjustments(report_id);
CREATE INDEX IF NOT EXISTS idx_adjustments_employee ON adjustments(employee_id);

CREATE TABLE IF NOT EXISTS payment_orders (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    direction TEXT NOT NULL CHECK(direction IN ('out','in')),
    kind TEXT NOT NULL CHECK(kind IN ('loan_disbursement','net_settlement','repayment','recovery_repayment')),
    employee_id INTEGER NOT NULL REFERENCES users(id),
    amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending','succeeded','failed','unknown')),
    account_label TEXT NOT NULL DEFAULT '',
    receipt_ref TEXT NOT NULL DEFAULT '',
    sim_script TEXT NOT NULL DEFAULT 'normal',
    sim_step INTEGER NOT NULL DEFAULT 0,
    query_count INTEGER NOT NULL DEFAULT 0,
    gateway_ref TEXT NOT NULL DEFAULT '',
    fail_reason TEXT NOT NULL DEFAULT '',
    loan_id INTEGER REFERENCES loans(id),
    report_id INTEGER REFERENCES reports(id),
    settlement_id INTEGER REFERENCES settlements(id),
    adjustment_id INTEGER REFERENCES adjustments(id),
    created_by INTEGER REFERENCES users(id),
    executed_by INTEGER REFERENCES users(id),
    executed_at TEXT,
    settled_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_payments_status ON payment_orders(status);
CREATE INDEX IF NOT EXISTS idx_payments_loan ON payment_orders(loan_id);
CREATE INDEX IF NOT EXISTS idx_payments_settlement ON payment_orders(settlement_id);
CREATE INDEX IF NOT EXISTS idx_payments_adjustment ON payment_orders(adjustment_id);

CREATE TABLE IF NOT EXISTS ledger_entries (
    id INTEGER PRIMARY KEY,
    event_key TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    account TEXT NOT NULL,
    direction TEXT NOT NULL CHECK(direction IN ('debit','credit')),
    amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
    ref_type TEXT NOT NULL DEFAULT '',
    ref_id INTEGER,
    memo TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ledger_account ON ledger_entries(account);
CREATE INDEX IF NOT EXISTS idx_ledger_event ON ledger_entries(event_key);
CREATE INDEX IF NOT EXISTS idx_ledger_time ON ledger_entries(occurred_at, id);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY,
    actor_id INTEGER REFERENCES users(id),
    actor_name TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL DEFAULT '',
    entity_id TEXT NOT NULL DEFAULT '',
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_logs(created_at);

-- ====================================================================
-- 受托申报（限定单据的部门助理代整理；本实现协作协议 = 建议制 suggestion）
-- ====================================================================

-- 员工就“一份本人报销单”向一名助理发出的受托授权
CREATE TABLE IF NOT EXISTS delegations (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    report_id INTEGER NOT NULL REFERENCES reports(id),
    employee_id INTEGER NOT NULL REFERENCES users(id),
    assistant_id INTEGER NOT NULL REFERENCES users(id),
    -- 授权可见字段白名单（JSON 数组）；服务端按此裁剪，不做前端遮罩
    visible_fields_json TEXT NOT NULL DEFAULT '[]',
    -- 允许助理代整理的票据 id 白名单（JSON 数组）；授权范围之外的票/单一律不可见
    receipt_scope_json TEXT NOT NULL DEFAULT '[]',
    expires_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK(status IN ('active','revoked','expired','closed')),
    revoke_reason TEXT NOT NULL DEFAULT '',
    revoked_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_deleg_employee ON delegations(employee_id);
CREATE INDEX IF NOT EXISTS idx_deleg_assistant ON delegations(assistant_id);
CREATE INDEX IF NOT EXISTS idx_deleg_report ON delegations(report_id);

-- 助理代整理建议（草稿分类 / 公务范围关联 / 缺材料问题），携带建议所依据的原值快照
CREATE TABLE IF NOT EXISTS assistant_suggestions (
    id INTEGER PRIMARY KEY,
    delegation_id INTEGER NOT NULL REFERENCES delegations(id),
    report_id INTEGER NOT NULL REFERENCES reports(id),
    receipt_id INTEGER NOT NULL REFERENCES receipts(id),
    -- 关联的员工稿费用行；员工尚未建行时为空（建议可先于建行提出，员工采纳时建行）
    line_id INTEGER REFERENCES expense_lines(id),
    kind TEXT NOT NULL CHECK(kind IN ('line_draft','question')),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending','accepted','rejected','superseded','obsolete','answered')),
    -- 建议载荷（金额/分类/付款人/期间/缺材料问题等）
    payload_json TEXT NOT NULL DEFAULT '{}',
    -- 建议所依据的员工稿原值快照（base_*）；员工稿已变才显示冲突，未变则可直接采用
    base_snapshot_json TEXT NOT NULL DEFAULT '{}',
    conflict_state TEXT NOT NULL DEFAULT 'none'
        CHECK(conflict_state IN ('none','conflict','obsolete')),
    employee_decision_note TEXT NOT NULL DEFAULT '',
    decided_by INTEGER REFERENCES users(id),
    decided_at TEXT,
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_by_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sugg_deleg ON assistant_suggestions(delegation_id);
CREATE INDEX IF NOT EXISTS idx_sugg_report ON assistant_suggestions(report_id);
CREATE INDEX IF NOT EXISTS idx_sugg_status ON assistant_suggestions(status);

-- 员工对本人稿每票的逐票核实记录；正式真实性声明必须全部通过
CREATE TABLE IF NOT EXISTS line_verifications (
    id INTEGER PRIMARY KEY,
    report_id INTEGER NOT NULL REFERENCES reports(id),
    line_id INTEGER NOT NULL REFERENCES expense_lines(id),
    -- 核实时锁定的票/金额/用途/付款依据指纹（JSON）；相关内容再改需重核
    fingerprint_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'verified' CHECK(status IN ('verified','reset')),
    verified_by INTEGER NOT NULL REFERENCES users(id),
    verified_by_name TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    reset_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_lv_report ON line_verifications(report_id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_lv_line_active
    ON line_verifications(line_id) WHERE status='verified';

-- 正式提交时员工本人的真实性声明（助理不能代作）；每次提交/重核后重新声明
CREATE TABLE IF NOT EXISTS truth_declarations (
    id INTEGER PRIMARY KEY,
    report_id INTEGER NOT NULL REFERENCES reports(id),
    employee_id INTEGER NOT NULL REFERENCES users(id),
    declaration_text TEXT NOT NULL,
    line_fingerprints_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_decl_report ON truth_declarations(report_id);

-- 协作事件流：实际等待、本人裁决项、每处真实操作者的责任追查事实
CREATE TABLE IF NOT EXISTS collaboration_events (
    id INTEGER PRIMARY KEY,
    delegation_id INTEGER REFERENCES delegations(id),
    report_id INTEGER NOT NULL REFERENCES reports(id),
    actor_id INTEGER REFERENCES users(id),
    actor_name TEXT NOT NULL DEFAULT '',
    actor_role TEXT NOT NULL DEFAULT '',
    event_type TEXT NOT NULL,
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cevent_report ON collaboration_events(report_id);
CREATE INDEX IF NOT EXISTS idx_cevent_deleg ON collaboration_events(delegation_id);
"""


def connect(db_file: Path | str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_file or db_path()), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def _apply_migrations(conn: sqlite3.Connection) -> None:
    """对已存在的旧库做幂等的增量迁移（SQLite 不支持 ADD COLUMN IF NOT EXISTS）。"""
    def cols(table: str) -> set[str]:
        return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}

    line_cols = cols("expense_lines")
    for ddl in (
        "ALTER TABLE expense_lines ADD COLUMN payment_evidence TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE expense_lines ADD COLUMN last_edited_by INTEGER",
        "ALTER TABLE expense_lines ADD COLUMN last_edited_by_name TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE expense_lines ADD COLUMN last_edit_source TEXT NOT NULL DEFAULT 'self'",
    ):
        col = ddl.split("ADD COLUMN")[1].strip().split()[0]
        if col not in line_cols:
            conn.execute(ddl)
    user_cols = cols("users")
    if "deactivated_at" not in user_cols:
        conn.execute("ALTER TABLE users ADD COLUMN deactivated_at TEXT")


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    _apply_migrations(conn)
    conn.commit()


def get_db():
    """FastAPI 依赖：每请求一个连接。"""
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
