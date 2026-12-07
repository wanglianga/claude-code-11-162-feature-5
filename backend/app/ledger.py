"""事实台账（复式分录）。

每个资金/费用事件写一组借贷平衡的 ledger_entries；余额一律由分录实时汇总，
不信任任何冗余余额字段。账户体系（虚构公司，仅用于本地模拟）：

  CASH                 公司模拟资金账户（银行存款+库存现金合并）
  LOAN_RECV:<uid>      其他应收款—员工借款
  RECOVERY_RECV:<uid>  其他应收款—追偿调整
  TRAVEL_EXPENSE       差旅费用（按分录 memo 区分类别/行程）
  PAYABLE_EMP:<uid>    其他应付款—员工报销
"""
from __future__ import annotations

import sqlite3
import uuid

from .timeutil import iso

ACCOUNT_CASH = "CASH"
ACCOUNT_EXPENSE = "TRAVEL_EXPENSE"
ACCOUNT_PAYABLE = "PAYABLE_EMP"
ACCOUNT_LOAN_RECV = "LOAN_RECV"
ACCOUNT_RECOVERY_RECV = "RECOVERY_RECV"

ACCOUNT_NAMES = {
    ACCOUNT_CASH: "公司模拟资金账户",
    ACCOUNT_EXPENSE: "差旅费用",
    ACCOUNT_PAYABLE: "其他应付款—员工报销",
    ACCOUNT_LOAN_RECV: "其他应收款—员工借款",
    ACCOUNT_RECOVERY_RECV: "其他应收款—追偿调整",
}


def sub(account: str, user_id: int) -> str:
    return f"{account}:{user_id}"


def post_entries(
    conn: sqlite3.Connection,
    lines: list[tuple[str, str, int, str, int | None, str]],
    *,
    occurred_at: str | None = None,
    event_key: str | None = None,
) -> str:
    """写入一组分录。

    lines: [(account, direction('debit'|'credit'), amount_cents, ref_type, ref_id, memo), ...]
    会校验借贷平衡与金额为正。返回 event_key。
    """
    event_key = event_key or f"EVT-{uuid.uuid4().hex[:12]}"
    ts = occurred_at or iso()
    debit = sum(a for _, d, a, *_ in lines if d == "debit")
    credit = sum(a for _, d, a, *_ in lines if d == "credit")
    if debit != credit:
        raise ValueError(f"台账分录借贷不平衡: 借{debit} 贷{credit} event={event_key}")
    for account, direction, amount, ref_type, ref_id, memo in lines:
        if amount <= 0:
            raise ValueError(f"分录金额必须为正: {account} {amount}")
        conn.execute(
            """INSERT INTO ledger_entries
               (event_key, occurred_at, account, direction, amount_cents,
                ref_type, ref_id, memo, created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (event_key, ts, account, direction, amount, ref_type, ref_id, memo, iso()),
        )
    return event_key


def account_balances(conn: sqlite3.Connection) -> dict[str, int]:
    """资产/费用类账户：借-贷；负债/权益类由调用方按方向解读。这里统一返回 借-贷 净额。"""
    rows = conn.execute(
        """SELECT account,
                  COALESCE(SUM(CASE WHEN direction='debit' THEN amount_cents ELSE 0 END),0) AS dr,
                  COALESCE(SUM(CASE WHEN direction='credit' THEN amount_cents ELSE 0 END),0) AS cr
           FROM ledger_entries GROUP BY account"""
    ).fetchall()
    return {r["account"]: int(r["dr"]) - int(r["cr"]) for r in rows}


def trial_balance(conn: sqlite3.Connection) -> dict:
    dr = conn.execute(
        "SELECT COALESCE(SUM(amount_cents),0) s FROM ledger_entries WHERE direction='debit'"
    ).fetchone()["s"]
    cr = conn.execute(
        "SELECT COALESCE(SUM(amount_cents),0) s FROM ledger_entries WHERE direction='credit'"
    ).fetchone()["s"]
    return {"debit_total_cents": int(dr), "credit_total_cents": int(cr), "balanced": dr == cr}


def list_entries(conn: sqlite3.Connection, limit: int = 500) -> list[dict]:
    rows = conn.execute(
        """SELECT e.*, u.name AS actor_name
           FROM ledger_entries e LEFT JOIN users u ON 0
           ORDER BY e.occurred_at DESC, e.id DESC LIMIT ?""",
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]
