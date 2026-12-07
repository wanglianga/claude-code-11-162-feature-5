import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, fmtMoney, centsToYuan, fmtDateTime } from '../api'
import { Btn, Card, ErrorBox, Field, Input, Modal, Notice, Pill, Tabs, Textarea, useToast, Loading, Empty } from '../components/ui'
import { useApi } from '../hooks'
import type { Loan, ExpenseLine, Report, Adjustment } from '../types'

interface Queue {
  loan_approvals: Loan[]
  line_reviews: ExpenseLine[]
  reports: Report[]
  settlements: any[]
  adjustments: Adjustment[]
}

export default function FinancePage() {
  const toast = useToast()
  const { data, loading, reload } = useApi(() => api.get<Queue>('/api/finance/queue'), [])
  const [tab, setTab] = useState('loans')
  const [loanAct, setLoanAct] = useState<{ loan: Loan; mode: 'approve' | 'reject' } | null>(null)
  const [lineAct, setLineAct] = useState<{ line: ExpenseLine; mode: 'approve' | 'return' | 'reject' } | null>(null)
  const [busy, setBusy] = useState(false)

  async function run(fn: () => Promise<any>, ok: string) {
    setBusy(true)
    try { await fn(); toast.push({ type: 'success', text: ok }); await reload() }
    catch (e) { toast.push({ type: 'error', text: (e as Error).message }) }
    finally { setBusy(false) }
  }

  const q = data
  if (loading || !q) return <Loading />

  return (
    <div>
      <div className="stat-grid">
        <StatCard label="借款待审批" value={q.loan_approvals.length} accent="blue" />
        <StatCard label="费用行待处理" value={q.line_reviews.length} accent="purple" />
        <StatCard label="结算/补证中单据" value={q.reports.filter((r) => ['submitted', 'needs_supplement', 'verified', 'settling'].includes(r.status)).length} accent="orange" />
        <StatCard label="未结追偿" value={q.adjustments.length} accent="red" />
      </div>

      <Card>
        <Tabs active={tab} onChange={setTab} tabs={[
          { key: 'loans', label: '借款审批', count: q.loan_approvals.length },
          { key: 'lines', label: '逐行核定', count: q.line_reviews.length },
          { key: 'settle', label: '结算与关单', count: q.reports.length },
          { key: 'adj', label: '追偿调整', count: q.adjustments.length },
        ]} />

        {tab === 'loans' && (
          q.loan_approvals.length === 0 ? <Empty text="没有待审批借款" /> : (
            <div className="table-wrap">
              <table className="tbl">
                <thead><tr><th>借款单</th><th>申请人</th><th>行程</th><th className="num">申请金额</th><th>用途/备注</th><th>提交时间</th><th>操作</th></tr></thead>
                <tbody>
                  {q.loan_approvals.map((l) => (
                    <tr key={l.id}>
                      <td className="mono">{l.code}</td>
                      <td>{l.employee?.name}</td>
                      <td className="small">{l.trip_code}</td>
                      <td className="num"><b>{fmtMoney(l.requested_cents)}</b></td>
                      <td className="small" style={{ maxWidth: 220 }}>{l.reason}</td>
                      <td className="nowrap small">{fmtDateTime(l.submitted_at)}</td>
                      <td className="nowrap">
                        <Btn size="sm" variant="success" disabled={busy} onClick={() => setLoanAct({ loan: l, mode: 'approve' })}>批准</Btn>
                        <Btn size="sm" variant="danger" disabled={busy} onClick={() => setLoanAct({ loan: l, mode: 'reject' })}>驳回</Btn>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        )}

        {tab === 'lines' && (
          q.line_reviews.length === 0 ? <Empty text="没有待核定/补证中的费用行" /> : (
            <div className="grid" style={{ gap: 12 }}>
              {q.line_reviews.map((l) => (
                <div key={l.id} className="card" style={{ boxShadow: 'none', marginBottom: 0 }}>
                  <div className="card-body">
                    <div className="flex items-start gap-12 flex-wrap">
                      <div className="grow" style={{ minWidth: 300 }}>
                        <div className="flex items-center gap-8 flex-wrap">
                          <b>报销单 #{l.report_id} · 行 #{l.seq} {l.category}</b>
                          <Pill status={l.status} text={l.status === 'returned' ? '补证后重新提交' : '待核定'} />
                        </div>
                        <div className="small muted mt-8">{l.description}</div>
                        <div className="small mt-8">
                          票据 <span className="mono">{l.receipt?.receipt_no}</span>（{l.receipt?.issuer}）· 实付 <b>{fmtMoney(l.paid_cents)}</b> ·
                          申报公务 {fmtMoney(l.business_cents)} / 私人 {fmtMoney(l.private_cents)} · 付款人：{l.payer_type === 'third_party' ? `代付（${l.payer_name}）` : '本人'}
                        </div>
                        {l.period_basis && <div className="small mt-8">期间依据：{l.period_basis}</div>}
                        {l.supplement_evidence && <Notice tone="success" style={{ margin: '8px 0 0' }}>补证：{l.supplement_evidence}</Notice>}
                        {l.supplement_request && <div className="small mt-8" style={{ color: 'var(--orange)' }}>上次退回：{l.supplement_request}</div>}
                      </div>
                      <div className="flex flex-col gap-8">
                        <Link to={`/reports/${l.report_id}`}><Btn size="sm" variant="ghost">打开报销单</Btn></Link>
                        <Btn size="sm" variant="success" disabled={busy} onClick={() => setLineAct({ line: l, mode: 'approve' })}>核定金额</Btn>
                        <Btn size="sm" variant="warn" disabled={busy} onClick={() => setLineAct({ line: l, mode: 'return' })}>退回补证</Btn>
                        <Btn size="sm" variant="danger" disabled={busy} onClick={() => setLineAct({ line: l, mode: 'reject' })}>驳回</Btn>
                      </div>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )
        )}

        {tab === 'settle' && (
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th>报销单</th><th>报销人</th><th>状态</th><th className="num">认定 E</th><th>结算</th><th>关单闸门</th><th>操作</th></tr></thead>
              <tbody>
                {q.reports.map((r) => (
                  <tr key={r.id}>
                    <td className="mono"><Link to={`/reports/${r.id}`}>{r.code}</Link><div className="small muted">{r.title}</div></td>
                    <td>{r.employee?.name}</td>
                    <td><Pill status={r.status} /></td>
                    <td className="num">{fmtMoney(r.totals?.recognized_total)}</td>
                    <td className="small">{r.settlement ? <Pill status={r.settlement.status} text={`${r.settlement.code} · 净${fmtMoney(r.settlement.net_payable_cents)}/应还${fmtMoney(r.settlement.repayment_due_cents)}`} /> : <span className="muted">未结算</span>}</td>
                    <td className="small">
                      {r.closure?.can_close ? <Pill status="green" text="可关单" /> : <span style={{ color: 'var(--red)' }}>{r.closure?.blockers[0]?.message ?? '—'}</span>}
                    </td>
                    <td className="nowrap">
                      {r.status === 'verified' && !r.settlement && <Btn size="sm" variant="primary" disabled={busy}
                        onClick={() => run(() => api.post(`/api/finance/reports/${r.id}/settle`, {}), `${r.code} 净额结算已生成`)}>结算</Btn>}
                      {r.closure?.can_close && r.status !== 'closed' && <Btn size="sm" variant="success" disabled={busy}
                        onClick={() => run(() => api.post(`/api/finance/reports/${r.id}/close`, {}), `${r.code} 关单完成`)}>关单</Btn>}
                      {r.status === 'closed' && <Link to={`/reports/${r.id}`}><Btn size="sm" variant="ghost">查看</Btn></Link>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {tab === 'adj' && (
          q.adjustments.length === 0 ? <Empty text="没有未结追偿" /> : (
            <div className="table-wrap">
              <table className="tbl">
                <thead><tr><th>追偿单</th><th>报销单</th><th>员工</th><th className="num">金额</th><th className="num">已追回</th><th>原因/证据</th><th>状态</th></tr></thead>
                <tbody>
                  {q.adjustments.map((a) => (
                    <tr key={a.id}>
                      <td className="mono">{a.code}</td>
                      <td><Link to={`/reports/${a.report_id}`}>#{a.report_id}</Link></td>
                      <td>{a.employee_id}</td>
                      <td className="num"><b>{fmtMoney(a.amount_cents)}</b></td>
                      <td className="num">{fmtMoney(a.repaid_cents)}</td>
                      <td className="small" style={{ maxWidth: 320 }}>{a.reason}{a.evidence ? <div className="muted">证据：{a.evidence}</div> : null}</td>
                      <td><Pill status={a.status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        )}
      </Card>

      {loanAct && <LoanActionModal act={loanAct} onClose={() => setLoanAct(null)} onSubmit={async (payload) => {
        if (loanAct.mode === 'approve') await run(() => api.post(`/api/finance/loans/${loanAct.loan.id}/approve`, payload), '借款已批准，出纳可执行放款')
        else await run(() => api.post(`/api/finance/loans/${loanAct.loan.id}/reject`, payload), '借款已驳回')
        setLoanAct(null)
      }} />}
      {lineAct && <LineActionModal act={lineAct} onClose={() => setLineAct(null)} onSubmit={async (payload) => {
        const { line, mode } = lineAct
        if (mode === 'approve') await run(() => api.post(`/api/finance/lines/${line.id}/approve`, payload), `已认定 ${centsToYuan(payload.recognized_cents)} 元`)
        else if (mode === 'return') await run(() => api.post(`/api/finance/lines/${line.id}/return`, payload), '已退回补证')
        else await run(() => api.post(`/api/finance/lines/${line.id}/reject`, payload), '已驳回')
        setLineAct(null)
      }} />}
    </div>
  )
}

function StatCard({ label, value, accent }: { label: string; value: number; accent: string }) {
  return (
    <div className={`stat-card accent-${accent}`}>
      <div className="label">{label}</div>
      <div className="value">{value}</div>
    </div>
  )
}

function LoanActionModal({ act, onClose, onSubmit }: {
  act: { loan: Loan; mode: 'approve' | 'reject' }; onClose: () => void
  onSubmit: (p: any) => Promise<void>
}) {
  const { loan, mode } = act
  const [yuan, setYuan] = useState(centsToYuan(loan.requested_cents))
  const [note, setNote] = useState('')
  const [reason, setReason] = useState('')
  const [err, setErr] = useState<unknown>(null)
  const cents = Math.round(Number(yuan || 0) * 100)
  async function submit() {
    setErr(null)
    try {
      if (mode === 'approve') {
        if (cents <= 0 || cents > loan.requested_cents) { setErr(new Error(`批准金额须在 1 ~ ${centsToYuan(loan.requested_cents)} 元之间`)); return }
        await onSubmit({ approved_cents: cents, note: note || '同意借款' })
      } else {
        if (reason.trim().length < 2) { setErr(new Error('请填写驳回原因')); return }
        await onSubmit({ reason })
      }
    } catch (e) { setErr(e) }
  }
  return (
    <Modal open onClose={onClose} title={mode === 'approve' ? `批准借款 ${loan.code}` : `驳回借款 ${loan.code}`}>
      <div className="small mb-12">申请人 {loan.employee?.name} 申请 <b>{fmtMoney(loan.requested_cents)}</b>；行程 {loan.trip_code} 已经理批准。</div>
      {mode === 'approve' ? (
        <>
          <Field label="批准金额（元，可核减，不超过申请额）" required><Input type="number" step="0.01" value={yuan} onChange={(e) => setYuan(e.target.value)} /></Field>
          <Field label="审批备注"><Textarea value={note} onChange={(e) => setNote(e.target.value)} /></Field>
          <Notice tone="info">批准后生成一笔「待出纳执行」的放款指令；批准≠到账。</Notice>
        </>
      ) : (
        <Field label="驳回原因" required><Textarea value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      )}
      <ErrorBox error={err} />
      <div className="flex justify-end gap-8 mt-16">
        <Btn variant="ghost" onClick={onClose}>取消</Btn>
        <Btn variant={mode === 'approve' ? 'success' : 'danger'} onClick={submit}>{mode === 'approve' ? '确认批准' : '确认驳回'}</Btn>
      </div>
    </Modal>
  )
}

function LineActionModal({ act, onClose, onSubmit }: {
  act: { line: ExpenseLine; mode: 'approve' | 'return' | 'reject' }; onClose: () => void
  onSubmit: (p: any) => Promise<void>
}) {
  const { line, mode } = act
  const [yuan, setYuan] = useState(centsToYuan(line.business_cents || line.paid_cents))
  const [note, setNote] = useState('')
  const [reason, setReason] = useState('')
  const [err, setErr] = useState<unknown>(null)
  const cents = Math.round(Number(yuan || 0) * 100)
  async function submit() {
    setErr(null)
    try {
      if (mode === 'approve') {
        if (cents < 0 || cents > line.paid_cents) { setErr(new Error(`认定金额须在 0 ~ ${centsToYuan(line.paid_cents)} 元之间`)); return }
        await onSubmit({ recognized_cents: cents, note: note || '财务核实认定' })
      } else {
        if (reason.trim().length < 2) { setErr(new Error('请填写原因/补正要求')); return }
        await onSubmit({ reason })
      }
    } catch (e) { setErr(e) }
  }
  const title = mode === 'approve' ? `核定可报金额 · 行 #${line.seq}` : mode === 'return' ? `退回补证 · 行 #${line.seq}` : `驳回 · 行 #${line.seq}`
  return (
    <Modal open onClose={onClose} title={title}>
      <div className="small mb-12">原票 {line.receipt?.receipt_no} 实付 <b>{fmtMoney(line.paid_cents)}</b>；申报公务 {fmtMoney(line.business_cents)} / 私人 {fmtMoney(line.private_cents)}。</div>
      {mode === 'approve' ? (
        <>
          <Field label="认定可报金额（元）" required><Input type="number" step="0.01" value={yuan} onChange={(e) => setYuan(e.target.value)} /></Field>
          <div className="flex gap-8 mb-12">
            <Btn size="sm" variant="ghost" onClick={() => setYuan(centsToYuan(line.business_cents))}>按申报公务 {centsToYuan(line.business_cents)}</Btn>
            <Btn size="sm" variant="ghost" onClick={() => setYuan('0')}>认 0</Btn>
          </div>
          <Field label="核定意见（员工可见）"><Textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder="如：批准三晚认 600，第四晚私人 200 自担" /></Field>
        </>
      ) : (
        <Field label={mode === 'return' ? '补正要求' : '驳回原因'} required>
          <Textarea value={reason} onChange={(e) => setReason(e.target.value)} placeholder={mode === 'return' ? '如：缺少服务期间依据，请补充行程单' : '如：票据与公务无关'} />
        </Field>
      )}
      <ErrorBox error={err} />
      <div className="flex justify-end gap-8 mt-16">
        <Btn variant="ghost" onClick={onClose}>取消</Btn>
        <Btn variant={mode === 'approve' ? 'success' : mode === 'return' ? 'warn' : 'danger'} onClick={submit}>确认</Btn>
      </div>
    </Modal>
  )
}
