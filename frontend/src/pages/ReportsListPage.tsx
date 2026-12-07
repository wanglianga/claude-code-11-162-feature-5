import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth'
import { api, fmtMoney, fmtDateTime } from '../api'
import { Btn, Card, ErrorBox, Field, Input, Modal, Notice, Pill, Select, useToast, Loading, Empty } from '../components/ui'
import { useApi } from '../hooks'
import type { Report, Trip } from '../types'

export default function ReportsListPage() {
  const { user } = useAuth()
  const toast = useToast()
  const nav = useNavigate()
  const isEmployee = user!.role === 'employee'
  const { data, loading, reload } = useApi(() => api.get<{ reports: Report[] }>('/api/reports'), [])
  const tripsApi = useApi(() => api.get<{ trips: Trip[] }>('/api/trips'), [])
  const [open, setOpen] = useState(false)

  const reports = data?.reports ?? []
  const usableTrips = (tripsApi.data?.trips ?? []).filter(
    (t) => t.status === 'approved' && !reports.some((r) => r.trip_id === t.id && r.status !== 'cancelled'),
  )

  return (
    <div>
      <Card title="报销单（一份行程一单，逐行登记费用）"
        extra={isEmployee ? <Btn onClick={() => setOpen(true)} disabled={usableTrips.length === 0}
          title={usableTrips.length === 0 ? '没有已批准且未建单的行程' : ''}>＋ 新建报销单</Btn> : undefined}>
        {!isEmployee && <Notice tone="info">这里展示你权限范围内的报销单；财务可在「财务复核」中核定与结算，出纳在「出纳收付」中处理资金。</Notice>}
        {loading ? <Loading /> : reports.length === 0 ? <Empty text="暂无报销单" /> : (
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr>
                <th>报销单号</th><th>报销人</th><th>关联行程</th><th>状态</th>
                <th className="num">实付合计</th><th className="num">认定可报</th><th>结算/关单</th><th>更新时间</th><th></th>
              </tr></thead>
              <tbody>
                {reports.map((r) => (
                  <tr key={r.id} className="clickable" onClick={() => nav(`/reports/${r.id}`)}>
                    <td className="mono"><Link to={`/reports/${r.id}`} onClick={(e) => e.stopPropagation()}>{r.code}</Link></td>
                    <td>{r.employee?.name ?? r.employee_id}</td>
                    <td className="small">{r.trip?.code ?? r.trip_id}<div className="muted">{r.title}</div></td>
                    <td><Pill status={r.status} /></td>
                    <td className="num">{fmtMoney(r.totals?.paid_total)}</td>
                    <td className="num"><b>{fmtMoney(r.totals?.recognized_total)}</b></td>
                    <td className="small">
                      {r.settlement ? <Pill status={r.settlement.status} text={r.settlement.status === 'completed' ? '结算完成' : '结算中'} /> : <span className="muted">未结算</span>}
                      {r.closure && (r.status === 'settled' ? (
                        r.closure.can_close ? <div className="mt-8"><Pill status="green" text="可关单" /></div>
                          : <div className="mt-8"><Pill status="orange" text="关单有阻塞" /></div>
                      ) : r.status === 'closed' ? <div className="mt-8"><Pill status="green" text="已关单" /></div> : null)}
                    </td>
                    <td className="nowrap small">{fmtDateTime(r.updated_at)}</td>
                    <td><Link to={`/reports/${r.id}`} onClick={(e) => e.stopPropagation()}><Btn size="sm" variant="ghost">打开</Btn></Link></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {open && <CreateReportModal trips={usableTrips} onClose={() => setOpen(false)} onCreated={() => {
        setOpen(false); reload(); toast.push({ type: 'success', text: '报销单已创建（草稿），请逐行添加费用' })
      }} />}
    </div>
  )
}

function CreateReportModal({ trips, onClose, onCreated }: { trips: Trip[]; onClose: () => void; onCreated: () => void }) {
  const nav = useNavigate()
  const [tripId, setTripId] = useState<number>(trips[0]?.id ?? 0)
  const [title, setTitle] = useState('')
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  async function submit() {
    if (!tripId) { setErr(new Error('请选择已批准的行程')); return }
    setBusy(true); setErr(null)
    try {
      const r = await api.post<{ report: Report }>('/api/reports', { trip_id: tripId, title })
      onCreated()
      nav(`/reports/${r.report.id}`)
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }

  return (
    <Modal open onClose={onClose} title="新建报销单（选择已批准行程）">
      {trips.length === 0 ? <Notice tone="warn">没有可建单的行程：需要行程已由经理批准，且该行程尚未存在报销单。</Notice> : (
        <Field label="关联行程" required>
          <Select value={tripId} onChange={(e) => setTripId(Number(e.target.value))}>
            {trips.map((t) => <option key={t.id} value={t.id}>{t.code} · {t.purpose}（{t.start_date}~{t.end_date}）</option>)}
          </Select>
        </Field>
      )}
      <Field label="报销单标题（可空）">
        <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="如：西安经开区项目差旅报销" />
      </Field>
      <ErrorBox error={err} />
      <div className="flex justify-between mt-16">
        <Btn variant="ghost" onClick={onClose}>取消</Btn>
        <Btn onClick={submit} disabled={busy || trips.length === 0}>{busy ? '创建中…' : '创建草稿并添加费用行'}</Btn>
      </div>
    </Modal>
  )
}
