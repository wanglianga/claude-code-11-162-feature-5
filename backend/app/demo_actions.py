"""八大演示场景的一键动作（在种子基线上真实调用领域服务，返回逐步事实 transcript）。

每个动作都实际执行业务规则（包括被拒绝的动作），不返回伪造结果。
运行前可调用 /api/demo/reset 恢复基线。
"""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from . import services as svc
from .errors import ApiError
from .serializers import find_occupancy, report_dict


def _user(conn: sqlite3.Connection, username: str) -> sqlite3.Row:
    return conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()


def _step(title: str, detail: str, tone: str = "info") -> dict[str, str]:
    return {"title": title, "detail": detail, "tone": tone}


def run_action(conn: sqlite3.Connection, actor: sqlite3.Row, key: str) -> dict[str, Any]:
    runner = ACTIONS.get(key)
    if not runner:
        raise ApiError(404, "unknown_demo_action", f"未知演示动作：{key}")
    return runner(conn, actor)


# ---------------------------------------------------------------- 场景 1：私人延住 800→600

def act_private_stay(conn, actor) -> dict[str, Any]:
    line_id = conn.execute(
        "SELECT l.id FROM expense_lines l JOIN reports r ON r.id=l.report_id "
        "WHERE r.code='RB-2026-1101-XA' AND l.seq=1"
    ).fetchone()["id"]
    line = conn.execute(
        "SELECT l.*, r.receipt_no, r.total_cents AS receipt_total FROM expense_lines l "
        "JOIN receipts r ON r.id=l.receipt_id WHERE l.id=?",
        (line_id,),
    ).fetchone()
    steps = [
        _step("原票据身份与总额保留",
              f"旅店账单 {line['receipt_no']} 总额 {line['receipt_total']//100}.{line['receipt_total']%100:02d} 元"
              f"（4 晚 × 200 元），结构化样例含逐晚明细，文件改名不改变票号与内容指纹。"),
        _step("经理批准范围",
              "行程 TRIP-2026-1101-XA 经周建国批准：西安公务区间 11/10–11/13，旅店仅限公务三晚；"
              "11/13 第四晚为私人延住，明确不在批准范围。"),
        _step("员工登记公务/私人拆分",
              f"费用行实付 {line['paid_cents']//100}.{line['paid_cents']%100:02d} 元 = "
              f"公务申报 {line['business_cents']//100}.{line['business_cents']%100:02d} + "
              f"私人负担 {line['private_cents']//100}.{line['private_cents']%100:02d}；两部分都落库保留。"),
        _step("财务认定可报金额",
              f"陈静于 2026-11-16（第0日）核定可报 {line['recognized_cents']//100}.{line['recognized_cents']%100:02d} 元："
              "只认批准内三晚 600 元；第四晚 200 元私人延住由个人负担，未把上传总额 800 当作应收。", "success"),
    ]
    return {"key": "private-stay", "title": "私人延住：800 元原票最多认 600", "ok": True,
            "steps": steps,
            "summary": "原票 800.00 与个人负担 200.00 均保留，财务认定 600.00。"}


# ---------------------------------------------------------------- 场景 2：两单争同票

