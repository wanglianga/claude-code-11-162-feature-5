#!/usr/bin/env python3
"""端到端验证：对全新临时 SQLite 库启动 FastAPI（TestClient + 真实种子），
按题目约束逐条断言业务不变量与八大场景（含受托申报）。运行：
    cd backend && .venv/bin/python scripts/verify_e2e.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

DB_FILE = Path(tempfile.gettempdir()) / "hj_travel_verify.db"
for suffix in ("", "-wal", "-shm"):
    p = Path(str(DB_FILE) + suffix)
    if p.exists():
        p.unlink()
os.environ["APP_DB_PATH"] = str(DB_FILE)

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

PASS, FAIL = 0, 0
FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✅ {name}")
    else:
        FAIL += 1
        FAILURES.append(f"{name} :: {detail}")
        print(f"  ❌ {name} —— {detail}")


def section(title: str) -> None:
    print(f"\n==== {title} ====")


client = TestClient(app, raise_server_exceptions=False)

with client:
    # ---------------------------------------------------------------- 0. 基础
    section("0. 健康检查与登录")
    r = client.get("/api/health")
    check("健康检查 200", r.status_code == 200 and r.json()["ok"] is True, r.text)

    accounts = {
        "admin": ("admin", "秦观澜"), "zhou": ("manager", "周建国"), "li": ("manager", "李海涛"),
        "chen": ("finance", "陈静"), "wang": ("cashier", "王秀兰"), "lin": ("employee", "林晓"),
        "sun": ("employee", "孙鹏"), "he": ("employee", "何静"), "zheng": ("employee", "郑凯"),
        "wu": ("employee", "吴迪"), "zhao": ("assistant", "赵敏"), "qian": ("assistant", "钱亚男"),
    }
    token: dict[str, str] = {}
    for username, (role, name) in accounts.items():
        r = client.post("/api/auth/login", json={"username": username, "password": "demo1234"})
        ok = r.status_code == 200 and r.json()["user"]["role"] == role and r.json()["user"]["name"] == name
        check(f"登录 {username}（{name}/{role}）", ok, r.text[:200])
        if r.status_code == 200:
            token[username] = r.json()["token"]
    r = client.post("/api/auth/login", json={"username": "lin", "password": "wrong"})
    check("错误密码被拒 401", r.status_code == 401, str(r.status_code))

    def H(u: str) -> dict:
        return {"Authorization": f"Bearer {token[u]}"}

    def _id(username: str) -> int:
        r = client.get("/api/users", headers=H("admin"))
        return next(u["id"] for u in r.json()["users"] if u["username"] == username)

    def api(method: str, path: str, user: str = "lin", **kw):
        return client.request(method, path, headers=H(user), **kw)

    r = client.get("/api/meta/accounts")
    check("账号指南含 12 个虚构人员（含 2 名部门助理）", len(r.json()["accounts"]) == 12, r.text[:200])
    r = client.get("/api/meta/policy")
    check("政策文档声明净额协议", r.json()["company"]["settlement_protocol"] == "net_offset"
          and len(r.json()["articles"]) >= 10)

    # ---------------------------------------------------------------- 1. 主案例 canonical
    section("1. 主案例 C1：500 借款 + A600(酒店800/私200) 第0日 + B200 第3日 → 净额 300")
    r = api("GET", "/api/reports", "lin")
    rb1 = next(x for x in r.json()["reports"] if x["code"] == "RB-2026-1101-XA")
    r = api("GET", f"/api/reports/{rb1['id']}", "lin")
    rep1 = r.json()["report"]
    check("C1 报销单状态 settled（净额已付待关单）", rep1["status"] == "settled", rep1["status"])
    t = rep1["totals"]
    check("核定合计 E=80000 分（600+200，不是上传总额1000）", t["recognized_total"] == 80000, str(t))
    check("票据实付合计保留 100000（800+200）", t["paid_total"] == 100000, str(t))
    check("私人负担合计 20000 保留", t["private_total"] == 20000, str(t))
    hotel = next(l for l in rep1["lines"] if l["category"] == "住宿费")
    taxi = next(l for l in rep1["lines"] if l["category"] == "市内交通")
    check("酒店原票 80000 保留", hotel["paid_cents"] == 80000 and hotel["receipt"]["total_cents"] == 80000)
    check("酒店公务申报 60000 / 私人 20000", hotel["business_cents"] == 60000 and hotel["private_cents"] == 20000)
    check("财务认定酒店可报仅 60000（非80000）", hotel["recognized_cents"] == 60000 and hotel["status"] == "approved",
          str(hotel.get("recognized_cents")))
    check("A 行核准时间为第0日 2026-11-16", hotel["verified_at"].startswith("2026-11-16T09:30"), hotel["verified_at"])
    check("B 行曾因缺期间依据退回（return_count=1）", taxi["return_count"] == 1 and taxi["status"] == "approved",
          str(taxi.get("return_count")))
    check("B 行补证后第3日 2026-11-19 14:00 核准 20000",
          taxi["recognized_cents"] == 20000 and taxi["verified_at"].startswith("2026-11-19T14:00"), taxi["verified_at"])
    stl1 = rep1["settlement"]
    check("结算：借款余额 L=50000", stl1["loan_balance_cents"] == 50000, str(stl1))
    check("结算：轧差 offset=50000", stl1["offset_cents"] == 50000)
    check("结算：净额 net_payable=30000（第3日一笔）", stl1["net_payable_cents"] == 30000
          and stl1["repayment_due_cents"] == 0 and stl1["status"] == "completed", str(stl1))
    r = api("GET", f"/api/loans/{stl1['loan_id']}", "lin")
    loan1 = r.json()["loan"]
    net_pay = next(p for p in rep1["payments"] if p["kind"] == "net_settlement")
    ln_pay = next(p for p in loan1["payments"] if p["kind"] == "loan_disbursement")
    check("净额付款一笔 30000 已成功，时间 2026-11-19 15:10",
          net_pay["amount_cents"] == 30000 and net_pay["status"] == "succeeded"
          and net_pay["settled_at"].startswith("2026-11-19T15:10"), net_pay.get("settled_at"))
    check("借款放款 50000 单独一笔且已到账", ln_pay["amount_cents"] == 50000 and ln_pay["status"] == "succeeded")
    check("借款三态分离：批准500/到账500/未清0（抵后）",
          loan1["approved_cents"] == 50000 and loan1["disbursed_cents"] == 50000
          and loan1["offset_cents"] == 50000 and loan1["outstanding_cents"] == 0
          and loan1["status"] == "settled", str({k: loan1[k] for k in ('approved_cents','disbursed_cents','offset_cents','outstanding_cents','status')}))

    # ---------------------------------------------------------------- 2. 权限隔离
    section("2. 角色与数据隔离")
    lin_id = _id("lin")
    r = api("GET", "/api/trips", "lin")
    check("员工只能看到本人行程", all(t["employee_id"] == lin_id for t in r.json()["trips"]))
    check("员工行程列表含本人主案例行程", any(t["code"] == "TRIP-2026-1101-XA" for t in r.json()["trips"]))
    r = api("GET", "/api/reports", "he")
    he_reports = r.json()["reports"]
    check("何静只能看到本人报销单", all(x["employee_id"] == _id("he") for x in he_reports))
    he_rb = next(x for x in he_reports if x["code"] == "RB-2026-1203-BJ")
    r = api("GET", f"/api/reports/{he_rb['id']}", "lin")
    check("林晓不能查看何静的报销单 → 404", r.status_code == 404, str(r.status_code))
    r = api("GET", "/api/finance/queue", "lin")
    check("员工不能访问财务队列 → 403", r.status_code == 403)
    r = api("GET", "/api/finance/queue", "wang")
    check("出纳不能访问财务核定队列 → 403", r.status_code == 403)
    r = api("POST", f"/api/finance/lines/{hotel['id']}/approve",
            "wang", json={"recognized_cents": 1, "note": "出纳试图改金额"})
    check("出纳不能核定/改可报金额 → 403", r.status_code == 403, str(r.status_code))
    r = api("POST", f"/api/cashier/payments/{net_pay['id']}/execute", "chen")
    check("财务不能执行出纳付款 → 403", r.status_code == 403)
    # 经理自批拦截
    r = api("GET", "/api/trips", "zhou")
    self_trip = next(t for t in r.json()["trips"] if t["code"] == "TRIP-2026-1207-GR")
    r = api("POST", f"/api/trips/{self_trip['id']}/approve", "zhou",
            json={"scope_note": "我自己批自己", "approved_scope": {}})
    check("经理批准本人行程 → 403 self_approval_blocked",
          r.status_code == 403 and r.json()["error"]["code"] == "self_approval_blocked", r.text[:200])
    # 经理只能看直属团队 + 本人
    zhou_trips = {t["code"] for t in api("GET", "/api/trips", "zhou").json()["trips"]}
    check("周建国可见林晓/何静行程与本人行程",
          {"TRIP-2026-1101-XA", "TRIP-2026-1203-BJ", "TRIP-2026-1206-XY", "TRIP-2026-1207-GR"} <= zhou_trips,
          str(zhou_trips))
    check("周建国看不到二部孙鹏/郑凯行程", "TRIP-2026-1202-WN" not in zhou_trips)

    # ---------------------------------------------------------------- 3. 台账事实
    section("3. 事实台账与试算平衡")
    r = api("GET", "/api/ledger/balances", "admin")
    bal = {b["account"]: b["debit_minus_credit_cents"] for b in r.json()["balances"]}
    tb = r.json()["trial_balance"]
    check("台账借贷合计相等", tb["balanced"] and tb["debit_total_cents"] == tb["credit_total_cents"], str(tb))
    check("何静借款账户未清 14000（未知还款未入账）", bal.get(f"LOAN_RECV:{_id('he')}") == 14000, str(bal))
    check("林晓借款账户已轧平 0", bal.get(f"LOAN_RECV:{lin_id}") == 0)
    check("所有员工报销应付账户为 0（已结算）",
          all(bal.get(f"PAYABLE_EMP:{uid}", 0) == 0 for uid in [lin_id, _id("sun"), _id("he"), _id("zheng")]))
    check("差旅费用累计 221000（6 条核定行）", bal.get("TRAVEL_EXPENSE") == 221000, str(bal.get("TRAVEL_EXPENSE")))

    # ---------------------------------------------------------------- 4. C3 回执丢失
    section("4. C3 应还差额 + 还款回执丢失：未知不计清偿，原单查询到账")
    r = api("GET", f"/api/reports/{he_rb['id']}", "he")
    he_rep = r.json()["report"]
    stl3 = he_rep["settlement"]
    check("C3 结算：E=260 < L=400，应还差额 14000",
          stl3["recognized_total_cents"] == 26000 and stl3["loan_balance_cents"] == 40000
          and stl3["offset_cents"] == 26000 and stl3["repayment_due_cents"] == 14000
          and stl3["net_payable_cents"] == 0 and stl3["status"] == "awaiting_repayment", str(stl3))
    rep3 = next(p for p in he_rep["payments"] if p["kind"] == "repayment")
    check("C3 还款单状态 unknown（回执丢失）", rep3["status"] == "unknown" and rep3["receipt_ref"] == "BANK-RCPT-20261205-7781",
          rep3["status"])
    r = api("GET", f"/api/loans/{stl3['loan_id']}", "he")
    check("未知还款下借款未清仍为 14000", r.json()["loan"]["outstanding_cents"] == 14000)
    # 在途时重复发起 → 拒绝
    r = api("POST", "/api/repayments", "he",
            json={"settlement_id": stl3["id"], "amount_cents": 14000, "receipt_ref": "DUP-REF"})
    check("已有在途未知还款时重复发起 → 409 repayment_in_flight（不能换号多付）",
          r.status_code == 409 and r.json()["error"]["code"] == "repayment_in_flight", r.text[:200])
    # 关单闸门拦截
    r = api("POST", f"/api/finance/reports/{he_rb['id']}/close", "chen")
    check("应还未到账时关单 → 409 close_blocked", r.status_code == 409 and r.json()["error"]["code"] == "close_blocked", r.text[:200])
    # 出纳查询原单（种子预置 step=1，本次查询第 2 次确认到账）
    r = api("POST", f"/api/cashier/payments/{rep3['id']}/query", "wang")
    qp = r.json()["payment"]
    check("原单查询后渠道确认到账 succeeded", qp["status"] == "succeeded" and bool(qp["gateway_ref"]), str(qp["status"]))
    r = api("GET", f"/api/loans/{stl3['loan_id']}", "he")
    check("到账后借款未清 = 0", r.json()["loan"]["outstanding_cents"] == 0, str(r.json()["loan"]["outstanding_cents"]))
    r = api("GET", f"/api/reports/{he_rb['id']}", "he")
    check("结算单 completed 且关单条件可满足",
          r.json()["report"]["settlement"]["status"] == "completed"
          and r.json()["report"]["closure"]["can_close"] is True, str(r.json()["report"]["closure"]))
    r = api("POST", f"/api/finance/reports/{he_rb['id']}/close", "chen")
    check("何静 C3 关单成功", r.status_code == 200 and r.json()["report"]["status"] == "closed", r.text[:200])

    # ---------------------------------------------------------------- 5. 争票 + 改名
    section("5. 两单争同票与改名去重")
    r = api("GET", "/api/receipts", "lin")
    hotel_receipt = next(x for x in r.json()["receipts"] if x["receipt_no"] == "HOTEL-XA-FOLIO-088")
    # 林晓新建一张行程并经周建国批准
    r = api("POST", "/api/trips", "lin", json={
        "purpose": "E2E 争票临时行程", "destinations": ["测试市"], "start_date": "2026-12-15",
        "end_date": "2026-12-16", "submit": True})
    t_conf = r.json()["trip"]
    r = api("POST", f"/api/trips/{t_conf['id']}/approve", "zhou",
            json={"scope_note": "E2E 批准", "approved_scope": {"city": "测试市"}})
    check("争票临时行程经理批准", r.status_code == 200, r.text[:200])
    r = api("POST", "/api/reports", "lin", json={"trip_id": t_conf["id"], "title": "E2E 争票另一单"})
    rb_conf = r.json()["report"]
    r = api("POST", f"/api/reports/{rb_conf['id']}/lines", "lin", json={
        "receipt_id": hotel_receipt["id"], "category": "住宿费", "description": "重复认领同票",
        "payer_type": "self", "paid_cents": 80000, "business_cents": 60000, "private_cents": 20000,
        "period_basis": "x"})
    check("另一单认领已占用票据 → 409 receipt_occupied",
          r.status_code == 409 and r.json()["error"]["code"] == "receipt_occupied", r.text[:250])
    check("冲突详情指出原报销单 RB-2026-1101-XA",
          "RB-2026-1101-XA" in r.json()["error"]["message"], r.json()["error"]["message"])
    # 改名不生成新票
    r = api("POST", "/api/receipts", "lin", json={
        "receipt_no": "E2E-RENAME-001", "issuer": "改名测试酒店", "kind": "hotel", "total_cents": 10000,
        "file_name": "原件.jpg", "file_content": "e2e-rename-content-ABC"})
    rc1 = r.json()
    check("首次登记新建票据", r.status_code == 200 and rc1["created"] is True, r.text[:200])
    r = api("POST", "/api/receipts", "lin", json={
        "receipt_no": "E2E-RENAME-001", "issuer": "改名测试酒店", "kind": "hotel", "total_cents": 10000,
        "file_name": "改名后_副本.png", "file_content": "e2e-rename-content-ABC"})
    rc2 = r.json()
    check("同内容改名再登记 → 同一票据且 created=false（内容哈希去重）",
          r.status_code == 200 and rc2["created"] is False and rc2["receipt"]["id"] == rc1["receipt"]["id"]
          and rc2["dedup_reason"] == "content_hash", r.text[:250])
    check("两个文件名别名都保留",
          set(["原件.jpg", "改名后_副本.png"]) <= set(rc2["receipt"]["file_aliases"] + [rc2["receipt"]["file_name"]]),
          str(rc2["receipt"]["file_aliases"]))

    # ---------------------------------------------------------------- 6. 全新 E2E 完整净额流程
    section("6. 全新单据端到端：申请→批准行程→借款批准→放款→逐行→补证→核定→结算→付款→关单")
    r = api("POST", "/api/trips", "lin", json={
        "purpose": "E2E 完整流程：城东项目验收", "destinations": ["城东"], "start_date": "2026-12-20",
        "end_date": "2026-12-22"})
    t_e2e = r.json()["trip"]
    check("员工提交行程（默认 submit）", t_e2e["status"] == "submitted")
    # 行程未批准时申请借款 → 拒绝
    r = api("POST", "/api/loans", "lin", json={"trip_id": t_e2e["id"], "requested_cents": 50000})
    check("行程未经理批准时借款申请被拒 409", r.status_code == 409, r.text[:200])
    r = api("POST", f"/api/trips/{t_e2e['id']}/approve", "zhou",
            json={"scope_note": "批准城东 3 天", "approved_scope": {"city": "城东", "hotel_nights": 2}})
    check("经理批准行程范围", r.status_code == 200 and r.json()["trip"]["status"] == "approved")
    r = api("POST", "/api/loans", "lin", json={"trip_id": t_e2e["id"], "requested_cents": 50000, "reason": "E2E 备用金"})
    ln_e2e = r.json()["loan"]
    check("借款申请提交（submitted）", ln_e2e["status"] == "submitted" and ln_e2e["requested_cents"] == 50000)
    r = api("POST", f"/api/finance/loans/{ln_e2e['id']}/approve", "chen",
            json={"approved_cents": 50000, "note": "同意"})
    ln_e2e = r.json()["loan"]
    disb_order = r.json()["payment"]
    check("财务批准借款但尚未到账（approved；生成待执行放款指令）",
          ln_e2e["status"] == "approved" and ln_e2e["approved_cents"] == 50000
          and disb_order["status"] == "pending" and disb_order["kind"] == "loan_disbursement", r.text[:200])
    r = api("POST", f"/api/cashier/payments/{disb_order['id']}/execute", "wang", json={})
    check("出纳执行放款 → succeeded，借款变为 disbursed",
          r.status_code == 200 and r.json()["payment"]["status"] == "succeeded", r.text[:200])
    r = api("GET", f"/api/loans/{ln_e2e['id']}", "lin")
    check("借款实际到账 50000", r.json()["loan"]["disbursed_cents"] == 50000 and r.json()["loan"]["status"] == "disbursed")
    # 票据与报销单
    r = api("POST", "/api/receipts", "lin", json={
        "receipt_no": "E2E-HOTEL-900", "issuer": "城东宾馆", "kind": "hotel", "title": "城东住宿2晚",
        "total_cents": 60000, "service_start": "2026-12-20", "service_end": "2026-12-22",
        "period_evidence": "账单两晚", "file_name": "e2e_hotel.pdf",
        "sample": {"nights": [{"date": "2026-12-20", "cents": 30000}, {"date": "2026-12-21", "cents": 30000}]}})
    rc_h = r.json()["receipt"]
    r = api("POST", "/api/receipts", "lin", json={
        "receipt_no": "E2E-TAXI-901", "issuer": "城东出租", "kind": "taxi", "title": "缺期间打车票",
        "total_cents": 20000, "file_name": "e2e_taxi.jpg"})
    rc_t = r.json()["receipt"]
    r = api("POST", "/api/reports", "lin", json={"trip_id": t_e2e["id"], "title": "E2E 城东报销"})
    rb_e2e = r.json()["report"]
    r = api("POST", f"/api/reports/{rb_e2e['id']}/lines", "lin", json={
        "receipt_id": rc_h["id"], "category": "住宿费", "description": "城东住宿（全公务）",
        "payer_type": "self", "paid_cents": 60000, "business_cents": 60000, "private_cents": 0,
        "service_start": "2026-12-20", "service_end": "2026-12-22", "period_basis": "两晚明细"})
    line_a = r.json()["line"]
    check("添加费用行 A（600）", r.status_code == 200 and line_a["status"] == "draft")
    r = api("POST", f"/api/reports/{rb_e2e['id']}/lines", "lin", json={
        "receipt_id": rc_t["id"], "category": "市内交通", "description": "打车（无期间依据）",
        "payer_type": "self", "paid_cents": 20000, "business_cents": 20000, "private_cents": 0,
        "period_basis": ""})
    line_b = r.json()["line"]
    # 拆分不平 → 400
    r = api("POST", f"/api/reports/{rb_e2e['id']}/lines", "lin", json={
        "receipt_id": rc_t["id"], "category": "其他", "paid_cents": 10000,
        "business_cents": 9000, "private_cents": 0})
    check("公务+私人≠实付 → 400", r.status_code == 400, r.text[:150])
    # 受托规则：未逐票核实不能正式提交
    r = api("POST", f"/api/reports/{rb_e2e['id']}/submit", "lin")
    check("未逐票核实就提交 → 409 lines_not_verified",
          r.status_code == 409 and r.json()["error"]["code"] == "lines_not_verified", r.text[:200])
    rep_before = api("GET", f"/api/reports/{rb_e2e['id']}", "lin").json()["report"]
    for l in rep_before["lines"]:
        vr = api("POST", f"/api/reports/{rb_e2e['id']}/lines/{l['id']}/verify", "lin",
                 json={"note": "E2E 员工本人逐票核实"})
        check(f"逐票核实第 {l['seq']} 行", vr.status_code == 200 and vr.json()["verification"]["status"] == "verified",
              vr.text[:150])
    r = api("POST", f"/api/reports/{rb_e2e['id']}/submit", "lin")
    check("提交报销单", r.status_code == 200 and r.json()["report"]["status"] == "submitted")
    check("正式提交含员工本人真实性声明",
          bool(r.json()["report"].get("truth_declaration")), str(r.json()["report"].get("truth_declaration")))
    # 财务：A 核准 600；B 退回补证
    r = api("POST", f"/api/finance/lines/{line_a['id']}/approve", "chen",
            json={"recognized_cents": 60000, "note": "全部公务"})
    check("A 核定 600", r.status_code == 200 and r.json()["line"]["recognized_cents"] == 60000, r.text[:200])
    r = api("POST", f"/api/finance/lines/{line_b['id']}/return", "chen",
            json={"reason": "缺少服务期间依据：请补充行程单/支付时间"})
    check("B 退回补证", r.status_code == 200 and r.json()["line"]["status"] == "returned")
    r = api("GET", f"/api/reports/{rb_e2e['id']}", "lin")
    check("报销单变为 needs_supplement", r.json()["report"]["status"] == "needs_supplement")
    # 补证沿用原行
    r = api("POST", f"/api/lines/{line_b['id']}/supplement", "lin",
            json={"evidence": "网约车行程单 E2E-DIDI-1：2026-12-21 18:40 城东高铁站→项目部", "file_name": "e2e_didi.png"})
    lb2 = r.json()["line"]
    check("补证后原行重新 submitted，return_count=1，票据身份不变",
          lb2["status"] == "submitted" and lb2["return_count"] == 1 and lb2["receipt_id"] == rc_t["id"])
    r = api("POST", f"/api/finance/lines/{line_b['id']}/approve", "chen",
            json={"recognized_cents": 20000, "note": "期间已补齐"})
    check("B 补证后核定 200", r.status_code == 200 and r.json()["line"]["status"] == "approved")
    r = api("GET", f"/api/reports/{rb_e2e['id']}", "chen")
    rep_e2e = r.json()["report"]
    check("全部终态后报销单 verified", rep_e2e["status"] == "verified" and rep_e2e["totals"]["recognized_total"] == 80000)
    # 结算
    r = api("POST", f"/api/finance/reports/{rb_e2e['id']}/settle", "chen")
    stl_e2e = r.json()["settlement"]
    check("E2E 结算：E=800 L=500 → offset500 净额300 一笔",
          stl_e2e["offset_cents"] == 50000 and stl_e2e["net_payable_cents"] == 30000
          and stl_e2e["repayment_due_cents"] == 0 and stl_e2e["status"] == "awaiting_payment", str(stl_e2e))
    net_e2e = next(p for p in r.json()["report"]["payments"] if p["kind"] == "net_settlement")
    check("生成唯一净额付款指令 30000 pending", net_e2e["status"] == "pending" and net_e2e["amount_cents"] == 30000)
    # 付款前关单被拦
    r = api("POST", f"/api/finance/reports/{rb_e2e['id']}/close", "chen")
    check("净额未付时关单 → 409", r.status_code == 409 and r.json()["error"]["code"] == "close_blocked")
    r = api("POST", f"/api/cashier/payments/{net_e2e['id']}/execute", "wang", json={})
    check("出纳执行净额付款 → succeeded", r.status_code == 200 and r.json()["payment"]["status"] == "succeeded", r.text[:200])
    r = api("POST", f"/api/finance/reports/{rb_e2e['id']}/close", "chen")
    check("付款到账后关单成功", r.status_code == 200 and r.json()["report"]["status"] == "closed", r.text[:200])
    r = api("GET", f"/api/loans/{ln_e2e['id']}", "lin")
    check("E2E 借款最终 closed 且未清 0", r.json()["loan"]["status"] == "closed"
          and r.json()["loan"]["outstanding_cents"] == 0)

    # ---------------------------------------------------------------- 7. 未知对外付款协议
    section("7. 对外付款未知：保原操作、查询推进、禁止重复发起")
    r = api("POST", "/api/trips", "lin", json={
        "purpose": "E2E 未知放款测试", "destinations": ["测试"], "start_date": "2026-12-25", "end_date": "2026-12-26"})
    t_unk = r.json()["trip"]
    api("POST", f"/api/trips/{t_unk['id']}/approve", "zhou", json={"scope_note": "ok", "approved_scope": {}})
    r = api("POST", "/api/loans", "lin", json={"trip_id": t_unk["id"], "requested_cents": 10000})
    ln_unk = r.json()["loan"]
    r = api("POST", f"/api/finance/loans/{ln_unk['id']}/approve", "chen", json={"approved_cents": 10000})
    pay_unk = r.json()["payment"]
    r = api("POST", f"/api/cashier/payments/{pay_unk['id']}/execute", "wang", json={"sim_script": "unknown_then_ok"})
    check("执行后渠道超时 → unknown", r.json()["payment"]["status"] == "unknown", r.text[:200])
    r = api("POST", f"/api/cashier/payments/{pay_unk['id']}/execute", "wang", json={})
    check("对 unknown 单再次执行 → 409 payment_unknown（只能查询）",
          r.status_code == 409 and r.json()["error"]["code"] == "payment_unknown", r.text[:200])
    r = api("POST", f"/api/cashier/payments/{pay_unk['id']}/query", "wang")
    check("第 1 次查询仍 unknown", r.json()["payment"]["status"] == "unknown")
    r = api("POST", f"/api/cashier/payments/{pay_unk['id']}/query", "wang")
    check("第 2 次查询确认 succeeded", r.json()["payment"]["status"] == "succeeded" and bool(r.json()["payment"]["gateway_ref"]))
    r = api("GET", f"/api/loans/{ln_unk['id']}", "lin")
    check("未知放款最终到账，借款 disbursed", r.json()["loan"]["disbursed_cents"] == 10000 and r.json()["loan"]["status"] == "disbursed")

    # ---------------------------------------------------------------- 8. 经理更换
    section("8. 经理更换与新经理审批")
    he_id = _id("he")
    li_id = _id("li")
    zhou_id = _id("zhou")
    r = api("POST", "/api/admin/org-change", "admin",
            json={"employee_id": he_id, "new_manager_id": li_id, "reason": "E2E 组织调整"})
    check("管理员执行经理更换", r.status_code == 200 and any(u["id"] == he_id and u["manager_id"] == li_id for u in r.json()["users"]),
          r.text[:200])
    r = api("GET", "/api/org-changes", "admin")
    check("组织变更留痕", any(c["employee_id"] == he_id and c["old_manager_id"] == zhou_id
                              and c["new_manager_id"] == li_id for c in r.json()["changes"]))
    r = api("GET", "/api/trips", "li")
    t_xy = next(t for t in r.json()["trips"] if t["code"] == "TRIP-2026-1206-XY")
    check("新经理李海涛队列出现何静咸阳行程", t_xy is not None and t_xy["status"] == "submitted")
    r = api("POST", f"/api/trips/{t_xy['id']}/approve", "li",
            json={"scope_note": "更换后批准咸阳移交", "approved_scope": {"city": "咸阳"}})
    check("新经理批准该行程成功", r.status_code == 200 and r.json()["trip"]["status"] == "approved", r.text[:200])
    r = api("POST", "/api/admin/org-change", "he",
            json={"employee_id": he_id, "new_manager_id": zhou_id})
    check("员工不能执行组织变更 → 403", r.status_code == 403)

    # ---------------------------------------------------------------- 9. 事后否认追偿链（C6）
    section("9. C6 已付费用被后证据否认 → 追偿调整（不删转账）→ 还款 → 关单")
    r = api("GET", "/api/reports", "zheng")
    rb_z = next(x for x in r.json()["reports"] if x["code"] == "RB-2026-1120-TC")
    r = api("GET", f"/api/reports/{rb_z['id']}", "chen")
    rep_z = r.json()["report"]
    l_hotel_z = next(l for l in rep_z["lines"] if l["receipt"]["receipt_no"] == "HOTEL-TC-FOLIO-312")
    r = api("GET", f"/api/loans/{rep_z['settlement']['loan_id']}", "chen")
    loan_z = r.json()["loan"]
    original_pays = rep_z["payments"] + loan_z["payments"]
    original_codes = {p["code"]: p for p in original_pays}
    check("C6 基线已关单且两笔原转账存在",
          rep_z["status"] == "closed" and "PAY-LN-TC06" in original_codes and "PAY-2026-1120-NET" in original_codes)
    r = api("POST", f"/api/finance/lines/{l_hotel_z['id']}/deny", "chen", json={
        "reason": "协查回函证实该期间未入住，账单流水不存在，费用证据被否认",
        "evidence": "虚构协查回函 HC-2026-1205-09"})
    check("财务开追偿调整 50000", r.status_code == 200 and r.json()["adjustment"]["amount_cents"] == 50000
          and r.json()["adjustment"]["status"] == "open", r.text[:250])
    adj = r.json()["adjustment"]
    r = api("GET", f"/api/reports/{rb_z['id']}", "chen")
    check("否认后关单闸门出现追偿未清 blocker",
          any(b["code"] == "adjustment_open" for b in r.json()["report"]["closure"]["blockers"]))
    r = api("POST", f"/api/finance/reports/{rb_z['id']}/close", "chen")
    check("追偿未清关单 → 409", r.status_code == 409 and r.json()["error"]["code"] == "close_blocked")
    r = api("POST", "/api/repayments", "zheng", json={
        "adjustment_id": adj["id"], "amount_cents": 50000,
        "receipt_ref": "BANK-RCPT-20261206-RECOVERY", "sim_script": "normal"})
    rec_pay = r.json()["payment"]
    check("郑凯发起追偿还款", r.status_code == 200 and rec_pay["kind"] == "recovery_repayment" and rec_pay["status"] == "pending")
    r = api("POST", f"/api/cashier/payments/{rec_pay['id']}/query", "wang")
    check("出纳查询确认追偿款到账", r.json()["payment"]["status"] == "succeeded")
    r = api("GET", f"/api/reports/{rb_z['id']}", "chen")
    check("追偿调整状态 repaid", r.json()["report"]["adjustments"][0]["status"] == "repaid")
    r = api("POST", f"/api/finance/reports/{rb_z['id']}/close", "chen")
    check("追偿结清后重新关单成功", r.status_code == 200 and r.json()["report"]["status"] == "closed", r.text[:200])
    r = api("GET", f"/api/reports/{rb_z['id']}", "chen")
    final_rep = r.json()["report"]
    r = api("GET", f"/api/loans/{final_rep['settlement']['loan_id']}", "chen")
    final_loan = r.json()["loan"]
    codes_now = {p["code"]: p for p in final_rep["payments"] + final_loan["payments"]}
    check("原真实转账仍在且金额/状态不变（未删未改）",
          codes_now.get("PAY-LN-TC06", {}).get("status") == "succeeded"
          and codes_now["PAY-LN-TC06"]["amount_cents"] == 60000
          and codes_now["PAY-2026-1120-NET"]["status"] == "succeeded"
          and codes_now["PAY-2026-1120-NET"]["amount_cents"] == 20000)
    r = api("GET", "/api/ledger/balances", "admin")
    check("追偿后台账仍平衡", r.json()["trial_balance"]["balanced"], str(r.json()["trial_balance"]))
    bal2 = {b["account"]: b["debit_minus_credit_cents"] for b in r.json()["balances"]}
    check("郑凯追偿应收已收回（RECOVERY_RECV:zheng = 0）",
          bal2.get(f"RECOVERY_RECV:{_id('zheng')}", 0) == 0, str(bal2))

    # ---------------------------------------------------------------- 10. 审计（在重置前核对本轮 E2E 全部关键动作留痕）
    section("10. 审计日志")
    r = api("GET", "/api/ledger/audit", "admin")
    actions = {l["action"] for l in r.json()["logs"]}
    for must in ["trip.approve", "loan.approve", "payment.succeeded", "line.approve",
                 "line.return", "line.supplement", "settlement.create", "report.close",
                 "line.deny_after_settlement", "org.change_manager", "repayment.submit"]:
        check(f"审计记录含 {must}", must in actions, str(sorted(actions))[:400])

    # ---------------------------------------------------------------- 11. 演示动作 + 重置
    section("11. 演示剧本动作端点（重置后逐个真实执行）")
    r = api("POST", "/api/demo/reset", "admin", json={})
    check("管理员重置演示数据", r.status_code == 200 and r.json()["counts"]["users"] == 12, r.text[:200])
    # 重置会清空 sessions，重新登录 admin 取得新令牌
    r = client.post("/api/auth/login", json={"username": "admin", "password": "demo1234"})
    token["admin"] = r.json()["token"]
    for key in ["private-stay", "file-rename", "duplicate-receipt", "self-approve",
                "manager-change", "receipt-lost", "denial-chain", "delegation-collaboration"]:
        r = api("POST", "/api/demo/action", "admin", json={"key": key})
        ok = r.status_code == 200 and r.json()["ok"] and r.json()["result"]["ok"]
        nsteps = len(r.json().get("result", {}).get("steps", [])) if r.status_code == 200 else 0
        check(f"演示动作 {key} 执行成功（{nsteps} 步）", ok, r.text[:300])
    r = api("GET", "/api/meta/scenarios")
    check("场景目录含 8 个剧本（含受托申报）", len(r.json()["scenarios"]) == 8)
    # 重置后的演示链也应留下关键审计
    r = api("GET", "/api/ledger/audit", "admin")
    actions_after = {l["action"] for l in r.json()["logs"]}
    for must in ["org.change_manager", "line.deny_after_settlement", "report.close",
                 "repayment.submit", "receipt.dedup"]:
        check(f"重置后演示审计含 {must}", must in actions_after, str(sorted(actions_after))[:400])

    # ---------------------------------------------------------------- 12. 受托申报（建议制）
    section("12. 受托申报：限定授权、服务端裁剪、建议冲突、逐票核实、撤权/离职、责任追查")
    # 第 11 节的受托剧本会消耗汉中草稿单，这里恢复全新种子基线再验证完整链路
    r = api("POST", "/api/demo/reset", "admin", json={})
    check("受托专章前重置到全新种子", r.status_code == 200 and r.json()["counts"]["delegations"] == 2, r.text[:200])
    # 重置清空了会话，重新取得受托相关令牌
    t2: dict[str, str] = {}
    for u in ("lin", "sun", "zhao", "qian", "chen", "zhou", "wang", "admin"):
        rr = client.post("/api/auth/login", json={"username": u, "password": "demo1234"})
        check(f"重新登录 {u}", rr.status_code == 200, rr.text[:120])
        t2[u] = rr.json()["token"]

    def H2(u: str) -> dict:
        return {"Authorization": f"Bearer {t2[u]}"}

    def a2(method: str, path: str, user: str, **kw):
        return client.request(method, path, headers=H2(user), **kw)

    # 12.0 助理工作台与服务端裁剪
    r = a2("GET", "/api/assistant/workspace", "zhao")
    check("助理工作台 200", r.status_code == 200, r.text[:200])
    ws = r.json()["delegations"]
    check("赵敏同时持有两份受托授权（帮多人）", len(ws) == 2, str(len(ws)))
    dlg_lin = next(d for d in ws if d["employee"]["name"] == "林晓")
    dlg_sun = next(d for d in ws if d["employee"]["name"] == "孙鹏")
    check("按本单授权范围隔开：孙鹏单不含林晓票甲",
          all(x["receipt_no"] != "HOTEL-HZ-FOLIO-701" for x in dlg_sun["receipts"]))
    check("林晓单含票甲/票乙两张授权票",
          {x["receipt_no"] for x in dlg_lin["receipts"]} == {"HOTEL-HZ-FOLIO-701", "TRAIN-HZ-G2208"})
    cropped_line = next(l for l in dlg_lin["lines"] if l["receipt_id"])
    check("私人消费行金额不下发助理（服务端裁剪而非遮罩）",
          cropped_line["private_cents"] is None and cropped_line["_private_cents_hidden"] is True,
          str(cropped_line)[:200])
    rc_jia = next(x for x in dlg_lin["receipts"] if x["receipt_no"] == "HOTEL-HZ-FOLIO-701")
    check("完整卡号在结构化票面中被裁剪为尾号",
          "6222021234567890123" not in str(rc_jia["sample"]) and "****" in str(rc_jia["sample"]),
          str(rc_jia["sample"])[:200])
    pe = next(l for l in dlg_lin["lines"] if l.get("payment_evidence"))["payment_evidence"]
    check("付款依据中的完整卡号同样被裁剪", "6222021234567890123" not in pe and "****0123" in pe, pe)
    check("助理响应不含其他单据字段（无 recognized/verify_note）",
          all(k not in cropped_line for k in ("recognized_cents", "verify_note", "supplement_evidence")))

    # 12.1 受托边界：助理不能作声明/批准/借款/改稿
    rb_hz = next(x for x in a2("GET", "/api/reports", "lin").json()["reports"]
                 if x["code"] == "RB-2026-1205-HZ")
    full = a2("GET", f"/api/reports/{rb_hz['id']}", "lin").json()["report"]
    line_jia = next(l for l in full["lines"] if l["receipt"]["receipt_no"] == "HOTEL-HZ-FOLIO-701")
    r = a2("PUT", f"/api/lines/{line_jia['id']}", "zhao",
           json={"receipt_id": line_jia["receipt_id"], "category": "住宿费",
                 "paid_cents": 1, "business_cents": 1, "private_cents": 0})
    check("助理直接改员工稿 → 403", r.status_code == 403, str(r.status_code))
    r = a2("POST", "/api/loans", "zhao", json={"trip_id": full["trip_id"], "requested_cents": 100})
    check("助理领取借款 → 403", r.status_code == 403, str(r.status_code))
    r = a2("POST", f"/api/reports/{rb_hz['id']}/submit", "zhao")
    check("助理代作真实性声明/正式提交 → 403", r.status_code == 403, str(r.status_code))
    r = a2("GET", "/api/finance/queue", "zhao")
    check("助理不能进入财务核定队列 → 403", r.status_code == 403)
    r = a2("GET", "/api/ledger/audit", "zhao")
    check("助理不能访问审计/台账 → 403", r.status_code == 403)
    r = a2("GET", "/api/cashier/payments", "zhao")
    check("助理不能进出纳资金端点（改收款账户/放款）→ 403", r.status_code == 403)
    r = a2("POST", "/api/receipts", "zhao", json={
        "receipt_no": "ZHAO-NO-1", "issuer": "无权登记", "total_cents": 1000})
    check("助理不能自行登记票据 → 403", r.status_code == 403)
    # 通用业务列表不得向助理泄露他人单据（受托材料只走裁剪后的工作台）
    r = a2("GET", "/api/receipts", "zhao")
    check("助理在通用票据库看不到他人票据", r.status_code == 200 and r.json()["receipts"] == [])
    r = a2("GET", "/api/reports", "zhao")
    check("助理在通用报销列表看不到他人报销单", r.status_code == 200 and r.json()["reports"] == [])
    r = a2("GET", f"/api/reports/{rb_hz['id']}", "zhao")
    check("助理直连他人报销单详情 → 404（只能走受托裁剪视图）", r.status_code == 404)
    r = a2("POST", f"/api/trips/{full['trip_id']}/approve", "zhao",
           json={"scope_note": "助理试图经理批准", "approved_scope": {}})
    check("助理不能经理批准 → 403", r.status_code == 403)
    # 超出本单票据授权范围的建议被拒
    out_receipt = dlg_sun["receipts"][0]["id"]
    r = a2("POST", f"/api/assistant/delegations/{dlg_lin['id']}/suggestions", "zhao",
           json={"receipt_id": out_receipt, "category": "住宿费",
                 "paid_cents": 40000, "business_cents": 40000, "private_cents": 0})
    check("助理建议超出授权票据范围 → 403", r.status_code == 403 and r.json()["error"]["code"] == "forbidden")

    # 12.2 员工并行改稿（建议制无需等待）：依据新付款凭证把票甲 800 改 720
    r = a2("PUT", f"/api/lines/{line_jia['id']}", "lin", json={
        "receipt_id": line_jia["receipt_id"], "category": "住宿费",
        "description": "汉中住宿（新付款凭证核减）", "payer_type": "self", "payer_name": "",
        "paid_cents": 72000, "business_cents": 72000, "private_cents": 0,
        "service_start": "2026-12-03", "service_end": "2026-12-05",
        "period_basis": "酒店复核房费720",
        "payment_evidence": "新支付凭证 WX-20261206-NEW 扣款 720.00 元（卡号 ****9012）"})
    check("员工依据新凭证即时改 720（不等待助理）", r.status_code == 200, r.text[:200])
    coll = a2("GET", f"/api/reports/{rb_hz['id']}/collaboration", "lin").json()
    s760 = next(s for s in coll["suggestions"] if s["kind"] == "line_draft")
    check("助理第4分钟到达的 760 建议与员工 720 并列冲突（非最后保存者赢）",
          s760["conflict_state"] == "conflict" and s760["status"] == "pending",
          f"{s760['conflict_state']}/{s760['status']}")
    check("建议携带据以整理的原字段值快照 800",
          s760["base_snapshot"] is not None and s760["base_snapshot"]["paid_cents"] == 80000
          and s760["payload"]["paid_cents"] == 76000, str(s760)[:200])

    # 12.3 同金额但付款依据已换 → 仍判冲突
    r = a2("PUT", f"/api/lines/{line_jia['id']}", "lin", json={
        "receipt_id": line_jia["receipt_id"], "category": "住宿费",
        "description": "汉中住宿两晚+迷你吧（私人）", "payer_type": "self", "payer_name": "林晓",
        "paid_cents": 80000, "business_cents": 72000, "private_cents": 8000,
        "service_start": "2026-12-03", "service_end": "2026-12-05",
        "period_basis": "结账单：两晚房费各360，迷你吧80为私人",
        "payment_evidence": "更换后的付款凭证 WX-NEW-999（同金额800，凭证号已换）"})
    check("同金额换付款依据的修改成功", r.status_code == 200)
    coll = a2("GET", f"/api/reports/{rb_hz['id']}/collaboration", "lin").json()
    s760 = next(s for s in coll["suggestions"] if s["kind"] == "line_draft")
    check("金额相同但付款依据已换仍标记冲突", s760["conflict_state"] == "conflict")

    # 12.4 未决建议/问题阻止正式申报；员工拒绝 760、答复问题
    r = a2("POST", f"/api/reports/{rb_hz['id']}/submit", "lin")
    check("未裁决建议时正式申报被拦", r.status_code == 409
          and r.json()["error"]["code"] in ("lines_not_verified", "suggestions_pending"))
    # 即使先逐票核实，未决建议仍单独阻止申报（未决票据不能进入正式申报）
    full = a2("GET", f"/api/reports/{rb_hz['id']}", "lin").json()["report"]
    for l in full["lines"]:
        a2("POST", f"/api/reports/{rb_hz['id']}/lines/{l['id']}/verify", "lin", json={"note": "先核实"})
    r = a2("POST", f"/api/reports/{rb_hz['id']}/submit", "lin")
    check("已核实但建议未决 → 409 suggestions_pending",
          r.status_code == 409 and r.json()["error"]["code"] == "suggestions_pending", r.text[:200])
    r = a2("POST", f"/api/suggestions/{s760['id']}/decide", "lin",
           json={"action": "reject", "note": "新付款凭证为720，拒绝助理760解释"})
    check("员工拒绝助理 760 建议", r.status_code == 200 and r.json()["suggestion"]["status"] == "rejected")
    q = next(s for s in coll["suggestions"] if s["kind"] == "question")
    r = a2("POST", f"/api/suggestions/{q['id']}/answer", "lin",
           json={"answer": "迷你吧80已自行现金支付，与房费扣款分开"})
    check("员工答复助理缺材料问题", r.status_code == 200 and r.json()["suggestion"]["status"] == "answered")
    # 助理通过 API 再提一个缺材料问题，员工答复（覆盖 question.ask 完整往返）
    r = a2("POST", f"/api/assistant/delegations/{dlg_lin['id']}/questions", "zhao", json={
        "receipt_id": line_jia["receipt_id"],
        "question": "请提供票甲最新 720 元付款凭证的流水号以便关联公务范围。"})
    check("助理提出缺材料问题", r.status_code == 200 and r.json()["suggestion"]["kind"] == "question")
    q2_id = r.json()["suggestion"]["id"]
    r = a2("POST", f"/api/suggestions/{q2_id}/answer", "lin",
           json={"answer": "流水号 WX-20261206-NEW，已填入付款依据。"})
    check("员工答复新问题", r.status_code == 200 and r.json()["suggestion"]["status"] == "answered")

    # 12.5 票乙：员工不等票甲，处理独立票；助理建议可采纳并自动建行
    r = a2("POST", f"/api/assistant/delegations/{dlg_lin['id']}/suggestions", "zhao", json={
        "receipt_id": next(x for x in dlg_lin["receipts"] if x["receipt_no"] == "TRAIN-HZ-G2208")["id"],
        "category": "交通费", "description": "西安北-汉中高铁往返", "payer_type": "self",
        "paid_cents": 26000, "business_cents": 26000, "private_cents": 0,
        "service_start": "2026-12-03", "service_end": "2026-12-05",
        "period_basis": "12306 客票日期与行程一致"})
    check("助理对独立票乙提建议（与票甲并行）", r.status_code == 200)
    s_yi = r.json()["suggestion"]
    check("票乙员工稿未变，建议无冲突", s_yi["conflict_state"] == "none", s_yi["conflict_state"])
    r = a2("POST", f"/api/suggestions/{s_yi['id']}/decide", "lin",
           json={"action": "accept", "note": "本人核实后采纳"})
    check("员工采纳票乙建议", r.status_code == 200 and r.json()["suggestion"]["status"] == "accepted")
    full = a2("GET", f"/api/reports/{rb_hz['id']}", "lin").json()["report"]
    yi_line = next(l for l in full["lines"] if l["receipt"]["receipt_no"] == "TRAIN-HZ-G2208")
    check("采纳后建行的实际操作者标注为助理代填",
          yi_line["assistant_filled"] is True and yi_line["last_edited_by_name"] == "赵敏"
          and yi_line["last_edit_source"].startswith("assistant_suggestion:"), str(yi_line)[:200])

    # 12.6 助理代填即使无冲突也必须员工逐票核实；核实后改动需重核
    r = a2("POST", f"/api/reports/{rb_hz['id']}/submit", "lin")
    check("代填行未逐票核实 → 409 lines_not_verified",
          r.status_code == 409 and r.json()["error"]["code"] == "lines_not_verified", r.text[:200])
    full = a2("GET", f"/api/reports/{rb_hz['id']}", "lin").json()["report"]
    for l in full["lines"]:
        vr = a2("POST", f"/api/reports/{rb_hz['id']}/lines/{l['id']}/verify", "lin",
                json={"note": f"本人逐票核实第{l['seq']}行"})
        check(f"逐票核实第 {l['seq']} 行", vr.status_code == 200)
    full = a2("GET", f"/api/reports/{rb_hz['id']}", "lin").json()["report"]
    check("全部费用行已本人核实", all(l["employee_verified"] for l in full["lines"]))
    # 核实后再改票甲 → 指纹失效
    a2("PUT", f"/api/lines/{line_jia['id']}", "lin", json={
        "receipt_id": line_jia["receipt_id"], "category": "住宿费",
        "description": "汉中住宿（核实后再次核减）", "payer_type": "self", "payer_name": "",
        "paid_cents": 70000, "business_cents": 70000, "private_cents": 0,
        "service_start": "2026-12-03", "service_end": "2026-12-05",
        "period_basis": "再次核减700", "payment_evidence": "凭证 WX-700"})
    r = a2("POST", f"/api/reports/{rb_hz['id']}/submit", "lin")
    check("核实后内容再改需重核 → 409", r.status_code == 409
          and r.json()["error"]["code"] in ("lines_not_verified", "verification_stale"), r.text[:200])
    # 重新核实票甲后正式提交，绑定本人真实性声明
    full = a2("GET", f"/api/reports/{rb_hz['id']}", "lin").json()["report"]
    lj2 = next(l for l in full["lines"] if l["receipt"]["receipt_no"] == "HOTEL-HZ-FOLIO-701")
    a2("POST", f"/api/reports/{rb_hz['id']}/lines/{lj2['id']}/verify", "lin", json={"note": "重核"})
    r = a2("POST", f"/api/reports/{rb_hz['id']}/submit", "lin",
           json={"declaration_text": "本人声明本单票据金额用途付款依据均经逐票核实真实"})
    check("逐票核实+声明后正式提交成功",
          r.status_code == 200 and r.json()["report"]["status"] == "submitted", r.text[:200])
    submitted = a2("GET", f"/api/reports/{rb_hz['id']}", "chen").json()["report"]
    check("经理/财务可见员工本人真实性声明", bool(submitted["truth_declaration"])
          and "本人声明" in submitted["truth_declaration"]["declaration_text"])
    check("经理/财务可见助理代填来源行", submitted["assistant_filled_seqs"] == [yi_line["seq"]],
          str(submitted["assistant_filled_seqs"]))
    check("正式提交后受托授权闭环为 closed",
          all(d["status"] == "closed" for d in submitted["delegations"]))
    # 原审核不省略：财务仍须对受托单逐行核定（代填不替代财务复核）
    for l in submitted["lines"]:
        rr = a2("POST", f"/api/finance/lines/{l['id']}/approve", "chen",
                json={"recognized_cents": l["business_cents"], "note": "受托单仍逐行财务核定"})
        check(f"财务对受托单第 {l['seq']} 行逐行核定（审核未省略）", rr.status_code == 200, rr.text[:160])
    reviewed = a2("GET", f"/api/reports/{rb_hz['id']}", "chen").json()["report"]
    check("受托单全部行核定后状态为 verified（原审核流程保留）",
          reviewed["status"] == "verified", reviewed["status"])

    # 12.7 责任追查：协作事件记录真实操作者与裁决项
    trace = a2("GET", f"/api/reports/{rb_hz['id']}/collaboration", "lin").json()
    etypes = {e["event_type"] for e in trace["events"]}
    for must in ("delegation.create", "suggestion.create", "question.ask", "question.answer",
                 "suggestion.reject", "suggestion.accept", "line.verify", "verification.reset"):
        check(f"责任追查事件流含 {must}", must in etypes, str(sorted(etypes)))
    check("每条建议保留真实助理操作者",
          all(s["created_by_name"] == "赵敏" for s in trace["suggestions"]))
    check("本人裁决项记录裁决人与结论",
          all((s["decided_by_name"] in ("林晓", None)) for s in trace["suggestions"]))

    # 12.8 撤权与助理离职：停止新取材料/新提交，旧建议受限保留
    # 在孙鹏草稿单上演示撤权（该单仍为 draft）
    rb_yl = next(x for x in a2("GET", "/api/reports", "sun").json()["reports"]
                 if x["code"] == "RB-2026-1204-YL")
    dlg_sun_id = next(d["id"] for d in a2("GET", "/api/delegations", "sun").json()["delegations"])
    r = a2("POST", f"/api/delegations/{dlg_sun_id}/revoke", "sun", json={"reason": "E2E 撤权"})
    check("员工撤权成功", r.status_code == 200 and r.json()["delegation"]["status"] == "revoked")
    r = a2("POST", f"/api/assistant/delegations/{dlg_sun_id}/suggestions", "zhao", json={
        "receipt_id": dlg_sun["receipts"][0]["id"], "category": "住宿费",
        "paid_cents": 40000, "business_cents": 40000, "private_cents": 0})
    check("撤权后助理旧页面保存 → 409 delegation_not_active",
          r.status_code == 409 and r.json()["error"]["code"] == "delegation_not_active", r.text[:160])
    ws_after = next(d for d in a2("GET", "/api/assistant/workspace", "zhao").json()["delegations"]
                    if d["id"] == dlg_sun_id)
    check("撤权后停止新材料下发但记录保留", ws_after["materials_stopped"] is True
          and len(ws_after["receipts"]) == 0)
    # 助理离职：停用钱亚男（其无授权，验证流程）；再验证停用后无法登录
    r = a2("POST", "/api/admin/assistants/12/deactivate", "admin", json={"reason": "E2E 离职"})
    check("管理员停用助理", r.status_code == 200 and r.json()["revoked_delegations"] == 0)
    r = client.post("/api/auth/login", json={"username": "qian", "password": "demo1234"})
    check("离职助理登录被拒 401", r.status_code == 401, str(r.status_code))

    # 12.9 审计留痕覆盖受托关键动作
    r = a2("GET", "/api/ledger/audit", "admin")
    dl_actions = {l["action"] for l in r.json()["logs"]}
    for must in ("delegation.create", "delegation.revoke", "suggestion.create", "question.ask",
                 "suggestion.accept", "suggestion.reject", "line.verify", "assistant.deactivate"):
        check(f"受托审计记录含 {must}", must in dl_actions, str(sorted(dl_actions))[:400])

print(f"\n================ 验证结果：{PASS} 通过 / {FAIL} 失败 ================")
if FAIL:
    print("失败项：")
    for f in FAILURES:
        print(" -", f)
    sys.exit(1)
print("ALL E2E CHECKS PASSED")
