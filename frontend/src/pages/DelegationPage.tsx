import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, centsToYuan, fmtDateTime, fmtDate, fmtMoney, PAYER_LABEL, ApiError } from '../api'
import {
  Btn, Card, Empty, ErrorBox, Field, Input, Loading, Modal, Notice, Pill, Select, Textarea, useToast,
} from '../components/ui'
import { useApi } from '../hooks'
import type {
  AssistantBrief, Delegation, Report, Receipt, AssistantSuggestion, CollaborationView,
} from '../types'

const RECEIPT_FIELDS: [string, string][] = [
  ['receipt_no', '票据号码'], ['issuer', '开票方'], ['kind', '票据种类'], ['title', '票据标题'],
  ['total_cents', '票面总额'], ['service_dates', '服务期间'], ['period_evidence', '期间依据'],
  ['file_name', '文件名'], ['sample', '结构化票面明细'],
]
const LINE_FIELDS: [string, string][] = [
  ['category', '公务分类'], ['description', '用途说明'], ['business_cents', '公务金额（不含私人拆分）'],
  ['payer_type', '付款人类型'], ['payer_name', '付款人姓名'], ['service_dates', '服务期间'],
  ['period_basis', '期间依据'], ['payment_evidence', '付款依据（卡号自动裁剪）'],
]

export default function DelegationPage() {
  const toast = useToast()
  const delegationsApi = useApi(() => api.get<{ delegations: Delegation[] }>('/api/delegations'), [])
  const reportsApi = useApi(() => api.get<{ reports: Report[] }>('/api/reports'), [])
  const receiptsApi = useApi(() => api.get<{ receipts: Receipt[] }>('/api/receipts'), [])
  const assistantsApi = useApi(() => api.get<{ assistants: AssistantBrief[] }>('/api/assistants'), [])
  const [createOpen, setCreateOpen] = useState(false)
  const [traceReport, setTraceReport] = useState<number | null>(null)

  if (delegationsApi.loading || reportsApi.loading) return <Loading />
  const delegations = delegationsApi.data?.delegations ?? []
  const draftReports = (reportsApi.data?.reports ?? []).filter((r) => r.status === 'draft')
  const pendingCount = delegations.reduce((s, d) => s + (d.pending_count ?? 0), 0)

  return (
    <div>
      <div className="doc-banner">
        <div style={{ fontSize: 32 }}>🛡️</div>
        <div className="grow">
          <h2>受托申报：限定单据的助理代整理（建议制）</h2>
          <p>
            你为<b>本人的一份报销单</b>指定助理、票据集合、可见字段与到期日。助理只能做草稿分类、公务范围关联与缺材料提问，
            <b>不能作真实性声明、经理批准、领取借款或修改收款账户</b>。助理提交独立建议，你始终可以编辑本人稿；
            同字段不同改动会<b>并列冲突</b>由你裁决，系统不会“最后保存者赢”。每条代填都须你逐票核实后才能正式申报。
          </p>
        </div>
        <Btn variant="warn" onClick={() => setCreateOpen(true)} disabled={draftReports.length === 0}>＋ 新建受托授权</Btn>
      </div>

      {draftReports.length === 0 && (
        <Notice tone="warn">当前没有草稿状态的报销单。受托授权只能针对本人草稿单创建；请先在「报销单」中创建草稿并登记票据。</Notice>
      )}

      <div className="stat-grid">
        <Stat label="我的受托授权" value={String(delegations.length)} sub="逐单授权，可随时撤权" />
        <Stat label="待我处理的建议/问题" value={String(pendingCount)} sub="未决票据不能进入正式申报" accent={pendingCount ? 'red' : 'green'} />
        <Stat label="有效授权" value={String(delegations.filter((d) => d.status === 'active').length)} sub="到期/撤权后停止取材料" accent="blue" />
        <Stat label="助理代填来源" value="全程留痕" sub="责任追查页可见每处真实操作者" accent="purple" />
      </div>

      {delegations.length === 0 && <Empty text="还没有受托授权。点击右上角「新建受托授权」把一份草稿报销单委托给部门助理。" />}

      <div className="grid" style={{ gap: 14 }}>
        {delegations.map((d) => (
          <DelegationCard key={d.id} d={d} reports={reportsApi.data?.reports ?? []}
            onChanged={delegationsApi.reload} onTrace={(rid) => setTraceReport(rid)} />
        ))}
      </div>

      {createOpen && (
        <CreateDelegationModal
          reports={draftReports} receipts={receiptsApi.data?.receipts ?? []}
          assistants={assistantsApi.data?.assistants ?? []}
          onClose={() => setCreateOpen(false)}
          onSaved={() => { setCreateOpen(false); delegationsApi.reload(); toast.push({ type: 'success', text: '受托授权已创建，助理现在只能看到授权范围内的裁剪材料' }) }} />
      )}
      {traceReport != null && (
        <TraceModal reportId={traceReport} onClose={() => setTraceReport(null)} />
      )}
    </div>
  )
}

