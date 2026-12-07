import { useMemo, useState } from 'react'
import { useAuth } from '../auth'
import { api, fmtDate, fmtDateTime, ApiError } from '../api'
import { Btn, Card, ErrorBox, Field, Input, Modal, Notice, Pill, Tabs, Textarea, useToast, Loading, Empty } from '../components/ui'
import { useApi } from '../hooks'
import type { Trip } from '../types'

export default function TripsPage() {
  const { user } = useAuth()
  const toast = useToast()
  const isManager = user!.role === 'manager' || user!.role === 'admin'
  const isEmployee = user!.role === 'employee'

  const { data, loading, reload } = useApi(() => api.get<{ trips: Trip[] }>('/api/trips'), [])
  const [tab, setTab] = useState('all')
  const [createOpen, setCreateOpen] = useState(false)
  const [detail, setDetail] = useState<Trip | null>(null)

  const trips = data?.trips ?? []
  const filtered = useMemo(() => {
    if (tab === 'pending') return trips.filter((t) => t.status === 'submitted')
    if (tab === 'approved') return trips.filter((t) => t.status === 'approved' || t.status === 'completed')
    if (tab === 'rejected') return trips.filter((t) => t.status === 'rejected')
    return trips
  }, [trips, tab])

  async function act(fn: () => Promise<any>, ok: string) {
    try {
      await fn()
      toast.push({ type: 'success', text: ok })
      reload()
      if (detail) {
        const fresh = (await api.get<{ trip: Trip }>(`/api/trips/${detail.id}`)).trip
        setDetail(fresh)
      }
    } catch (e) {
      toast.push({ type: 'error', text: (e as Error).message })
    }
  }

  return (
    <div>
      <Card title="出差行程（公务目的 · 区间 · 地点 · 经理批准范围）"
        extra={isEmployee ? <Btn onClick={() => setCreateOpen(true)}>＋ 提交行程申请</Btn> : undefined}>
        <Tabs active={tab} onChange={setTab} tabs={[
          { key: 'all', label: '全部', count: trips.length },
          { key: 'pending', label: '待审批', count: trips.filter((t) => t.status === 'submitted').length },
          { key: 'approved', label: '已批准/完成', count: trips.filter((t) => ['approved', 'completed'].includes(t.status)).length },
          { key: 'rejected', label: '已驳回', count: trips.filter((t) => t.status === 'rejected').length },
        ]} />
        {loading ? <Loading /> : filtered.length === 0 ? <Empty text="没有符合条件的行程" /> : (
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr>
                <th>行程单号</th><th>申请人</th><th>公务目的 / 地点</th><th>区间</th><th>状态</th><th>审批人</th><th></th>
              </tr></thead>
              <tbody>
                {filtered.map((t) => (
                  <tr key={t.id} className="clickable" onClick={() => setDetail(t)}>
                    <td className="mono">{t.code}</td>
                    <td>{t.employee?.name ?? t.employee_id}<div className="small muted">{t.employee?.department}</div></td>
                    <td>
                      <div style={{ maxWidth: 320 }}><b>{t.purpose}</b></div>
                      <div className="small muted">📍 {t.destinations.join('、')}</div>
                    </td>
                    <td className="nowrap small">{fmtDate(t.start_date)}<br />~ {fmtDate(t.end_date)}</td>
                    <td><Pill status={t.status} /></td>
                    <td className="small">{t.approved_by_name ?? '—'}</td>
                    <td><Btn size="sm" variant="ghost">查看</Btn></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {createOpen && <CreateTripModal onClose={() => setCreateOpen(false)} onCreated={() => { setCreateOpen(false); reload(); toast.push({ type: 'success', text: '行程已提交，等待直属经理批准' }) }} />}
      {detail && <TripDetailModal trip={detail} onClose={() => setDetail(null)} onAct={act} isManager={isManager} myId={user!.id} />}
    </div>
  )
}

function CreateTripModal({ onClose, onCreated }: { onClose: () => void; onCreated: () => void }) {
  const [purpose, setPurpose] = useState('')
  const [dests, setDests] = useState('')
  const [start, setStart] = useState('2026-12-20')
  const [end, setEnd] = useState('2026-12-22')
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  async function submit() {
    setErr(null)
    if (purpose.trim().length < 2) { setErr(new ApiError(400, { error: { code: 'validation', message: '请填写公务目的（至少 2 字）' } })); return }
    setBusy(true)
    try {
      await api.post('/api/trips', {
        purpose, destinations: dests.split(/[,，、]/).map((s) => s.trim()).filter(Boolean),
        start_date: start, end_date: end, submit: true,
      })
      onCreated()
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }

  return (
    <Modal open onClose={onClose} title="提交出差行程申请" wide>
      <Notice tone="info">流程：员工提交公务目的、区间与地点 → <b>直属经理批准范围</b> → 财务才可审批借款。</Notice>
      <Field label="公务目的" required>
        <Textarea value={purpose} onChange={(e) => setPurpose(e.target.value)} placeholder="如：城东厂房项目主体结构验收与现场协调" />
      </Field>
      <Field label="出差地点（多个用逗号分隔）" required>
        <Input value={dests} onChange={(e) => setDests(e.target.value)} placeholder="如：陕西省西安市, 西安经济技术开发区" />
      </Field>
      <div className="form-row">
        <Field label="开始日期" required><Input type="date" value={start} onChange={(e) => setStart(e.target.value)} /></Field>
        <Field label="结束日期" required><Input type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></Field>
      </div>
      {err ? <ErrorBox error={err} /> : null}
      <div className="flex justify-between mt-16">
        <Btn variant="ghost" onClick={onClose}>取消</Btn>
        <Btn onClick={submit} disabled={busy}>{busy ? '提交中…' : '提交行程'}</Btn>
      </div>
    </Modal>
  )
}

function TripDetailModal({ trip, onClose, onAct, isManager, myId }: {
  trip: Trip; onClose: () => void;
  onAct: (fn: () => Promise<any>, ok: string) => void
  isManager: boolean; myId: number
}) {
  const [scopeNote, setScopeNote] = useState(trip.scope_note || '')
  const [city, setCity] = useState((trip.approved_scope?.city as string) ?? trip.destinations[0] ?? '')
  const [nights, setNights] = useState<string>(String(trip.approved_scope?.hotel_business_nights ?? ''))
  const [rejectReason, setRejectReason] = useState('')
  const [mode, setMode] = useState<'view' | 'approve' | 'reject'>('view')
  const isOwn = trip.employee_id === myId
  const canApprove = isManager && trip.status === 'submitted' && !isOwn

  return (
    <Modal open onClose={onClose} title={`行程详情 · ${trip.code}`} wide>
      <div className="flex items-center gap-8 mb-12 flex-wrap">
        <Pill status={trip.status} />
        <span className="small muted">申请人：{trip.employee?.name}（{trip.employee?.department}）</span>
        <span className="small muted">提交于 {fmtDateTime(trip.submitted_at)}</span>
      </div>

      <dl className="kv-grid">
        <div className="kv"><dt>公务目的</dt><dd style={{ maxWidth: 420 }}>{trip.purpose}</dd></div>
        <div className="kv"><dt>出差地点</dt><dd>{trip.destinations.join('、')}</dd></div>
        <div className="kv"><dt>出差区间</dt><dd>{fmtDate(trip.start_date)} ~ {fmtDate(trip.end_date)}</dd></div>
        <div className="kv"><dt>提交时直属经理</dt><dd>{trip.employee?.manager_id ? '（见组织架构）' : '—'}</dd></div>
        <div className="kv"><dt>批准人</dt><dd>{trip.approved_by_name ?? '—'}</dd></div>
        <div className="kv"><dt>批准时间</dt><dd>{fmtDateTime(trip.approved_at)}</dd></div>
      </dl>

      {trip.scope_note && (
        <Card title="经理批准的公务范围" className="mt-12" >
          <div style={{ whiteSpace: 'pre-wrap' }}>{trip.scope_note}</div>
          {Object.keys(trip.approved_scope || {}).length > 0 && (
            <div className="small muted mt-8 mono">approved_scope = {JSON.stringify(trip.approved_scope)}</div>
          )}
          {trip.approve_note && <div className="small mt-8">审批备注：{trip.approve_note}</div>}
        </Card>
      )}
      {trip.reject_reason && <Notice tone="blocked">驳回原因：{trip.reject_reason}</Notice>}

      {trip.status === 'submitted' && isOwn && isManager && (
        <Notice tone="blocked">⚠️ 这是你本人提交的行程。职责分离要求：经理不能批准本人的行程/费用，该单应由上级（管理员）审批；接口同样会拒绝。</Notice>
      )}
      {trip.status === 'submitted' && !isManager && (
        <Notice tone="info">行程已提交，等待直属经理批准范围。批准后你才能申请借款与创建报销单。</Notice>
      )}

      {canApprove && mode === 'view' && (
        <div className="flex gap-8 mt-16">
          <Btn variant="success" onClick={() => setMode('approve')}>✓ 批准范围</Btn>
          <Btn variant="danger" onClick={() => setMode('reject')}>✕ 驳回</Btn>
        </div>
      )}

      {canApprove && mode === 'approve' && (
        <div className="mt-16">
          <Field label="批准范围说明（公务区间/可报销晚数/私人延住界定）" required>
            <Textarea value={scopeNote} onChange={(e) => setScopeNote(e.target.value)}
              placeholder="如：批准 12/20-12/22 城东出差；旅店限公务 2 晚；超出晚数或私人延住自担。" />
          </Field>
          <div className="form-row">
            <Field label="批准城市"><Input value={city} onChange={(e) => setCity(e.target.value)} /></Field>
            <Field label="允许公务住宿晚数（可空）"><Input type="number" value={nights} onChange={(e) => setNights(e.target.value)} /></Field>
          </div>
          <div className="flex gap-8">
            <Btn variant="ghost" onClick={() => setMode('view')}>返回</Btn>
            <Btn variant="success" onClick={() => onAct(async () => api.post(`/api/trips/${trip.id}/approve`, {
              scope_note: scopeNote || '同意出差，按申请范围执行。',
              approved_scope: { city, ...(nights ? { hotel_business_nights: Number(nights) } : {}) },
              note: '经理审批',
            }), '行程范围已批准，财务现在可以审批该行程的借款')}>确认批准</Btn>
          </div>
        </div>
      )}

      {canApprove && mode === 'reject' && (
        <div className="mt-16">
          <Field label="驳回原因" required>
            <Textarea value={rejectReason} onChange={(e) => setRejectReason(e.target.value)} placeholder="请说明需要修改的内容" />
          </Field>
          <div className="flex gap-8">
            <Btn variant="ghost" onClick={() => setMode('view')}>返回</Btn>
            <Btn variant="danger" disabled={rejectReason.trim().length < 2}
              onClick={() => onAct(async () => api.post(`/api/trips/${trip.id}/reject`, { reason: rejectReason }), '行程已驳回')}>
              确认驳回
            </Btn>
          </div>
        </div>
      )}

      <div className="flex justify-end mt-16"><Btn variant="ghost" onClick={onClose}>关闭</Btn></div>
    </Modal>
  )
}
