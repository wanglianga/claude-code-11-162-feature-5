import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useAuth } from '../auth'
import { api, centsToYuan, fmtMoney, fmtDateTime, fmtDate, yuanToCents, PAYER_LABEL, KIND_LABEL, ApiError } from '../api'
import {
  Btn, Card, ErrorBox, Field, Input, Modal, Notice, Pill, Select, Textarea,
  useToast, Loading, Empty,
} from '../components/ui'
import { useApi } from '../hooks'
import type { Report, ExpenseLine, Receipt, PaymentOrder, LedgerEntry } from '../types'

export default function ReportDetailPage() {
  const { id } = useParams()
  const reportId = Number(id)
  const { user } = useAuth()
  const toast = useToast()
  const role = user!.role
  const isFinance = role === 'finance' || role === 'admin'
  const isCashier = role === 'cashier' || role === 'admin'

  const { data, loading, reload } = useApi(() => api.get<{ report: Report }>(`/api/reports/${reportId}`), [reportId])
  const ledger = useApi(() => api.get<{ entries: LedgerEntry[] }>(`/api/ledger/entries?limit=1000`), [reportId])
  const receiptsApi = useApi(() => api.get<{ receipts: Receipt[] }>('/api/receipts'), [])

  const [lineForm, setLineForm] = useState<{ mode: 'add' | 'edit'; line?: ExpenseLine } | null>(null)
  const [supplement, setSupplement] = useState<ExpenseLine | null>(null)
  const [verify, setVerify] = useState<ExpenseLine | null>(null)
  const [returnLine, setReturnLine] = useState<ExpenseLine | null>(null)
  const [deny, setDeny] = useState<ExpenseLine | null>(null)
  const [rejectLine, setRejectLine] = useState<ExpenseLine | null>(null)
  const [repay, setRepay] = useState<{ target: 'settlement' | 'adjustment'; id: number; amount: number; label: string } | null>(null)
  const [executePay, setExecutePay] = useState<PaymentOrder | null>(null)
  const [busyAction, setBusyAction] = useState(false)

  const r = data?.report
  const receipts = receiptsApi.data?.receipts ?? []

  async function run(fn: () => Promise<any>, ok: string) {
    setBusyAction(true)
    try {
      await fn()
      toast.push({ type: 'success', text: ok })
      await reload()
    } catch (e) {
      toast.push({ type: 'error', text: (e as Error).message })
    } finally {
      setBusyAction(false)
    }
  }

  const relatedEntries = useMemo(() => {
    if (!r || !ledger.data) return []
    const refIds = new Set<number>()
    r.lines.forEach((l) => refIds.add(l.id))
    if (r.settlement) refIds.add(r.settlement.id)
    r.payments.forEach((p) => refIds.add(p.id))
    r.adjustments.forEach((a) => refIds.add(a.id))
    return ledger.data.entries.filter((e) => e.ref_id != null && refIds.has(e.ref_id))
  }, [r, ledger.data])

  if (loading || !r) return <Loading />

  const isOwner = r.employee_id === user!.id
  const canEditLines = isOwner && r.status === 'draft'
  const stl = r.settlement
  const repaymentPaid = r.payments.filter((p) => p.kind === 'repayment' && p.status === 'succeeded').reduce((a, p) => a + p.amount_cents, 0)
  const repayDueRemaining = stl ? Math.max(0, stl.repayment_due_cents - repaymentPaid) : 0
  const hasInFlightRepay = r.payments.some((p) => (p.kind === 'repayment' || p.kind === 'recovery_repayment') && (p.status === 'pending' || p.status === 'unknown'))

  return (
    <div>
      {/* 头部 */}
      <Card>
        <div className="flex items-center gap-12 flex-wrap">
          <div className="grow">
            <div className="flex items-center gap-8 flex-wrap">
              <h2 style={{ fontSize: 19 }} className="mono">{r.code}</h2>
              <Pill status={r.status} />
              {r.reopen_count > 0 && <Pill status="red" text={`事后重开 ×${r.reopen_count}`} />}
            </div>
            <div className="small muted mt-8">
              {r.title} · 报销人 {r.employee?.name}（{r.employee?.department}） ·
              关联行程 <Link to="/trips">{r.trip?.code ?? r.trip_id}</Link> · 提交 {fmtDateTime(r.submitted_at)}
              {r.closed_at && <> · 关单 {fmtDateTime(r.closed_at)}</>}
            </div>
          </div>
          <div className="flex gap-8 flex-wrap">
            {canEditLines && <Btn onClick={() => setLineForm({ mode: 'add' })}>＋ 添加费用行</Btn>}
            {isOwner && r.status === 'draft' && r.lines.length > 0 && (
              <Btn variant="success" disabled={busyAction}
                onClick={() => run(async () => {
                  const declaration_text = '本人声明：本报销单全部票据、金额、公务/私人用途与付款依据均经本人逐票核实为真实、完整、与批准公务范围一致；助理代填内容仅为整理辅助，已由本人核实采用，本人承担真实性责任。'
                  await api.post(`/api/reports/${r.id}/submit`, { declaration_text })
                }, '已正式提交：真实性声明由本人作出，进入财务逐行核定')}>
                逐票核实后正式提交
              </Btn>
            )}
            {isFinance && r.status === 'verified' && !stl && (
              <Btn variant="primary" disabled={busyAction} onClick={() => run(() => api.post(`/api/finance/reports/${r.id}/settle`, {}), '净额结算已生成：按 E 抵 L 一次性轧差')}>
                生成净额结算
              </Btn>
            )}
            {isFinance && r.closure.can_close && r.status !== 'closed' && (
              <Btn variant="success" disabled={busyAction} onClick={() => run(() => api.post(`/api/finance/reports/${r.id}/close`, {}), '关单成功：费用、借款与现金均已结清')}>
                🔒 最终关单
              </Btn>
            )}
            {isFinance && r.status === 'closed' && !r.closure.can_close && (
              <Btn variant="warn" disabled={busyAction} onClick={() => run(() => api.post(`/api/finance/reports/${r.id}/close`, {}), '已重新关单')}>
                重新关单
              </Btn>
            )}
          </div>
        </div>
        {!r.closure.can_close && r.status !== 'draft' && (
          <div className="mt-12">
            {r.closure.blockers.map((b, i) => <Notice key={i} tone="blocked">⛔ 关单闸门：{b.message}</Notice>)}
          </div>
        )}
        {r.closure.can_close && r.status !== 'closed' && (
          <Notice tone="success">✅ 关单条件已满足：全部费用行终态、结算资金清结、追偿已清。</Notice>
        )}
      </Card>

      {/* 受托申报：逐票核实进度 + 本人声明 + 助理代填来源 */}
      {(r.delegations?.length || r.assistant_filled_seqs?.length || r.status === 'draft') && (
        <Card title="受托申报与逐票核实（助理代填≠本人声明）">
          {r.delegations && r.delegations.length > 0 && (
            <div className="small mb-12">
              本单受托授权：
              {r.delegations.map((d) => (
                <span key={d.id} className="inline-flex items-center gap-8" style={{ marginRight: 14 }}>
                  <b>{d.assistant_name}</b> <Pill status={d.status} />
                  <span className="muted">到期 {fmtDate(d.expires_at)}</span>
                </span>
              ))}
              <div className="muted">受托仅限草稿分类、公务范围关联与缺材料提问；真实性声明、经理批准、借款领取、收款账户修改均不在受托范围。</div>
            </div>
          )}
          {r.status === 'draft' && r.lines.length > 0 && (
            (() => {
              const verified = r.lines.filter((l) => l.employee_verified && !l.verification_stale).length
              const total = r.lines.length
              return (
                <div className="mb-12">
                  <div className="flex items-center gap-12">
                    <b>逐票核实进度：{verified}/{total}</b>
                    {verified === total
                      ? <Pill status="accepted" text="全部已本人核实" />
                      : <Pill status="orange" text="未全部核实，不能正式申报" />}
                  </div>
                  <div className="split-bar mt-8"><div className="b" style={{ width: `${(verified / total) * 100}%` }} /></div>
                  {r.assistant_filled_seqs && r.assistant_filled_seqs.length > 0 && (
                    <div className="small muted mt-8">其中第 {r.assistant_filled_seqs.join('、')} 行含助理代填，已逐票核实前不得视为本人同意。</div>
                  )}
                </div>
              )
            })()
          )}
          {r.truth_declaration && (
            <Notice tone="success">
              员工本人真实性声明（{fmtDateTime(r.truth_declaration.created_at)}）：{r.truth_declaration.declaration_text}
            </Notice>
          )}
        </Card>
      )}

      {/* 金额总览 */}
      <div className="stat-grid">
        <MiniKv label="票据实付合计（保留原票）" value={fmtMoney(r.totals.paid_total)} accent="blue" />
        <MiniKv label="员工申报公务部分" value={fmtMoney(r.totals.business_total)} accent="purple" />
        <MiniKv label="其中私人负担" value={fmtMoney(r.totals.private_total)} accent="orange" />
        <MiniKv label="财务认定可报 E" value={fmtMoney(r.totals.recognized_total)} accent="green" />
      </div>

      {/* 结算与资金 */}
      {stl && (
        <Card title={`净额结算单 ${stl.code}`} extra={<Pill status={stl.status} />}>
          <div className="grid grid-4 mb-12">
            <MiniKv label="核定合计 E" value={fmtMoney(stl.recognized_total_cents)} />
            <MiniKv label="已到账借款余额 L" value={fmtMoney(stl.loan_balance_cents)} />
            <MiniKv label="轧差抵扣 offset=min(E,L)" value={fmtMoney(stl.offset_cents)} accent="blue" />
            <MiniKv label="应付净额 E−L" value={fmtMoney(stl.net_payable_cents)} accent="green" />
          </div>
          {stl.repayment_due_cents > 0 && (
            <Notice tone="warn">
              费用合计小于借款：建立员工应还差额 <b>{fmtMoney(stl.repayment_due_cents)}</b>（L−E），系统不会发放负数付款。
              已到账还款 {fmtMoney(repaymentPaid)}；{repayDueRemaining > 0 ? <>剩余待还 <b>{fmtMoney(repayDueRemaining)}</b>。</> : '差额已还清。'}
            </Notice>
          )}
          <div className="table-wrap mt-12">
            <table className="tbl">
              <thead><tr><th>付款单号</th><th>方向/类型</th><th className="num">金额</th><th>状态</th><th>渠道/回执</th><th>账户</th><th>操作</th></tr></thead>
              <tbody>
                {r.payments.map((p) => <PaymentRow key={p.id} p={p} isCashier={isCashier}
                  onExecute={() => setExecutePay(p)} onQuery={() => run(() => api.post(`/api/cashier/payments/${p.id}/query`, {}), `渠道查询完成：${p.code}`)} />)}
              </tbody>
            </table>
          </div>
          {isOwner && repayDueRemaining > 0 && (
            <div className="mt-12 flex gap-8">
              <Btn variant="warn" disabled={hasInFlightRepay}
                title={hasInFlightRepay ? '已有在途还款，请查询原回执' : ''}
                onClick={() => setRepay({ target: 'settlement', id: stl.id, amount: repayDueRemaining, label: `应还差额 ${stl.code}` })}>
                💸 提交应还差额还款 {fmtMoney(repayDueRemaining)}
              </Btn>
              {hasInFlightRepay && <span className="small muted" style={{ alignSelf: 'center' }}>有还款在途/未知，请等待出纳查询原回执，不能重复发起</span>}
            </div>
          )}
        </Card>
      )}

      {/* 追偿调整 */}
      {r.adjustments.length > 0 && (
        <Card title="追偿调整（事后证据否认，不删除真实转账）">
          {r.adjustments.map((a) => (
            <div key={a.id} className="checkline" style={{ borderBottom: '1px dashed var(--border)', paddingBottom: 12, marginBottom: 12 }}>
              <span className="mark">⚖️</span>
              <div className="grow">
                <div><b className="mono">{a.code}</b> <Pill status={a.status} /> <b>{fmtMoney(a.amount_cents)}</b>（已追回 {fmtMoney(a.repaid_cents)}，剩余 {fmtMoney(a.outstanding_cents)}）</div>
                <div className="small muted mt-8">原因：{a.reason}</div>
                {a.evidence && <div className="small muted">证据：{a.evidence}</div>}
              </div>
              {isOwner && a.status !== 'repaid' && (
                <Btn size="sm" variant="danger" disabled={hasInFlightRepay}
                  onClick={() => setRepay({ target: 'adjustment', id: a.id, amount: a.outstanding_cents, label: `追偿 ${a.code}` })}>
                  偿还追偿款
                </Btn>
              )}
            </div>
          ))}
        </Card>
      )}

      {/* 费用行 */}
      <Card title={`费用行（${r.lines.length} 行 · 真实付款人 / 服务期间 / 公务私人范围 / 原票据身份）`}>
        {r.lines.length === 0 ? <Empty text="还没有费用行，请先添加（可载入结构化票据样例）" /> : (
          <div className="grid" style={{ gap: 12 }}>
            {r.lines.map((l) => (
              <LineCard key={l.id} line={l} r={r} role={role} isOwner={isOwner}
                onEdit={() => setLineForm({ mode: 'edit', line: l })}
                onDelete={async () => { if (confirm(`删除费用行 #${l.seq}？`)) await run(() => api.del(`/api/lines/${l.id}`), '费用行已删除') }}
                onSupplement={() => setSupplement(l)}
                onVerify={() => setVerify(l)}
                onReturn={() => setReturnLine(l)}
                onReject={() => setRejectLine(l)}
                onDeny={() => setDeny(l)}
                onLineVerify={async () => {
                  const note = prompt(`逐票核实 #${l.seq}：确认票、金额、公务用途与付款依据真实一致？可填写核实说明`)
                  if (note === null) return
                  await run(() => api.post(`/api/reports/${r.id}/lines/${l.id}/verify`, { note: note || '本人逐票核实：票/金额/用途/付款依据一致' }),
                    `第 ${l.seq} 行已由本人逐票核实`)
                }} />
            ))}
          </div>
        )}
      </Card>

      {/* 关联台账分录 */}
      <Card title="本单事实台账分录（从复式记录实时可查）" extra={<Link to="/ledger">全部台账 →</Link>}>
        {relatedEntries.length === 0 ? <Empty text="暂无资金/费用分录（核定后生成）" /> : (
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th>时间</th><th>账户</th><th>摘要</th><th className="num">借</th><th className="num">贷</th></tr></thead>
              <tbody>
                {relatedEntries.slice(0, 60).map((e) => (
                  <tr key={e.id}>
                    <td className="nowrap small">{fmtDateTime(e.occurred_at)}</td>
                    <td className="small ledger-account">{e.account_name ?? e.account}</td>
                    <td className="small">{e.memo}</td>
                    <td className="num amt-debit">{e.direction === 'debit' ? fmtMoney(e.amount_cents) : ''}</td>
                    <td className="num amt-credit">{e.direction === 'credit' ? fmtMoney(e.amount_cents) : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* 弹窗们 */}
      {lineForm && <LineFormModal reportId={r.id} receipts={receipts} existing={lineForm.line}
        onClose={() => setLineForm(null)} onSaved={() => { setLineForm(null); reload(); toast.push({ type: 'success', text: '费用行已保存' }) }} />}
      {supplement && <SupplementModal line={supplement} onClose={() => setSupplement(null)}
        onDone={async (evidence, file) => { await run(() => api.post(`/api/lines/${supplement.id}/supplement`, { evidence, file_name: file }), '补证材料已提交，原行/原票身份不变'); setSupplement(null) }} />}
      {verify && <VerifyModal line={verify} onClose={() => setVerify(null)}
        onDone={async (cents, note) => { await run(() => api.post(`/api/finance/lines/${verify.id}/approve`, { recognized_cents: cents, note }), `已认定可报 ${centsToYuan(cents)} 元`); setVerify(null) }} />}
      {returnLine && <ReasonModal title="退回补证" label="补正要求（缺少什么期间/凭证依据）" okText="确认退回" variant="warn"
        onClose={() => setReturnLine(null)}
        onDone={async (reason) => { await run(() => api.post(`/api/finance/lines/${returnLine.id}/return`, { reason }), '已退回员工补证'); setReturnLine(null) }} />}
      {rejectLine && <ReasonModal title="驳回费用行" label="驳回原因（该行不予报销，票据占用释放）" okText="确认驳回" variant="danger"
        onClose={() => setRejectLine(null)}
        onDone={async (reason) => { await run(() => api.post(`/api/finance/lines/${rejectLine.id}/reject`, { reason }), '费用行已驳回'); setRejectLine(null) }} />}
      {deny && <DenyModal line={deny} onClose={() => setDeny(null)}
        onDone={async (reason, evidence) => { await run(() => api.post(`/api/finance/lines/${deny.id}/deny`, { reason, evidence }), '已开具追偿调整并冲回费用（原转账保留）'); setDeny(null) }} />}
      {repay && <RepayModal target={repay} onClose={() => setRepay(null)}
        onDone={async (amount, ref, sim) => {
          await run(() => api.post('/api/repayments', repay.target === 'settlement'
            ? { settlement_id: repay.id, amount_cents: amount, receipt_ref: ref, sim_script: sim }
            : { adjustment_id: repay.id, amount_cents: amount, receipt_ref: ref, sim_script: sim }),
            '还款已提交（待出纳查询渠道到账，到账前不计清偿）')
          setRepay(null)
        }} />}
      {executePay && <ExecutePayModal pay={executePay} onClose={() => setExecutePay(null)}
        onDone={async (script) => { await run(() => api.post(`/api/cashier/payments/${executePay.id}/execute`, { sim_script: script }), '付款指令已执行'); setExecutePay(null) }} />}
    </div>
  )
}

function MiniKv({ label, value, accent }: { label: string; value: string; accent?: string }) {
  return (
    <div className="stat-card" style={{ boxShadow: 'none', margin: 0 }}>
      <div className="label">{label}</div>
      <div className={`value`} style={{ fontSize: 20, color: accent === 'blue' ? 'var(--primary)' : accent === 'green' ? 'var(--green)' : undefined }}>{value}</div>
    </div>
  )
}

function PaymentRow({ p, isCashier, onExecute, onQuery }: { p: PaymentOrder; isCashier: boolean; onExecute: () => void; onQuery: () => void }) {
  return (
    <tr>
      <td className="mono small">{p.code}<div className="muted">{p.kind}</div></td>
      <td>{p.direction === 'out' ? '公司付出' : '员工汇入'}<div className="small muted">{p.employee_name}</div></td>
      <td className="num"><b>{fmtMoney(p.amount_cents)}</b></td>
      <td><Pill status={p.status} />{p.status === 'unknown' && <div className="small muted">查询 {p.query_count} 次</div>}</td>
      <td className="small mono">{p.gateway_ref || p.receipt_ref || '—'}{p.fail_reason && <div className="pill pill-red" style={{ marginTop: 4 }}>{p.fail_reason}</div>}</td>
      <td className="small" style={{ maxWidth: 220 }}>{p.account_label}</td>
      <td className="nowrap">
        {isCashier && p.direction === 'out' && p.status === 'pending' && <Btn size="sm" variant="success" onClick={onExecute}>执行付款</Btn>}
        {isCashier && p.status === 'unknown' && <Btn size="sm" variant="warn" onClick={onQuery}>查询渠道</Btn>}
        {isCashier && p.direction === 'in' && p.status === 'pending' && <Btn size="sm" variant="primary" onClick={onQuery}>查询到账</Btn>}
        {p.status === 'succeeded' && <span className="small muted">{fmtDateTime(p.settled_at)}</span>}
      </td>
    </tr>
  )
}

function LineCard({ line: l, r, role, isOwner, onEdit, onDelete, onSupplement, onVerify, onReturn, onReject, onDeny, onLineVerify }: {
  line: ExpenseLine; r: Report; role: string; isOwner: boolean
  onEdit: () => void; onDelete: () => void; onSupplement: () => void; onVerify: () => void;
  onReturn: () => void; onReject: () => void; onDeny: () => void; onLineVerify: () => void
}) {
  const isFinance = role === 'finance' || role === 'admin'
  const splitPct = l.paid_cents > 0 ? Math.round((l.business_cents / l.paid_cents) * 100) : 100
  return (
    <div className="card" style={{ marginBottom: 0, boxShadow: 'none' }}>
      <div className="card-body">
        <div className="flex items-start gap-12 flex-wrap">
          <div style={{ fontSize: 26 }}>{l.receipt ? ({ hotel: '🏨', taxi: '🚕', train: '🚄', meal: '🍜' } as any)[l.receipt.kind] ?? '🧾' : '🧾'}</div>
          <div className="grow" style={{ minWidth: 280 }}>
            <div className="flex items-center gap-8 flex-wrap">
              <b>#{l.seq} {l.category} · {l.description}</b>
              <Pill status={l.status} />
              {l.return_count > 0 && <Pill status="orange" text={`补证 ×${l.return_count}`} />}
            </div>
            <div className="small muted mt-8">
              原票据 <span className="mono">{l.receipt?.receipt_no}</span>（{l.receipt?.issuer}）· 原票总额 <b>{fmtMoney(l.paid_cents)}</b>
              {l.receipt?.content_sha256 && <> · 指纹 <span className="mono">{l.receipt.content_sha256.slice(0, 10)}…</span></>}
            </div>
            <div className="small mt-8">
              真实付款人：<b>{PAYER_LABEL[l.payer_type]}</b>{l.payer_name ? `（${l.payer_name}）` : ''}
              {' · '}服务期间：{l.service_start ? `${fmtDate(l.service_start)} ~ ${fmtDate(l.service_end)}` : <span className="pill pill-orange">未登记</span>}
            </div>
            {l.period_basis && <div className="small mt-8">📎 期间依据：{l.period_basis}</div>}
            {l.payment_evidence && <div className="small mt-8">💳 付款依据：{l.payment_evidence}</div>}
            {l.assistant_filled && (
              <Notice tone="warn">该费用行最后由部门助理 <b>{l.last_edited_by_name}</b> 代填（来源 {l.last_edit_source}）。
                助理代填不等于本人已声明真实，必须由你逐票核实后才能正式申报。</Notice>
            )}
            {l.employee_verified ? (
              <Notice tone={l.verification_stale ? 'blocked' : 'success'}>
                {l.verification_stale
                  ? '核实后内容已变化，本次核实失效，必须重新逐票核实。'
                  : <>✅ 员工本人已于 {fmtDateTime(l.employee_verified_at)} 逐票核实：{l.employee_verify_note || '票/金额/用途/付款依据一致'}</>}
              </Notice>
            ) : (
              <Notice tone="warn">尚未逐票核实——即使没有技术冲突、即使金额相同，也须本人核实后才能正式申报。</Notice>
            )}
            {l.supplement_evidence && <Notice tone="success" >补证材料：{l.supplement_evidence}{l.supplement_file ? `（文件：${l.supplement_file}）` : ''}</Notice>}
            {l.supplement_request && <Notice tone="warn">补正要求：{l.supplement_request}</Notice>}
            {l.verify_note && <div className="small mt-8" style={{ background: 'var(--gray-soft)', padding: '8px 10px', borderRadius: 8 }}>
              财务核定意见（{l.verified_by_name ?? '财务'} · {fmtDateTime(l.verified_at)}）：{l.verify_note}
            </div>}
            {l.denied_reason && <Notice tone="blocked">事后否认：{l.denied_reason}（{fmtDateTime(l.denied_at)}）</Notice>}

            <div className="split-bar mt-12" title={`公务 ${splitPct}% / 私人 ${100 - splitPct}%`}>
              <div className="b" style={{ width: `${splitPct}%` }} />
              <div className="p" style={{ width: `${100 - splitPct}%` }} />
            </div>
            <div className="flex gap-12 small flex-wrap">
              <span>公务申报：<b className="amt-debit">{fmtMoney(l.business_cents)}</b></span>
              <span>私人负担：<b className="amt-credit">{fmtMoney(l.private_cents)}</b></span>
              <span>财务认定：<b style={{ color: 'var(--green)', fontSize: 15 }}>{l.recognized_cents !== null ? fmtMoney(l.recognized_cents) : '待核定'}</b></span>
            </div>
          </div>
          <div className="flex flex-col gap-8" style={{ minWidth: 132 }}>
            {isOwner && r.status === 'draft' && <>
              <Btn size="sm" variant="ghost" onClick={onEdit}>编辑行</Btn>
              <Btn size="sm" variant="danger" onClick={onDelete}>删除行</Btn>
              <Btn size="sm" variant={l.employee_verified && !l.verification_stale ? 'ghost' : 'success'}
                onClick={onLineVerify}>
                {l.employee_verified && !l.verification_stale ? '重新逐票核实' : '✓ 本人逐票核实'}
              </Btn>
            </>}
            {isOwner && l.status === 'returned' && <Btn size="sm" variant="warn" onClick={onSupplement}>补充材料</Btn>}
            {isFinance && l.status === 'submitted' && <>
              <Btn size="sm" variant="success" onClick={onVerify}>核定可报金额</Btn>
              <Btn size="sm" variant="warn" onClick={onReturn}>退回补证</Btn>
              <Btn size="sm" variant="danger" onClick={onReject}>驳回该行</Btn>
            </>}
            {isFinance && l.status === 'approved' && (r.status === 'settled' || r.status === 'closed' || r.status === 'settling') && (
              <Btn size="sm" variant="danger" onClick={onDeny}>后证据否认 / 开追偿</Btn>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- 费用行表单
function LineFormModal({ reportId, receipts, existing, onClose, onSaved }: {
  reportId: number; receipts: Receipt[]; existing?: ExpenseLine | null; onClose: () => void; onSaved: () => void
}) {
  const [receiptId, setReceiptId] = useState<number>(existing?.receipt_id ?? receipts.find((x) => !x.occupancy)?.id ?? receipts[0]?.id ?? 0)
  const [category, setCategory] = useState(existing?.category ?? '住宿费')
  const [desc, setDesc] = useState(existing?.description ?? '')
  const [payerType, setPayerType] = useState(existing?.payer_type ?? 'self')
  const [payerName, setPayerName] = useState(existing?.payer_name ?? '')
  const [paidYuan, setPaidYuan] = useState(existing ? centsToYuan(existing.paid_cents) : '')
  const [bizYuan, setBizYuan] = useState(existing ? centsToYuan(existing.business_cents) : '')
  const [privYuan, setPrivYuan] = useState(existing ? centsToYuan(existing.private_cents) : '0')
  const [ss, setSs] = useState(existing?.service_start ?? '')
  const [se, setSe] = useState(existing?.service_end ?? '')
  const [basis, setBasis] = useState(existing?.period_basis ?? '')
  const [evidence, setEvidence] = useState(existing?.payment_evidence ?? '')
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  const selectedReceipt = receipts.find((x) => x.id === receiptId)
  const paid = yuanToCents(paidYuan)
  const biz = yuanToCents(bizYuan)
  const priv = yuanToCents(privYuan)
  const splitOk = biz + priv === paid && paid > 0

  function pickReceipt(id: number) {
    setReceiptId(id)
    const rc = receipts.find((x) => x.id === id)
    if (!rc) return
    setPaidYuan(centsToYuan(rc.total_cents))
    setSs(rc.service_start ?? '')
    setSe(rc.service_end ?? '')
    setBasis(rc.period_evidence || '')
    // 结构化样例含逐晚 scope 提示时，自动拆分公务/私人
    const nights = rc.sample?.nights
    if (Array.isArray(nights) && nights.length > 0) {
      const bizC = nights.filter((n: any) => n.scope_hint !== 'private_extension').reduce((a: number, n: any) => a + Number(n.amount_cents ?? 0), 0)
      setBizYuan(centsToYuan(bizC || rc.total_cents))
      setPrivYuan(centsToYuan(rc.total_cents - (bizC || rc.total_cents)))
      setCategory(rc.kind === 'hotel' ? '住宿费' : KIND_LABEL[rc.kind] ?? '其他')
    } else {
      setBizYuan(centsToYuan(rc.total_cents)); setPrivYuan('0')
      setCategory(KIND_LABEL[rc.kind] ?? '其他')
    }
  }

  async function submit() {
    setErr(null)
    if (!receiptId) { setErr(new Error('请选择原票据')); return }
    if (!splitOk) { setErr(new Error(`公务 ${biz} 分 + 私人 ${priv} 分必须等于实付 ${paid} 分（元输入请核对）`)); return }
    if (payerType === 'third_party' && !payerName.trim()) { setErr(new Error('他人代付必须登记真实付款人姓名')); return }
    const payload = {
      receipt_id: receiptId, category, description: desc, payer_type: payerType, payer_name: payerName,
      paid_cents: paid, business_cents: biz, private_cents: priv,
      service_start: ss || null, service_end: se || null, period_basis: basis,
      payment_evidence: evidence,
    }
    setBusy(true)
    try {
      if (existing) await api.put(`/api/lines/${existing.id}`, payload)
      else await api.post(`/api/reports/${reportId}/lines`, payload)
      onSaved()
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }

  return (
    <Modal open onClose={onClose} title={existing ? `编辑费用行 #${existing.seq}` : '添加费用行'} wide>
      <Field label="原票据（一张票有效占用期内只能被一单认领）" required>
        <Select value={receiptId} onChange={(e) => pickReceipt(Number(e.target.value))}>
          {receipts.map((rc) => {
            const occOther = rc.occupancy && rc.occupancy.report_id !== reportId && !(existing && rc.id === existing.receipt_id)
            return <option key={rc.id} value={rc.id} disabled={!!occOther}>
              {rc.receipt_no} · {rc.issuer} · {fmtMoney(rc.total_cents)}{occOther ? `（已被 ${rc.occupancy!.report_code} 占用）` : ''}
            </option>
          })}
        </Select>
      </Field>
      {selectedReceipt?.occupancy && selectedReceipt.occupancy.report_id !== reportId && (
        <Notice tone="blocked">该票据已被 {selectedReceipt.occupancy.report_code} 有效占用，选择后提交也会被服务端拒绝。</Notice>
      )}
      <div className="form-row">
        <Field label="费用类别"><Input value={category} onChange={(e) => setCategory(e.target.value)} /></Field>
        <Field label="费用说明"><Input value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="如：西安住宿4晚（含私人延住1晚）" /></Field>
      </div>
      <div className="form-row-3">
        <Field label="真实付款人">
          <Select value={payerType} onChange={(e) => setPayerType(e.target.value as 'self' | 'company' | 'third_party')}>
            <option value="self">员工本人支付</option>
            <option value="company">公司直接支付</option>
            <option value="third_party">他人代付</option>
          </Select>
        </Field>
        <Field label="付款人姓名（代付时必填）">
          <Input value={payerName} onChange={(e) => setPayerName(e.target.value)} placeholder={payerType === 'third_party' ? '如：吴迪（同事）' : '本人姓名'} />
        </Field>
        <Field label="实付金额（元）" required><Input type="number" step="0.01" value={paidYuan} onChange={(e) => setPaidYuan(e.target.value)} /></Field>
      </div>
      <div className="form-row-3">
        <Field label="公务范围金额（元）" required><Input type="number" step="0.01" value={bizYuan} onChange={(e) => setBizYuan(e.target.value)} /></Field>
        <Field label="私人范围金额（元）"><Input type="number" step="0.01" value={privYuan} onChange={(e) => setPrivYuan(e.target.value)} /></Field>
        <Field label="拆分校验">
          <div className={`input`} style={{ borderColor: splitOk ? 'var(--green)' : 'var(--red)', color: splitOk ? 'var(--green)' : 'var(--red)', fontWeight: 700, alignContent: 'center' }}>
            {splitOk ? '✓ 等于实付' : `差 ${(paid - biz - priv) / 100} 元`}
          </div>
        </Field>
      </div>
      <div className="form-row">
        <Field label="服务开始"><Input type="date" value={ss} onChange={(e) => setSs(e.target.value)} /></Field>
        <Field label="服务结束"><Input type="date" value={se} onChange={(e) => setSe(e.target.value)} /></Field>
      </div>
      <Field label="服务期间依据（缺则可能被退回补证）">
        <Textarea value={basis} onChange={(e) => setBasis(e.target.value)} placeholder="如：酒店结账单逐晚明细 / 网约车行程单时间路线" />
      </Field>
      <Field label="付款依据（支付凭证/流水描述；受托助理仅见裁剪后内容，完整卡号服务端自动打码）">
        <Input value={evidence} onChange={(e) => setEvidence(e.target.value)} placeholder="如：微信支付凭证 WX-xxx 扣款记录 / 招行流水号" />
      </Field>
      {err ? <ErrorBox error={err} /> : null}
      <div className="flex justify-between mt-16">
        <Btn variant="ghost" onClick={onClose}>取消</Btn>
        <Btn onClick={submit} disabled={busy}>{busy ? '保存中…' : '保存费用行'}</Btn>
      </div>
    </Modal>
  )
}

// ---------------------------------------------------------------- 补证
function SupplementModal({ line, onClose, onDone }: { line: ExpenseLine; onClose: () => void; onDone: (evidence: string, file: string) => void }) {
  const [evidence, setEvidence] = useState('')
  const [file, setFile] = useState('')
  return (
    <Modal open onClose={onClose} title={`补充期间依据 · 费用行 #${line.seq}`}>
      <Notice tone="warn">原费用行与原票据身份保持不变（return_count 累计），不会新建票据绕过占用。</Notice>
      <div className="small mb-12"><b>财务退回要求：</b>{line.supplement_request}</div>
      <Field label="补证说明（行程单/支付时间/路线等）" required>
        <Textarea value={evidence} onChange={(e) => setEvidence(e.target.value)} placeholder="如：网约车行程单 DIDI-xxx，2026-11-13 08:12 机场→项目部" />
      </Field>
      <Field label="补证文件名（模拟上传，可空）"><Input value={file} onChange={(e) => setFile(e.target.value)} placeholder="如：网约车行程单.png" /></Field>
      <div className="flex justify-end gap-8 mt-16">
        <Btn variant="ghost" onClick={onClose}>取消</Btn>
        <Btn variant="warn" disabled={evidence.trim().length < 2} onClick={() => onDone(evidence, file)}>提交补证</Btn>
      </div>
    </Modal>
  )
}

// ---------------------------------------------------------------- 核定
function VerifyModal({ line, onClose, onDone }: { line: ExpenseLine; onClose: () => void; onDone: (cents: number, note: string) => void }) {
  const suggested = line.business_cents
  const [yuan, setYuan] = useState(centsToYuan(suggested))
  const [note, setNote] = useState('')
  const cents = yuanToCents(yuan)
  const invalid = cents < 0 || cents > line.paid_cents
  return (
    <Modal open onClose={onClose} title={`财务核定 · 费用行 #${line.seq}`}>
      <div className="small mb-12">
        原票实付 <b>{fmtMoney(line.paid_cents)}</b>；员工申报公务 {fmtMoney(line.business_cents)}、私人 {fmtMoney(line.private_cents)}。
        认定可报金额不得超过实付，<b>不能直接把上传总额当员工应收</b>。
      </div>
      <Field label="认定可报金额（元，整数分入账）" required>
        <Input type="number" step="0.01" value={yuan} onChange={(e) => setYuan(e.target.value)} />
      </Field>
      {invalid && <Notice tone="blocked">认定金额必须在 0 ~ {centsToYuan(line.paid_cents)} 元之间。</Notice>}
      <div className="flex gap-8 mb-12 flex-wrap">
        <Btn size="sm" variant="ghost" onClick={() => setYuan(centsToYuan(line.business_cents))}>按申报公务 {centsToYuan(line.business_cents)}</Btn>
        <Btn size="sm" variant="ghost" onClick={() => setYuan('0')}>不予报销 0</Btn>
      </div>
      <Field label="核定意见（留痕，会展示给员工）"><Textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder="如：按批准公务三晚认定 600；第四晚私人延住 200 自担" /></Field>
      <div className="flex justify-end gap-8 mt-16">
        <Btn variant="ghost" onClick={onClose}>取消</Btn>
        <Btn variant="success" disabled={invalid} onClick={() => onDone(cents, note || '财务核实认定')}>确认核定</Btn>
      </div>
    </Modal>
  )
}

// ---------------------------------------------------------------- 通用原因
function ReasonModal({ title, label, okText, variant, onClose, onDone }: {
  title: string; label: string; okText: string; variant?: 'warn' | 'danger'; onClose: () => void; onDone: (reason: string) => void
}) {
  const [reason, setReason] = useState('')
  return (
    <Modal open onClose={onClose} title={title}>
      <Field label={label} required><Textarea value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      <div className="flex justify-end gap-8 mt-16">
        <Btn variant="ghost" onClick={onClose}>取消</Btn>
        <Btn variant={variant ?? 'primary'} disabled={reason.trim().length < 2} onClick={() => onDone(reason)}>{okText}</Btn>
      </div>
    </Modal>
  )
}

function DenyModal({ line, onClose, onDone }: { line: ExpenseLine; onClose: () => void; onDone: (reason: string, evidence: string) => void }) {
  const [reason, setReason] = useState('')
  const [evidence, setEvidence] = useState('')
  return (
    <Modal open onClose={onClose} title={`事后证据否认 · 费用行 #${line.seq}（认定 ${fmtMoney(line.recognized_cents)}）`}>
      <Notice tone="blocked">该费用已随结算支付。否认后将<b>开具追偿调整</b>冲回费用并确认追偿应收；原核定、结算与真实转账分录全部保留，不删除任何资金动作。</Notice>
      <Field label="否认原因（新证据）" required><Textarea value={reason} onChange={(e) => setReason(e.target.value)} placeholder="如：酒店协查回函证实期间未入住、账单流水不存在" /></Field>
      <Field label="证据描述（虚构编号/材料）"><Input value={evidence} onChange={(e) => setEvidence(e.target.value)} placeholder="如：虚构协查回函 HC-2026-1205-09" /></Field>
      <div className="flex justify-end gap-8 mt-16">
        <Btn variant="ghost" onClick={onClose}>取消</Btn>
        <Btn variant="danger" disabled={reason.trim().length < 2} onClick={() => onDone(reason, evidence)}>开具追偿调整</Btn>
      </div>
    </Modal>
  )
}

// ---------------------------------------------------------------- 还款
function RepayModal({ target, onClose, onDone }: {
  target: { target: string; id: number; amount: number; label: string }; onClose: () => void
  onDone: (cents: number, ref: string, sim: string) => void
}) {
  const [yuan, setYuan] = useState(centsToYuan(target.amount))
  const [ref, setRef] = useState(`BANK-RCPT-${Date.now().toString().slice(-8)}`)
  const [sim, setSim] = useState('normal')
  const cents = yuanToCents(yuan)
  return (
    <Modal open onClose={onClose} title={`员工还款 · ${target.label}`}>
      <Notice tone="info">还款为本地模拟：提交后状态为待查询；出纳在「出纳收付」查询渠道确认到账后才冲抵借款/追偿。<b>还款未到账不算清偿。</b></Notice>
      <Field label="还款金额（元，不得超过待还）" required><Input type="number" step="0.01" value={yuan} onChange={(e) => setYuan(e.target.value)} /></Field>
      <Field label="银行转账回执号（虚构）"><Input value={ref} onChange={(e) => setRef(e.target.value)} /></Field>
      <Field label="模拟渠道结果（演示用）">
        <Select value={sim} onChange={(e) => setSim(e.target.value)}>
          <option value="normal">正常：查询即到账</option>
          <option value="unknown_then_ok">回执丢失：首次查询未知，再次查询到账</option>
        </Select>
      </Field>
      <div className="flex justify-end gap-8 mt-16">
        <Btn variant="ghost" onClick={onClose}>取消</Btn>
        <Btn variant="warn" onClick={() => onDone(cents, ref, sim)}>提交还款</Btn>
      </div>
    </Modal>
  )
}

// ---------------------------------------------------------------- 出纳执行付款
function ExecutePayModal({ pay, onClose, onDone }: { pay: PaymentOrder; onClose: () => void; onDone: (script: string) => void }) {
  const [script, setScript] = useState('normal')
  return (
    <Modal open onClose={onClose} title={`出纳执行付款 · ${pay.code}`}>
      <dl className="kv-grid mb-12">
        <div className="kv"><dt>收款方</dt><dd>{pay.employee_name}</dd></div>
        <div className="kv"><dt>金额</dt><dd>{fmtMoney(pay.amount_cents)}</dd></div>
        <div className="kv" style={{ gridColumn: '1 / -1' }}><dt>收款账户（不可改）</dt><dd>{pay.account_label}</dd></div>
      </dl>
      <Field label="模拟支付渠道返回">
        <Select value={script} onChange={(e) => setScript(e.target.value)}>
          <option value="normal">正常成功（写入台账）</option>
          <option value="unknown_then_ok">渠道超时：结果未知，需后续查询原单</option>
          <option value="unknown_always">始终未知（演示卡住场景）</option>
          <option value="fail">失败（账户/余额模拟）</option>
        </Select>
      </Field>
      <Notice tone="info">未知状态下系统禁止再次执行或换号发起，只能对原付款单「查询渠道」。</Notice>
      <div className="flex justify-end gap-8 mt-16">
        <Btn variant="ghost" onClick={onClose}>取消</Btn>
        <Btn variant="success" onClick={() => onDone(script)}>确认执行</Btn>
      </div>
    </Modal>
  )
}