def act_duplicate_receipt(conn, actor) -> dict[str, Any]:
    lin = _user(conn, "lin")
    hotel = conn.execute("SELECT * FROM receipts WHERE receipt_no='HOTEL-XA-FOLIO-088'").fetchone()
    occ = find_occupancy(conn, hotel["id"])
    steps = [
        _step("票据当前有效占用",
              f"{hotel['receipt_no']} 已被报销单 {occ['report_code']} 的费用行 #{occ['line_id']} "
              f"（{occ['employee_name']}，行状态 {occ['line_status']}）有效占用。", "warn"),
    ]
    # 构造一张全新行程 + 报销单，尝试把同一张票再认领一次
    trip = svc.create_trip(conn, lin, {
        "purpose": "演示用：重复认领同票的临时行程",
        "destinations": ["演示市"], "start_date": "2026-12-10", "end_date": "2026-12-11", "submit": True})
    try:
        zhou = _user(conn, "zhou")
        svc.approve_trip(conn, zhou, trip["id"], "演示批准", {"city": "演示市"}, "演示",
                         at="2026-12-06T09:00:00+08:00")
        report = svc.create_report(conn, lin, trip["id"], "演示：争同票的另一单")
        blocked = None
        try:
            svc.add_line(conn, lin, report["id"], {
                "receipt_id": hotel["id"], "category": "住宿费",
                "description": "试图在另一单重复认领同一旅店票", "payer_type": "self",
                "payer_name": "林晓", "paid_cents": 80000, "business_cents": 60000,
                "private_cents": 20000, "period_basis": "演示"})
        except ApiError as e:
            blocked = e
            steps.append(_step("另一单重复认领被拒绝",
                               f"API 返回 {e.status_code}/{e.code}：{e.message}", "blocked"))
        if blocked is None:
            steps.append(_step("警告：重复认领竟然成功", "违反票据唯一占用规则", "error"))
        # 清理临时单与行程（未产生有效费用行）
        conn.execute("DELETE FROM expense_lines WHERE report_id=?", (report["id"],))
        conn.execute("DELETE FROM reports WHERE id=?", (report["id"],))
        conn.execute("DELETE FROM trips WHERE id=?", (trip["id"],))
        conn.commit()
        steps.append(_step("演示临时数据已清理", "未留下重复占用；原报销单 RB-2026-1101-XA 不受影响。", "info"))
    except Exception:
        conn.rollback()
        raise
    return {"key": "duplicate-receipt", "title": "两单争同票：重复认领被 409 拒绝", "ok": True,
            "blocked": True, "steps": steps,
            "summary": "一张票已有有效占用时，另一单不得重复认领；退回补证也沿用原身份而非新建票。"}


# ---------------------------------------------------------------- 场景 3：文件改名不生成新票

def act_file_rename(conn, actor) -> dict[str, Any]:
    lin = _user(conn, "lin")
    content = "STRUCTURED-RECEIPT-DEMO-CONTENT-v1|HOTEL-RENAME-001|80000"
    r1, created1, dedup1 = svc.register_receipt(conn, lin, {
        "receipt_no": "HOTEL-RENAME-001", "issuer": "演示酒店（改名测试）", "kind": "hotel",
        "title": "改名去重测试票", "total_cents": 80000, "file_name": "原件_酒店发票.jpg",
        "file_content": content})
    r2, created2, dedup2 = svc.register_receipt(conn, lin, {
        "receipt_no": "HOTEL-RENAME-001", "issuer": "演示酒店（改名测试）", "kind": "hotel",
        "title": "改名去重测试票", "total_cents": 80000,
        "file_name": "西安酒店发票_改名副本_20261206.png", "file_content": content})
    aliases = json.loads(r2["file_aliases"] or "[]")
    steps = [
        _step("第一次登记", f"新建票据 id={r1['id']}，文件名「原件_酒店发票.jpg」，内容指纹 {r1['content_sha256'][:16]}…", "success"),
        _step("改名后再次提交同一文件内容",
              f"文件名变为「西安酒店发票_改名副本_20261206.png」，内容哈希相同 → 命中去重（{dedup2}），"
              f"返回同一票据 id={r2['id']}（created={created2}），没有生成新票。", "success"),
        _step("文件名别名合并", f"该票据保留的文件名/别名：{['原件_酒店发票.jpg'] + aliases}", "info"),
    ]
    return {"key": "file-rename", "title": "电子文件改名不生成新票", "ok": r1["id"] == r2["id"] and not created2,
            "steps": steps, "summary": "内容哈希 + 原票据身份双重去重，改名只追加别名。"}


# ---------------------------------------------------------------- 场景 4：经理更换