function Stat({ label, value, sub, accent = 'blue' }: { label: string; value: string; sub?: string; accent?: string }) {
  return (
    <div className={`stat-card accent-${accent}`}>
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {sub && <div className="sub">{sub}</div>}
    </div>
  )
}

function DelegationCard({ d, reports, onChanged, onTrace }: {
  d: Delegation; reports: Report[]; onChanged: () => void; onTrace: (rid: number) => void
}) {
  const toast = useToast()
  const report = reports.find((r) => r.id === d.report_id)
  const [busy, setBusy] = useState(false)
  const suggestions = d.suggestions ?? []
  const pending = suggestions.filter((s) => s.status === 'pending')

  async function run(fn: () => Promise<any>, ok: string) {
    setBusy(true)
    try { await fn(); toast.push({ type: 'success', text: ok }); onChanged() }
    catch (e) { toast.push({ type: 'error', text: (e as Error).message }) }
    finally { setBusy(false) }
  }

  return (
    <Card>
      <div className="flex items-center gap-12 flex-wrap">
        <div className="grow">
          <div className="flex items-center gap-8 flex-wrap">
            <h3 style={{ fontSize: 15 }} className="mono">{d.code}</h3>
            <Pill status={d.status} />
            {pending.length > 0 && <Pill status="orange" text={`待处理 ${pending.length}`} />}
            {d.conflict_count ? <Pill status="red" text={`并列冲突 ${d.conflict_count}`} /> : null}
          </div>
          <div className="small muted mt-8">
            助理 <b>{d.assistant?.name}</b>（{d.assistant?.department}） · 报销单
            <Link to={`/reports/${d.report_id}`}> {report?.code ?? d.report_id}「{report?.title}」</Link> ·
            授权票据 {d.receipt_scope.length} 张 · 到期 {fmtDateTime(d.expires_at)}
          </div>
          {d.status === 'revoked' && <div className="small mt-8" style={{ color: 'var(--red)' }}>已撤权：{d.revoke_reason}（已有建议受限保留，待你明确处理）</div>}
          <div className="small muted mt-8">可见字段：{d.visible_fields.length} 项（私人消费行金额、完整卡号、其他单据内容不下发助理）</div>
        </div>
        <div className="flex gap-8 flex-wrap">
          <Btn size="sm" variant="ghost" onClick={() => onTrace(d.report_id)}>责任追查</Btn>
          {d.status === 'active' && (
            <Btn size="sm" variant="danger" disabled={busy}
              onClick={() => { if (confirm('撤权后助理立即不能再取材料或提交建议，已有建议会保留。确认撤权？'))
                run(() => api.post(`/api/delegations/${d.id}/revoke`, { reason: '员工主动撤权' }), '已撤权：助理新材料与新提交已停止') }}>
              撤权
            </Btn>
          )}
        </div>
      </div>

      {suggestions.length > 0 && (
        <div className="grid mt-12" style={{ gap: 10 }}>
          {suggestions.map((s) => <SuggestionRow key={s.id} s={s} d={d} onChanged={onChanged} />)}
        </div>
      )}
      {report && (
        <div className="mt-12 small">
          <Link to={`/reports/${d.report_id}`}>打开报销单逐票核实并正式提交 →</Link>
        </div>
      )}
    </Card>
  )
}

