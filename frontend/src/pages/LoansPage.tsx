import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../auth'
import { api, fmtMoney, fmtDateTime, centsToYuan } from '../api'
import { Btn, Card, ErrorBox, Field, Input, Modal, Notice, Pill, Select, useToast, Loading, Empty } from '../components/ui'
import { useApi } from '../hooks'
import type { Loan, Trip, Report } from '../types'

export default function LoansPage() {
  const { user } = useAuth()
  const toast = useToast()
  const isEmployee = user!.role === 'employee'
  const loansApi = useApi(() => api.get<{ loans: Loan[] }>('/api/loans'), [])
  const tripsApi = useApi(() => api.get<{ trips: Trip[] }>('/api/trips'), [])
  const reportsApi = useApi(() => api.get<{ reports: Report[] }>('/api/reports'), [])
  const [createOpen, setCreateOpen] = useState(false)
  const [detail, setDetail] = useState<Loan | null>(null)
  const [repayTarget, setRepayTarget] = useState<null | {
    target: 'settlement' | 'adjustment'; id: number; amount: number; label: string; reportId: number
  }>(null)

  const loans = loansApi.data?.loans ?? []
  const trips = tripsApi.data?.trips ?? []
  const reports = reportsApi.data?.reports ?? []

  const dueItems = useMemo(() => {
    if (!isEmployee) return []
    const items: { key: string; label: string; amount: number; target: 'settlement' | 'adjustment'; id: number; reportId: number; inFlight: boolean }[] = []
    for (const r of reports) {
      if (r.settlement && r.settlement.repayment_due_cents > 0) {
        const paid = r.payments.filter((p) => p.kind === 'repayment' && p.status === 'succeeded').reduce((a, p) => a + p.amount_cents, 0)
        const remaining = Math.max(0, r.settlement.repayment_due_cents - paid)
        const inFlight = r.payments.some((p) => p.kind === 'repayment' && (p.status === 'pending' || p.status === 'unknown'))
        if (remaining > 0) items.push({ key: `stl-${r.settlement.id}`, label: `应还差额 · ${r.code} / ${r.settlement.code}`, amount: remaining, target: 'settlement', id: r.settlement.id, reportId: r.id, inFlight })
      }
      for (const a of r.adjustments) {
        if (a.status !== 'repaid' && a.outstanding_cents > 0) {
          const inFlight = r.payments.some((p) => p.adjustment_id === a.id && (p.status === 'pending' || p.status === 'unknown'))
          items.push({ key: `adj-${a.id}`, label: `追偿款 · ${a.code}（${r.code}）`, amount: a.outstanding_cents, target: 'adjustment', id: a.id, reportId: r.id, inFlight })
        }
      }
    }
    return items
  }, [reports, isEmployee])

  const totalDue = dueItems.reduce((s, x) => s + x.amount, 0)
  const availableTrips = trips.filter((t) => t.status === 'approved' && !loans.some((l) => l.trip_id === t.id && !['rejected', 'cancelled'].includes(l.status)))

  return (
    <div>
      {isEmployee && (
        <Card title="💸 我的待还入口（应还差额 / 追偿）" extra={totalDue > 0 ? <Pill status="red" text={`待还合计 ${fmtMoney(totalDue)}`} /> : <Pill status="green" text="无待还" />}>
          {dueItems.length === 0 ? <Notice tone="success">所有应还差额与追偿均已到账结清。注意：员工提交还款不等于到账，需出纳查询渠道确认。</Notice> : (
            <div className="table-wrap">
              <table className="tbl">
                <thead><tr><th>待还事项</th><th className="num">金额</th><th>状态</th><th>操作</th></tr></thead>
                <tbody>
                  {dueItems.map((d) => (
                    <tr key={d.key}>
                      <td>{d.label}<div className="small muted">还款未到账前借款/追偿余额不消除</div></td>
                      <td className="num"><b>{fmtMoney(d.amount)}</b></td>
                      <td>{d.inFlight ? <Pill status="orange" text="还款在途/未知" /> : <Pill status="orange" text="待还款" />}</td>
                      <td>
                        {d.inFlight
                          ? <Link to={`/reports/${d.reportId}`}><Btn size="sm" variant="ghost">查看原回执/查询</Btn></Link>
                          : <Btn size="sm" variant="warn" onClick={() => setRepayTarget(d)}>提交还款</Btn>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      <Card title="借款单（批准 · 实际到账 · 尚未清偿 三态分离）"
        extra={isEmployee ? <Btn onClick={() => setCreateOpen(true)} disabled={availableTrips.length === 0}
          title={availableTrips.length === 0 ? '需要已批准行程且该行程无有效借款' : ''}>＋ 申请借款</Btn> : undefined}>
        <Notice tone="info">
          财务<b>批准</b>借款只生成付款指令；出纳模拟放款<b>成功</b>才算实际到账；<b>未清偿</b> = 已到账 − 真实已还 − 合规报销抵扣，由台账实时计算。
        </Notice>
        {loansApi.loading ? <Loading /> : loans.length === 0 ? <Empty text="暂无借款单" /> : (
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr>
                <th>借款单号</th><th>借款人</th><th>关联行程</th><th className="num">申请</th><th className="num">批准</th>
                <th className="num">已到账</th><th className="num">已抵扣</th><th className="num">已还</th><th className="num">未清偿</th><th>状态</th><th></th>
              </tr></thead>
              <tbody>
                {loans.map((l) => (
                  <tr key={l.id} className="clickable" onClick={() => setDetail(l)}>
                    <td className="mono">{l.code}</td>
                    <td>{l.employee?.name ?? l.employee_id}</td>
                    <td className="small">{l.trip_code ?? l.trip_id}</td>
                    <td className="num">{fmtMoney(l.requested_cents)}</td>
                    <td className="num">{l.approved_cents != null ? fmtMoney(l.approved_cents) : '—'}</td>
                    <td className="num amt-debit">{fmtMoney(l.disbursed_cents)}</td>
                    <td className="num">{fmtMoney(l.offset_cents)}</td>
                    <td className="num">{fmtMoney(l.repaid_cents)}</td>
                    <td className="num"><b style={{ color: l.outstanding_cents > 0 ? 'var(--red)' : 'var(--green)' }}>{fmtMoney(l.outstanding_cents)}</b></td>
                    <td><Pill status={l.status} /></td>
                    <td><Btn size="sm" variant="ghost">详情</Btn></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {createOpen && <CreateLoanModal trips={availableTrips} onClose={() => setCreateOpen(false)} onCreated={() => { setCreateOpen(false); loansApi.reload(); toast.push({ type: 'success', text: '借款申请已提交，等待财务审批（行程须已经理批准）' }) }} />}
      {detail && <LoanDetailModal loan={detail} onClose={() => setDetail(null)} />}
      {repayTarget && <RepayModal target={repayTarget} onClose={() => setRepayTarget(null)} onDone={async () => {
        await loansApi.reload(); reportsApi.reload()
        setRepayTarget(null)
        toast.push({ type: 'success', text: '还款已提交，请到「出纳收付」查询渠道确认到账' })
      }} />}
    </div>
  )
}

function CreateLoanModal({ trips, onClose, onCreated }: { trips: Trip[]; onClose: () => void; onCreated: () => void }) {
  const [tripId, setTripId] = useState<number>(trips[0]?.id ?? 0)
  const [yuan, setYuan] = useState('500')
  const [reason, setReason] = useState('差旅备用金')
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  async function submit() {
    const cents = Math.round(Number(yuan || 0) * 100)
    if (cents <= 0) { setErr(new Error('借款金额必须大于 0')); return }
    setBusy(true); setErr(null)
    try {
      await api.post('/api/loans', { trip_id: tripId, requested_cents: cents, reason })
      onCreated()
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }
  return (
    <Modal open onClose={onClose} title="申请差旅借款">
      {trips.length === 0 ? <Notice tone="warn">没有可借款的行程：行程需经理批准，且同一行程只能有一笔有效借款。</Notice> : (
        <Field label="关联已批准行程" required>
          <Select value={tripId} onChange={(e) => setTripId(Number(e.target.value))}>
            {trips.map((t) => <option key={t.id} value={t.id}>{t.code} · {t.purpose}（{t.start_date}~{t.end_date}）</option>)}
          </Select>
        </Field>
      )}
      <div className="form-row">
        <Field label="申请金额（元）" required><Input type="number" step="0.01" value={yuan} onChange={(e) => setYuan(e.target.value)} /></Field>
        <Field label="借款用途说明"><Input value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      </div>
      <ErrorBox error={err} />
      <div className="flex justify-end gap-8 mt-16">
        <Btn variant="ghost" onClick={onClose}>取消</Btn>
        <Btn onClick={submit} disabled={busy || trips.length === 0}>{busy ? '提交中…' : '提交借款申请'}</Btn>
      </div>
    </Modal>
  )
}

function LoanDetailModal({ loan, onClose }: { loan: Loan; onClose: () => void }) {
  return (
    <Modal open onClose={onClose} title={`借款详情 · ${loan.code}`} wide>
      <div className="flex items-center gap-8 mb-12 flex-wrap">
        <Pill status={loan.status} />
        <span className="small muted">借款人 {loan.employee?.name} · 行程 {loan.trip_code}</span>
      </div>
      <div className="chain-steps mb-16">
        <Chain label={`申请 ${centsToYuan(loan.requested_cents)}`} />
        <Arrow />
        <Chain label={loan.approved_cents != null ? `财务批准 ${centsToYuan(loan.approved_cents)}` : '待批准'} tone={loan.approved_cents != null ? 'green' : 'orange'} />
        <Arrow />
        <Chain label={`实际到账 ${centsToYuan(loan.disbursed_cents)}`} tone={loan.disbursed_cents > 0 ? 'green' : 'gray'} />
        <Arrow />
        <Chain label={`报销抵扣 ${centsToYuan(loan.offset_cents)}`} tone="blue" />
        <Arrow />
        <Chain label={`真实还款 ${centsToYuan(loan.repaid_cents)}`} tone={loan.repaid_cents > 0 ? 'green' : 'gray'} />
        <Arrow />
        <Chain label={`未清偿 ${centsToYuan(loan.outstanding_cents)}`} tone={loan.outstanding_cents > 0 ? 'red' : 'green'} />
      </div>
      <dl className="kv-grid">
        <div className="kv"><dt>申请时间</dt><dd>{fmtDateTime(loan.submitted_at)}</dd></div>
        <div className="kv"><dt>批准人/时间</dt><dd>{loan.approved_by_name ?? '—'} · {fmtDateTime(loan.approved_at)}</dd></div>
        {loan.approve_note && <div className="kv" style={{ gridColumn: '1 / -1' }}><dt>批准备注</dt><dd>{loan.approve_note}</dd></div>}
        {loan.reject_reason && <div className="kv" style={{ gridColumn: '1 / -1' }}><dt>驳回原因</dt><dd style={{ color: 'var(--red)' }}>{loan.reject_reason}</dd></div>}
      </dl>
      <Card title="关联收付款指令/流水" className="mt-12">
        {loan.payments.length === 0 ? <Empty text="暂无付款单" /> : (
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th>单号</th><th>类型</th><th className="num">金额</th><th>状态</th><th>渠道流水/回执</th><th>时间</th></tr></thead>
              <tbody>
                {loan.payments.map((p) => (
                  <tr key={p.id}>
                    <td className="mono small">{p.code}</td>
                    <td className="small">{p.kind}</td>
                    <td className="num">{fmtMoney(p.amount_cents)}</td>
                    <td><Pill status={p.status} /></td>
                    <td className="mono small">{p.gateway_ref || p.receipt_ref || '—'}{p.query_count ? `（查询${p.query_count}次）` : ''}</td>
                    <td className="nowrap small">{fmtDateTime(p.settled_at ?? p.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <div className="flex justify-end mt-16"><Btn variant="ghost" onClick={onClose}>关闭</Btn></div>
    </Modal>
  )
}

function Chain({ label, tone = 'gray' }: { label: string; tone?: string }) {
  const color = tone === 'green' ? 'var(--green)' : tone === 'red' ? 'var(--red)' : tone === 'orange' ? 'var(--orange)' : tone === 'blue' ? 'var(--primary)' : '#4b5563'
  return <span className="chain-node" style={{ color, borderColor: color, background: '#fff' }}>{label}</span>
}
function Arrow() { return <span className="chain-arrow">→</span> }

function RepayModal({ target, onClose, onDone }: {
  target: { target: string; id: number; amount: number; label: string }; onClose: () => void; onDone: (cents: number, ref: string, sim: string) => void
}) {
  const [yuan, setYuan] = useState(centsToYuan(target.amount))
  const [ref, setRef] = useState(`BANK-RCPT-${Date.now().toString().slice(-8)}`)
  const [sim, setSim] = useState('normal')
  const [err, setErr] = useState<unknown>(null)
  const cents = Math.round(Number(yuan || 0) * 100)
  async function submit() {
    if (cents <= 0 || cents > target.amount) { setErr(new Error(`还款金额须在 1 ~ ${centsToYuan(target.amount)} 元之间`)); return }
    try {
      await api.post('/api/repayments', target.target === 'settlement'
        ? { settlement_id: target.id, amount_cents: cents, receipt_ref: ref, sim_script: sim }
        : { adjustment_id: target.id, amount_cents: cents, receipt_ref: ref, sim_script: sim })
      onDone(cents, ref, sim)
    } catch (e) { setErr(e) }
  }
  return (
    <Modal open onClose={onClose} title={`提交还款 · ${target.label}`}>
      <Notice tone="info">本地收付款模拟：提交后需出纳查询渠道确认到账；未知时保留原单查询，不能换号多付。</Notice>
      <Field label="还款金额（元）" required><Input type="number" step="0.01" value={yuan} onChange={(e) => setYuan(e.target.value)} /></Field>
      <Field label="回执号（虚构）"><Input value={ref} onChange={(e) => setRef(e.target.value)} /></Field>
      <Field label="模拟渠道结果">
        <Select value={sim} onChange={(e) => setSim(e.target.value)}>
          <option value="normal">正常：查询即到账</option>
          <option value="unknown_then_ok">回执丢失：首次未知，再次查询到账</option>
        </Select>
      </Field>
      <ErrorBox error={err} />
      <div className="flex justify-end gap-8 mt-16">
        <Btn variant="ghost" onClick={onClose}>取消</Btn>
        <Btn variant="warn" onClick={submit}>提交还款</Btn>
      </div>
    </Modal>
  )
}