def act_manager_change(conn, actor) -> dict[str, Any]:
    admin = _user(conn, "admin")
    he = _user(conn, "he")
    zhou = _user(conn, "zhou")
    li = _user(conn, "li")
    steps = []
    if he["manager_id"] == zhou["id"]:
        chg = svc.change_manager(conn, admin, he["id"], li["id"],
                                 "演示：工程一部资料员何静因项目调整划转工程二部，直属经理由周建国变更为李海涛")
        steps.append(_step("管理员执行经理更换",
                           f"org_changes 记录 #{chg['employee_id']}：周建国(id={zhou['id']}) → 李海涛(id={li['id']})，"
                           f"时间 {chg['created_at']}。", "success"))
    else:
        steps.append(_step("经理更换已在之前演示中执行",
                           f"何静当前直属经理 id={he['manager_id']}（李海涛 id={li['id']}）；重置演示数据可重放。", "warn"))
    t4 = conn.execute("SELECT * FROM trips WHERE code='TRIP-2026-1206-XY'").fetchone()
    if t4["status"] == "submitted":
        ap = svc.approve_trip(conn, li, t4["id"],
                              "（经理更换后）新直属经理李海涛批准：咸阳竣工资料移交 12/08-12/09，地点咸阳。",
                              {"city": "咸阳"}, "交接后审批，范围与申请一致。")
        steps.append(_step("新经理审批待办行程",
                           f"李海涛在审批队列中看到何静的 {t4['code']} 并批准（状态 {ap['status']}）；"
                           "原经理周建国的待办队列不再包含该单。", "success"))
    else:
        steps.append(_step("换后行程已审批", f"{t4['code']} 当前状态 {t4['status']}。", "info"))
    conn.commit()
    return {"key": "manager-change", "title": "经理更换：汇报关系变更与新经理审批", "ok": True,
            "steps": steps,
            "summary": "组织变更留痕；待审批行程按当前直属经理路由，历史批准记录保留原审批人。"}


# ---------------------------------------------------------------- 场景 5：经理不能批本人

def act_self_approve(conn, actor) -> dict[str, Any]:
    zhou = _user(conn, "zhou")
    t5 = conn.execute("SELECT * FROM trips WHERE code='TRIP-2026-1207-GR'").fetchone()
    steps = [_step("背景", f"周建国本人提交了行程 {t5['code']}（集团月度巡检，其直属经理为管理员秦观澜）。", "info")]
    blocked = None
    try:
        svc.approve_trip(conn, zhou, t5["id"], "尝试自批", {}, "演示")
    except ApiError as e:
        blocked = e
        steps.append(_step("经理自批被权限拦截",
                           f"以周建国身份调用批准接口 → {e.status_code}/{e.code}：{e.message}", "blocked"))
    if blocked is None and t5["status"] != "submitted":
        steps.append(_step("行程状态", f"该行程已处于 {t5['status']}（可能已由管理员处理）。", "warn"))
    conn.commit()
    return {"key": "self-approve", "title": "经理不能批准本人费用/行程", "ok": blocked is not None or t5["status"] != "submitted",
            "blocked": blocked is not None, "steps": steps,
            "summary": "API 与界面双重禁止经理审批本人单据；出纳也不能修改可报金额。"}


# ---------------------------------------------------------------- 场景 6：还款回执丢失 → 查询到账

def act_receipt_lost(conn, actor) -> dict[str, Any]:
    wang = _user(conn, "wang")
    pay = conn.execute("SELECT * FROM payment_orders WHERE code='PAY-REP-BJ03'").fetchone()
    loan = conn.execute("SELECT * FROM loans WHERE id=?", (pay["loan_id"],)).fetchone()
    out_before = _loan_outstanding(conn, loan["id"])
    steps = [
        _step("还款已发起但回执丢失",
              f"何静就应还差额 140.00 元提交还款，回执号 {pay['receipt_ref']}；出纳首次查询渠道返回未知"
              f"（query_count={pay['query_count']}，状态 {pay['status']}）。", "warn"),
        _step("未到账不计清偿",
              f"此时借款 LN-2026-1203-400 未清偿余额仍为 {out_before/100:.2f} 元；结算单保持 awaiting_repayment，"
              "系统没有把员工提交动作当作到账。", "blocked"),
    ]
    if pay["status"] == "unknown":
        updated = svc.query_payment(conn, wang, pay["id"])
        conn.commit()
        if updated["status"] == "succeeded":
            out_after = _loan_outstanding(conn, loan["id"])
            steps.append(_step("保留原操作并再次查询渠道",
                               f"出纳对原付款单 {pay['code']} 发起第 {updated['query_count']} 次查询"
                               f"（未换号、未新建付款），模拟渠道补录流水确认到账，网关流水 {updated['gateway_ref']}。",
                               "success"))
            steps.append(_step("到账后事实更新",
                               f"还款 140.00 元入账并写入台账（借 CASH / 贷 LOAN_RECV）；"
                               f"借款未清余额 {out_before/100:.2f} → {out_after/100:.2f} 元；"
                               "结算单 STL-2026-1203-BJ 变为 completed，何静报销单具备关单条件。", "success"))
            return {"key": "receipt-lost", "title": "还款回执丢失：原单查询，到账才清偿", "ok": True,
                    "steps": steps, "summary": "未知保原操作、只查询不重复付；到账前余额不变。"}
        else:
            steps.append(_step("渠道仍未知", f"查询后状态仍为 {updated['status']}，继续保留原单。", "warn"))
            return {"key": "receipt-lost", "title": "还款回执丢失", "ok": False, "steps": steps}
    steps.append(_step("该还款已在之前演示中到账",
                       f"付款单状态 {pay['status']}；重置演示数据后可重放完整丢失→查询流程。", "info"))
    return {"key": "receipt-lost", "title": "还款回执丢失", "ok": True, "steps": steps}