function SuggestionRow({ s, d, onChanged }: { s: AssistantSuggestion; d: Delegation; onChanged: () => void }) {
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const [answer, setAnswer] = useState('')
  const isQuestion = s.kind === 'question'
  const pending = s.status === 'pending'
  async function decide(action: 'accept' | 'reject') {
    const note = action === 'reject' ? (prompt('请填写拒绝/不采纳理由（会留痕给助理）') ?? '') : (prompt('采纳确认：请填写本人核实说明') ?? '本人核实后采纳')
    if (action === 'reject' && !note) return
    setBusy(true)
    try {
      await api.post(`/api/suggestions/${s.id}/decide`, { action, note })
      toast.push({ type: 'success', text: action === 'accept' ? '已采纳并写入员工稿（该行仍需你逐票核实）' : '已拒绝该建议' })
      onChanged()
    } catch (e) { toast.push({ type: 'error', text: (e as Error).message }) }
    finally { setBusy(false) }
  }
  async function sendAnswer() {
    if (!answer.trim()) return
    setBusy(true)
    try {
      await api.post(`/api/suggestions/${s.id}/answer`, { answer })
      toast.push({ type: 'success', text: '答复已发送给助理' }); setAnswer(''); onChanged()
    } catch (e) { toast.push({ type: 'error', text: (e as Error).message }) }
    finally { setBusy(false) }
  }

  return (
    <div className="card" style={{ boxShadow: 'none', marginBottom: 0, borderColor: s.conflict_state === 'conflict' && pending ? 'var(--red)' : 'var(--border)' }}>
      <div className="card-body" style={{ padding: 12 }}>
        <div className="flex items-center gap-8 flex-wrap">
          <b className="mono small">{isQuestion ? '❓ 缺材料问题' : '📝 代整理建议'} #{s.id}</b>
          <span className="mono small muted">{s.receipt_no}</span>
          <Pill status={s.status} />
          {pending && <Pill status={s.conflict_state} text={s.conflict_state === 'conflict' ? '员工稿已变：并列冲突，待你裁决' : '员工稿未变：可直接采用'} />}
          <span className="small muted grow" style={{ textAlign: 'right' }}>{s.created_by_name} · {fmtDateTime(s.created_at)}</span>
        </div>

        {isQuestion ? (
          <div className="small mt-8">
            <div>助理问：{s.payload.question}</div>
            {s.payload.answer && <div className="mt-8" style={{ color: 'var(--green)' }}>你的答复：{s.payload.answer}</div>}
            {pending && (
              <div className="flex gap-8 mt-8">
                <Input placeholder="输入答复（如：迷你吧已自行现金支付，附付款记录）" value={answer} onChange={(e) => setAnswer(e.target.value)} />
                <Btn size="sm" variant="warn" disabled={busy || !answer.trim()} onClick={sendAnswer}>答复</Btn>
              </div>
            )}
          </div>
        ) : (
          <div className="small mt-8">
            <div className="grid grid-2" style={{ gap: 8 }}>
              <div className="notice" style={{ margin: 0, background: 'var(--gray-soft)', borderColor: 'var(--border)', color: 'var(--text)' }}>
                <b>助理建议（{s.created_by_name}）</b>
                <div>{s.payload.category} · {s.payload.description}</div>
                <div>票面实付 <b>{fmtMoney(s.payload.paid_cents)}</b> · 公务 <b className="amt-debit">{fmtMoney(s.payload.business_cents)}</b></div>
                <div>付款人：{PAYER_LABEL[s.payload.payer_type ?? 'self']}{s.payload.payer_name ? `（${s.payload.payer_name}）` : ''}</div>
                {s.payload.period_basis && <div>期间依据：{s.payload.period_basis}</div>}
                {s.payload.payment_evidence && <div>付款依据：{s.payload.payment_evidence}</div>}
                {s.payload.note && <div className="muted">说明：{s.payload.note}</div>}
              </div>
              <div className="notice notice-info" style={{ margin: 0 }}>
                <b>建议所依据的你的原稿值（快照）</b>
                {s.base_snapshot ? (
                  <>
                    <div>原实付 <b>{fmtMoney(s.base_snapshot.paid_cents)}</b> · 原公务 <b>{fmtMoney(s.base_snapshot.business_cents)}</b></div>
                    <div>原分类：{s.base_snapshot.category} · {s.base_snapshot.description}</div>
                    <div>原付款依据：{s.base_snapshot.payment_evidence || '—'}</div>
                    <div className="muted mt-8">
                      {s.conflict_state === 'conflict'
                        ? '你的稿子在建议之后已变化：两个答案并列，请核实新证据后裁决，不会自动覆盖。'
                        : '你的稿子未变化且无依赖变化：可直接采用，其他票不受影响（不整包作废）。'}
                    </div>
                  </>
                ) : <div>建议时你尚未建费用行；采纳将以助理代填身份新建草稿行，仍需你逐票核实。</div>}
              </div>
            </div>
            {pending && (
              <div className="flex gap-8 mt-8">
                <Btn size="sm" variant="success" disabled={busy} onClick={() => decide('accept')}>核实后采纳（写入我的稿）</Btn>
                <Btn size="sm" variant="danger" disabled={busy} onClick={() => decide('reject')}>拒绝该解释/建议</Btn>
                <Link to={`/reports/${d.report_id}`}><Btn size="sm" variant="ghost">我自己改稿</Btn></Link>
              </div>
            )}
            {s.employee_decision_note && <div className="mt-8" style={{ color: 'var(--purple)' }}>你的裁决说明：{s.employee_decision_note}（{fmtDateTime(s.decided_at)}）</div>}
          </div>
        )}
      </div>
    </div>
  )
}