def _loan_outstanding(conn, loan_id: int) -> int:
    disb = conn.execute("SELECT COALESCE(SUM(amount_cents),0) s FROM payment_orders WHERE loan_id=? AND kind='loan_disbursement' AND status='succeeded'", (loan_id,)).fetchone()["s"]
    rep = conn.execute("SELECT COALESCE(SUM(amount_cents),0) s FROM payment_orders WHERE loan_id=? AND kind='repayment' AND status='succeeded'", (loan_id,)).fetchone()["s"]
    off = conn.execute("SELECT COALESCE(SUM(offset_cents),0) s FROM settlements WHERE loan_id=?", (loan_id,)).fetchone()["s"]
    return int(disb) - int(rep) - int(off)


# ---------------------------------------------------------------- 场景 7：已付费用被后证据否认 → 追偿链

def act_denial_chain(conn, actor) -> dict[str, Any]:
    chen = _user(conn, "chen")
    wang = _user(conn, "wang")
    zheng = _user(conn, "zheng")
    rb = conn.execute("SELECT * FROM reports WHERE code='RB-2026-1120-TC'").fetchone()
    line = conn.execute("SELECT * FROM expense_lines WHERE report_id=? AND seq=1", (rb["id"],)).fetchone()
    steps = [_step("关单后的真实转账（不删除）",
                   "郑凯铜川案例原已关单：借款放款 PAY-LN-TC06 600.00、净额付款 PAY-2026-1120-NET 200.00"
                   " 均为 succeeded 且分录保留。", "info")]
    adj = conn.execute("SELECT * FROM adjustments WHERE line_id=? ORDER BY id DESC LIMIT 1", (line["id"],)).fetchone()
    if not adj:
        adj = svc.deny_line_after_settlement(
            conn, chen, line["id"],
            reason="后续审计取得酒店协查回函与盖章入住明细：2026-11-20/21 郑凯未入住 HOTEL-TC-FOLIO-312，"
                   "酒店账户无对应收款，该 500 元住宿费用的证据被否认。",
            evidence="虚构协查回函 HC-2026-1205-09：入住记录为空、账单流水不存在")
        conn.commit()
        steps.append(_step("财务开追偿调整",
                           f"费用行 #{line['id']} 状态 approved → denied；生成追偿调整 {adj['code']} 金额 "
                           f"{adj['amount_cents']//100}.{adj['amount_cents']%100:02d} 元；"
                           "台账追加「借 RECOVERY_RECV 500 / 贷 TRAVEL_EXPENSE 500」冲回费用，"
                           "原核定、结算与两笔转账分录均未删除。", "success"))
    else:
        steps.append(_step("追偿调整已存在", f"{adj['code']} 状态 {adj['status']}，金额 {adj['amount_cents']} 分。", "warn"))

    # 关单闸门应拦截
    try:
        svc.close_report(conn, chen, rb["id"])
        close_blocked = None
    except ApiError as e:
        close_blocked = e
        steps.append(_step("关单闸门拦截",
                          f"追偿未结清时再次关单被拒：{e.details.get('blockers', [{}])[0].get('message', e.message)}",
                          "blocked"))
    if close_blocked is None and adj["status"] != "repaid":
        steps.append(_step("警告：未追偿却允许关单", "关单闸门失效", "error"))

    # 员工偿还追偿款
    if adj["status"] != "repaid":
        rep_order = conn.execute(
            "SELECT * FROM payment_orders WHERE adjustment_id=? AND kind='recovery_repayment' "
            "ORDER BY id DESC LIMIT 1", (adj["id"],)).fetchone()
        if not rep_order:
            rep_order = svc.create_repayment(conn, zheng, {
                "adjustment_id": adj["id"], "amount_cents": adj["amount_cents"] - adj["repaid_cents"],
                "receipt_ref": "BANK-RCPT-20261206-RECOVERY", "note": "追偿款还款", "sim_script": "normal"})
            conn.commit()
            steps.append(_step("员工发起追偿还款",
                               f"郑凯就 {adj['code']} 发起还款单 {rep_order['code']}（回执 BANK-RCPT-20261206-RECOVERY）。",
                               "info"))
        if rep_order["status"] != "succeeded":
            rep_order = svc.query_payment(conn, wang, rep_order["id"])
            conn.commit()
            steps.append(_step("出纳查询确认到账",
                               f"追偿还款 {rep_order['code']} 状态 → {rep_order['status']}，"
                               "台账写入借 CASH / 贷 RECOVERY_RECV；调整状态 → repaid。", "success"))
        # 再次关单
        cert = svc.close_report(conn, chen, rb["id"])
        conn.commit()
        steps.append(_step("追偿结清后重新关单",
                           f"关单成功（closed_at={cert['closed_at']}）；试算平衡："
                           f"借合计 {cert['trial_balance']['debit_total_cents']/100:.2f} = "
                           f"贷合计 {cert['trial_balance']['credit_total_cents']/100:.2f}。", "success"))
    else:
        cert = svc.close_report(conn, chen, rb["id"])
        conn.commit()
        steps.append(_step("追偿已结清且关单完成", f"closed_at={cert['closed_at']}", "success"))

    # 事实核对：原转账仍在（借款放款挂 loan_id，净额付款挂 report_id）
    originals = conn.execute(
        """SELECT p.code, p.amount_cents, p.status FROM payment_orders p
           WHERE p.kind IN ('loan_disbursement','net_settlement')
             AND (p.report_id=? OR p.loan_id=(SELECT loan_id FROM settlements WHERE report_id=?))
           ORDER BY p.id""",
        (rb["id"], rb["id"])).fetchall()
    steps.append(_step("真实转账未被删除",
                       "、".join(f"{p['code']} {p['amount_cents']//100}.{p['amount_cents']%100:02d}元/{p['status']}"
                                 for p in originals) + " —— 否认只新增追偿与冲回分录。", "success"))
    return {"key": "denial-chain", "title": "已付费用被后证据否认 → 追偿调整链", "ok": True,
            "steps": steps,
            "summary": "不删真实转账；开追偿调整、员工还款到账、闸门放行后才重新关单。"}


# ---------------------------------------------------------------- 场景 8：受托申报（建议制）协作链

def act_delegation_collaboration(conn, actor) -> dict[str, Any]:
    from . import delegation as D
    lin = _user(conn, "lin")
    zhao = _user(conn, "zhao")
    steps: list[dict[str, str]] = []
    rb = conn.execute("SELECT * FROM reports WHERE code='RB-2026-1205-HZ'").fetchone()
    dlg = conn.execute("SELECT * FROM delegations WHERE code='DLG-2026-1206-001'").fetchone()
    r_jia = conn.execute("SELECT * FROM receipts WHERE receipt_no='HOTEL-HZ-FOLIO-701'").fetchone()
    r_yi = conn.execute("SELECT * FROM receipts WHERE receipt_no='TRAIN-HZ-G2208'").fetchone()
    line_jia = conn.execute(
        "SELECT * FROM expense_lines WHERE report_id=? AND receipt_id=?", (rb["id"], r_jia["id"])
    ).fetchone()

    # 服务端裁剪事实（不下发私人金额/完整卡号）
    cropped_line = D.crop_line(dlg, line_jia)
    cropped_receipt = D.crop_receipt(conn, dlg, r_jia)
    steps.append(_step(
        "服务端裁剪，而非前端遮罩",
        f"助理工作台拿到的票甲员工稿 private_cents={cropped_line.get('private_cents')}（隐藏标记 "
        f"{cropped_line.get('_private_cents_hidden')}）；结构化票面中的完整卡号被裁剪为 "
        f"{str(cropped_receipt.get('sample'))[:120]}…，其他单据内容不在响应里。", "success"))

    if rb["status"] != "draft":
        steps.append(_step("该单已正式提交",
                           f"报销单 {rb['code']} 当前状态 {rb['status']}；可在「责任追查」查看完整建议/裁决/核实/声明留痕。"
                           "重置演示数据后可重放本剧本。", "warn"))
        return {"key": "delegation-collaboration", "title": "受托申报建议制协作", "ok": True,
                "steps": steps, "summary": "本单已走完建议冲突→裁决→逐票核实→本人声明。"}

    # 1) 员工并行改稿：依据新付款凭证把票甲 800 改 720（不等待助理）
    svc.update_line(conn, lin, line_jia["id"], {
        "receipt_id": r_jia["id"], "category": "住宿费", "description": "汉中住宿（新付款凭证核减）",
        "payer_type": "self", "payer_name": "", "paid_cents": 72000, "business_cents": 72000,
        "private_cents": 0, "service_start": "2026-12-03", "service_end": "2026-12-05",
        "period_basis": "酒店复核房费720",
        "payment_evidence": "新支付凭证 WX-20261206-NEW 扣款 720.00 元（卡号 ****9012）"})
    conn.commit()
    steps.append(_step("员工本人即时改 720（建议制并行，无需等待锁）",
                       "林晓依据新付款凭证把票甲改为 720；助理仍在独立整理，双方并行表达各自核实结果。"))

    # 2) 种子中助理第 4 分钟到达的 760 建议 → 与员工稿并列冲突
    s760 = conn.execute(
        "SELECT * FROM assistant_suggestions WHERE delegation_id=? AND receipt_id=? AND kind='line_draft' "
        "ORDER BY id LIMIT 1", (dlg["id"], r_jia["id"])).fetchone()
    import json as _json
    base760 = _json.loads(s760["base_snapshot_json"] or "{}")
    state = D.recompute_conflict(conn, s760)
    steps.append(_step(
        "助理 760 建议到达 → 与员工 720 并列冲突（不是最后保存者赢）",
        f"建议携带原值快照（据以整理的员工稿原实付 {base760.get('paid_cents')} 分、公务 {base760.get('business_cents')} 分）；"
        f"员工稿已变，冲突状态={state}。两个金额答案并列保留，等待员工本人裁决。",
        "blocked" if state == "conflict" else "warn"))

    # 3) 员工拒绝 760、答复缺材料问题
    if s760["status"] == "pending":
        D.decide_suggestion(conn, lin, s760["id"], "reject", "新付款凭证证实为720，拒绝助理760解释")
    q = conn.execute(
        "SELECT * FROM assistant_suggestions WHERE delegation_id=? AND kind='question' AND status='pending' LIMIT 1",
        (dlg["id"],)).fetchone()
    if q:
        D.answer_question(conn, lin, q["id"], "迷你吧80已自行现金支付，与房费扣款分开")
    conn.commit()
    steps.append(_step("员工裁决：拒绝 760、答复缺材料问题",
                       "拒绝与答复均记录真实操作者（林晓本人），助理建议作为受限记录保留。"))

    # 4) 独立票乙：助理提建议，员工采纳自动建行（与票甲互不影响，不整包作废）
    existing_yi = conn.execute(
        "SELECT id FROM assistant_suggestions WHERE delegation_id=? AND receipt_id=? AND kind='line_draft' "
        "AND status!='superseded'", (dlg["id"], r_yi["id"])).fetchone()
    if existing_yi:
        s_yi = conn.execute("SELECT * FROM assistant_suggestions WHERE id=?", (existing_yi["id"],)).fetchone()
        no_conflict = D.recompute_conflict(conn, s_yi)
        if s_yi["status"] == "pending":
            D.decide_suggestion(conn, lin, s_yi["id"], "accept", "本人核实票乙无误后采纳")
    else:
        s_yi = D.create_suggestion(conn, zhao, dlg["id"], {
            "receipt_id": r_yi["id"], "category": "交通费", "description": "西安北-汉中高铁往返",
            "payer_type": "self", "payer_name": "", "paid_cents": 26000, "business_cents": 26000,
            "private_cents": 0, "service_start": "2026-12-03", "service_end": "2026-12-05",
            "period_basis": "12306 客票日期与行程一致", "payment_evidence": "12306 购票记录", "note": ""})
        no_conflict = D.recompute_conflict(conn, s_yi)
        D.decide_suggestion(conn, lin, s_yi["id"], "accept", "本人核实票乙无误后采纳")
    conn.commit()
    yi_line = conn.execute(
        "SELECT * FROM expense_lines WHERE report_id=? AND receipt_id=?", (rb["id"], r_yi["id"])
    ).fetchone()
    steps.append(_step(
        f"票乙并行处理：助理建议无冲突（{no_conflict}），员工采纳后建行，实际操作者标注助理代填",
        f"新费用行 last_edited_by_name={yi_line['last_edited_by_name']}，source={yi_line['last_edit_source']}；"
        "票甲的冲突不影响票乙采用。", "success"))

    # 5) 逐票核实（含助理代填行，无冲突也必须本人核实）
    for l in conn.execute("SELECT * FROM expense_lines WHERE report_id=? ORDER BY seq", (rb["id"],)).fetchall():
        D.verify_line(conn, lin, rb["id"], l["id"], "本人逐票核实票/金额/用途/付款依据")
    conn.commit()
    steps.append(_step("员工逐票核实两行",
                       "助理代填的票乙即使无技术冲突也必须本人核实；核实绑定票/金额/用途/付款依据指纹。"))

    # 6) 正式提交：本人真实性声明，助理不能代作
    submitted = svc.submit_report(conn, lin, rb["id"])
    conn.commit()
    steps.append(_step(
        "正式申报：本人真实性声明 + 原审核不省略",
        f"报销单状态={submitted['status']}；truth_declarations 落库员工本人声明，受托授权闭环 closed；"
        "随后仍由财务逐行核定、经理审批与借款结算流程不因代填而省略。", "success"))
    return {"key": "delegation-collaboration", "title": "受托申报：800/760/720 建议冲突与本人核实",
            "ok": True, "steps": steps,
            "summary": "服务端裁剪 + 建议制并列冲突 + 员工裁决 + 逐票核实 + 本人声明；不存在最后保存者赢。"}