function CreateDelegationModal({ reports, receipts, assistants, onClose, onSaved }: {
  reports: Report[]; receipts: Receipt[]; assistants: AssistantBrief[]; onClose: () => void; onSaved: () => void
}) {
  const [reportId, setReportId] = useState(reports[0]?.id ?? 0)
  const [assistantId, setAssistantId] = useState(assistants[0]?.id ?? 0)
  const [reportReceiptIds, setReportReceiptIds] = useState<Set<number>>(new Set())
  const [chosen, setChosen] = useState<Set<number>>(new Set())
  const [fields, setFields] = useState<Set<string>>(
    new Set([...RECEIPT_FIELDS.map(([k]) => k), ...LINE_FIELDS.map(([k]) => k)]),
  )
  const today = new Date().toISOString().slice(0, 10)
  const [expiry, setExpiry] = useState(() => {
    const d = new Date(); d.setDate(d.getDate() + 3); return d.toISOString().slice(0, 10)
  })
  const [note, setNote] = useState('')
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  // 列表接口不含费用行，切换报销单时拉详情，预选该单已认领的票据
  useEffect(() => {
    let alive = true
    if (!reportId) { setReportReceiptIds(new Set()); setChosen(new Set()); return }
    api.get<{ report: Report }>(`/api/reports/${reportId}`).then((d) => {
      if (!alive) return
      const ids = new Set((d.report.lines ?? []).map((l) => l.receipt_id))
      setReportReceiptIds(ids)
      setChosen(ids)
    }).catch(() => undefined)
    return () => { alive = false }
  }, [reportId])

  function pickReport(id: number) {
    setReportId(id)
  }
  function toggle(set: Set<number | string>, v: number | string, setter: (s: Set<any>) => void) {
    const next = new Set(set); next.has(v) ? next.delete(v) : next.add(v); setter(next)
  }

  async function submit() {
    setErr(null)
    if (!assistantId) { setErr(new Error('请选择部门助理')); return }
    if (chosen.size === 0) { setErr(new Error('请至少勾选一张受托票据')); return }
    if (expiry <= today) { setErr(new Error('到期日必须晚于今天')); return }
    setBusy(true)
    try {
      await api.post('/api/delegations', {
        report_id: reportId, assistant_id: assistantId, receipt_ids: [...chosen].map(Number),
        visible_fields: [...fields], expires_at: expiry, note,
      })
      onSaved()
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }

  return (
    <Modal open onClose={onClose} title="新建受托授权（限定单据）" wide>
      <Notice tone="info">
        受托范围仅含：草稿分类、公务范围关联、提出缺材料问题。<b>不含</b>真实性声明、经理批准、借款领取、收款账户修改。
        服务端按勾选字段裁剪后才下发材料，私人消费行金额与完整卡号不会离开服务端。
      </Notice>
      <div className="form-row">
        <Field label="本人草稿报销单" required>
          <Select value={reportId} onChange={(e) => pickReport(Number(e.target.value))}>
            {reports.map((r) => <option key={r.id} value={r.id}>{r.code} · {r.title}（{r.lines?.length ?? 0} 行）</option>)}
          </Select>
        </Field>
        <Field label="受托助理" required>
          <Select value={assistantId} onChange={(e) => setAssistantId(Number(e.target.value))}>
            {assistants.length === 0 && <option value={0}>暂无在职助理</option>}
            {assistants.map((a) => <option key={a.id} value={a.id}>{a.name}（{a.department} / {a.username}）</option>)}
          </Select>
        </Field>
      </div>
      <Field label="受托票据集合（助理只能看到勾选的票）" required>
        <div className="notice" style={{ maxHeight: 180, overflow: 'auto' }}>
          {receipts.map((r) => (
            <label key={r.id} className="flex items-center gap-8" style={{ padding: '4px 0' }}>
              <input type="checkbox" checked={chosen.has(r.id)} onChange={() => toggle(chosen, r.id, setChosen)} />
              <span className="mono small">{r.receipt_no}</span>
              <span className="small muted">{r.issuer} · {r.title} · {fmtMoney(r.total_cents)}</span>
              {reportReceiptIds.has(r.id) && <Pill status="blue" text="已在本报销单" />}
            </label>
          ))}
        </div>
      </Field>
      <div className="form-row">
        <Field label="可见票面字段">
          <div className="notice" style={{ maxHeight: 150, overflow: 'auto' }}>
            {RECEIPT_FIELDS.map(([k, label]) => (
              <label key={k} className="flex items-center gap-8" style={{ padding: '3px 0' }}>
                <input type="checkbox" checked={fields.has(k)} onChange={() => toggle(fields, k, setFields)} />
                <span className="small">{label} <span className="muted mono">({k})</span></span>
              </label>
            ))}
          </div>
        </Field>
        <Field label="可见员工稿字段（私人拆分/核定信息始终隐藏）">
          <div className="notice" style={{ maxHeight: 150, overflow: 'auto' }}>
            {LINE_FIELDS.map(([k, label]) => (
              <label key={k} className="flex items-center gap-8" style={{ padding: '3px 0' }}>
                <input type="checkbox" checked={fields.has(k)} onChange={() => toggle(fields, k, setFields)} />
                <span className="small">{label} <span className="muted mono">({k})</span></span>
              </label>
            ))}
          </div>
        </Field>
      </div>
      <div className="form-row">
        <Field label="授权到期日" required><Input type="date" min={today} value={expiry} onChange={(e) => setExpiry(e.target.value)} /></Field>
        <Field label="备注（给助理的范围说明）"><Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="如：仅整理汉中两票，勿动其他单据" /></Field>
      </div>
      {err ? <ErrorBox error={err} /> : null}
      <div className="flex justify-between mt-16">
        <Btn variant="ghost" onClick={onClose}>取消</Btn>
        <Btn disabled={busy} onClick={submit}>{busy ? '创建中…' : '创建受托授权'}</Btn>
      </div>
    </Modal>
  )
}

function TraceModal({ reportId, onClose }: { reportId: number; onClose: () => void }) {
  const trace = useApi(() => api.get<CollaborationView>(`/api/reports/${reportId}/collaboration`), [reportId])
  if (trace.loading || !trace.data) return <Modal open onClose={onClose} title="责任追查"><Loading /></Modal>
  const v = trace.data
  const EVENT_LABEL: Record<string, string> = {
    'delegation.create': '创建委托', 'delegation.revoke': '员工撤权',
    'delegation.assistant_deactivated': '助理离职停用',
    'suggestion.create': '助理提交建议', 'suggestion.accept': '员工采纳建议',
    'suggestion.reject': '员工拒绝建议', 'question.ask': '助理提出缺材料问题',
    'question.answer': '员工答复问题', 'line.verify': '员工逐票核实',
    'verification.reset': '内容变更后核实失效',
  }
  return (
    <Modal open onClose={onClose} title={`责任追查 · 报销单 #${reportId}`} wide>
      <Notice tone="success">
        本页记录每一处内容的<b>真实操作者</b>、本人裁决项与核实/声明事实；助理代填不等于“本人已声明真实”。
      </Notice>
      <h4>协作事件时间线（实际等待与裁决均可追溯）</h4>
      <div className="timeline mt-12 mb-16">
        {v.events.map((e) => (
          <div key={e.id} className="tl-item">
            <div className="tl-title">{EVENT_LABEL[e.event_type] ?? e.event_type}
              <span className="small muted"> · {e.actor_name}（{e.actor_role}） · {fmtDateTime(e.created_at)}</span>
            </div>
            <div className="tl-detail mono small">{JSON.stringify(e.detail, null, 0)}</div>
          </div>
        ))}
        {v.events.length === 0 && <div className="small muted">暂无协作事件。</div>}
      </div>
      <h4>逐票核实记录</h4>
      <div className="table-wrap mt-8 mb-16">
        <table className="tbl">
          <thead><tr><th>费用行</th><th>状态</th><th>核实人</th><th>时间</th><th>说明</th></tr></thead>
          <tbody>
            {v.verifications.map((x) => (
              <tr key={x.id}>
                <td>#{x.line_id}</td><td><Pill status={x.status === 'verified' ? 'accepted' : 'revoked'} text={x.status === 'verified' ? '已核实' : '已失效待重核'} /></td>
                <td>{x.verified_by_name}</td><td className="nowrap small">{fmtDateTime(x.created_at)}</td><td className="small">{x.note}</td>
              </tr>
            ))}
            {v.verifications.length === 0 && <tr><td colSpan={5} className="muted small">尚未逐票核实。</td></tr>}
          </tbody>
        </table>
      </div>
      <h4>员工本人真实性声明</h4>
      {v.declarations.length === 0 ? <div className="small muted">尚未正式提交，无真实性声明。</div> : v.declarations.map((d) => (
        <div key={d.id} className="notice notice-success">
          <b>{fmtDateTime(d.created_at)}</b>
          <div>{d.declaration_text}</div>
          <div className="small muted mt-8">声明绑定 {d.line_fingerprints.length} 条费用行的票/金额/用途/付款依据指纹；之后修改相关内容需重新核实与声明。</div>
        </div>
      ))}
    </Modal>
  )
}

export { ApiError, fmtDate }