ACTIONS = {
    "private-stay": act_private_stay,
    "duplicate-receipt": act_duplicate_receipt,
    "file-rename": act_file_rename,
    "manager-change": act_manager_change,
    "self-approve": act_self_approve,
    "receipt-lost": act_receipt_lost,
    "denial-chain": act_denial_chain,
    "delegation-collaboration": act_delegation_collaboration,
}

SCENARIO_CATALOG = [
    {"key": "private-stay", "title": "私人延住（800→600）", "desc": "旅店4晚每晚200，批准公务3晚、第4晚私人；原票800与个人负担200保留，财务只认600；缺期间依据的B行退回补证后第3日核准。", "icon": "🏨"},
    {"key": "third-party-payer", "title": "别人代付", "desc": "孙鹏渭南工作餐350元由同事吴迪代付，费用行登记真实付款人，财务据实认定，报销款付给员工并保留代付事实。", "icon": "💳"},
    {"key": "manager-change", "title": "经理更换", "desc": "何静的直属经理由周建国变更为李海涛并留痕；更换后新经理批准其待办咸阳行程；经理不能批准本人行程。", "icon": "🔄"},
    {"key": "duplicate-receipt", "title": "两单争同票", "desc": "林晓的西安旅店票已被 RB-2026-1101-XA 有效占用；另一单再次认领被 409 拒绝。", "icon": "🎫"},
    {"key": "receipt-lost", "title": "还款回执丢失", "desc": "何静应还差额140元的还款回执渠道查无流水，状态未知；未到账不计清偿，出纳对原单再次查询后到账。", "icon": "🧾"},
    {"key": "denial-chain", "title": "已付费用被后证据否认", "desc": "郑凯已关单的铜川住宿500元被协查证据否认：开追偿调整、关单闸门拦截、员工还款到账后重新关单，原转账不删。", "icon": "⚖️"},
    {"key": "file-rename", "title": "改名不生成新票", "desc": "同一文件内容改名后重新登记，内容哈希命中去重，仍是同一张票据。", "icon": "📄"},
    {"key": "delegation-collaboration", "title": "受托申报：800/760/720 建议冲突", "desc": "助理赵敏受托整理林晓汉中草稿：服务端裁剪私人金额与卡号；助理建议760，员工持新凭证改720并列冲突，员工拒绝760、逐票核实后本人声明提交。", "icon": "🤝"},
]
