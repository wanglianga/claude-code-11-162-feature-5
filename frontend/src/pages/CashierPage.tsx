import { useMemo, useState } from 'react'
import { api, fmtMoney, fmtDateTime } from '../api'
import { Btn, Card, Field, Modal, Notice, Pill, Select, Tabs, useToast, Loading, Empty } from '../components/ui'
import { useApi } from '../hooks'
import type { PaymentOrder } from '../types'

export default function CashierPage() {
  const toast = useToast()
  const { data, loading, reload } = useApi(() => api.get<{ payments: PaymentOrder[] }>('/api/cashier/payments'), [])
  const [tab, setTab] = useState('todo')
  const [execute, setExecute] = useState<PaymentOrder | null>(null)
  const [detail, setDetail] = useState<PaymentOrder | null>(null)
  const [busy, setBusy] = useState(false)

  const payments = data?.payments ?? []
  const filtered = useMemo(() => {
    if (tab === 'todo') return payments.filter((p) => p.status === 'pending' || p.status === 'unknown')
    if (tab === 'succeeded') return payments.filter((p) => p.status === 'succeeded')
    if (tab === 'unknown') return payments.filter((p) => p.status === 'unknown')
    return payments
  }, [payments, tab])

  async function query(p: PaymentOrder) {
    setBusy(true)
    try {
      const r = await api.post<{ payment: PaymentOrder }>(`/api/cashier/payments/${p.id}/query`, {})
      toast.push({ type: r.payment.status === 'succeeded' ? 'success' : 'info',
        text: `${p.code} 查询结果：${r.payment.status}${r.payment.gateway_ref ? `（流水 ${r.payment.gateway_ref}）` : ''}` })
      await reload()
    } catch (e) { toast.push({ type: 'error', text: (e as Error).message }) } finally { setBusy(false) }
  }

  const pendingOut = payments.filter((p) => p.direction === 'out' && p.status === 'pending')
  const unknowns = payments.filter((p) => p.status === 'unknown')
  const succeeded = payments.filter((p) => p.status === 'succeeded')

  return (
    <div>
      <div className="stat-grid">
        <div className="stat-card accent-blue"><div className="label">待执行对外付款</div><div className="value">{pendingOut.length}</div><div className="sub">{fmtMoney(pendingOut.reduce((s, p) => s + p.amount_cents, 0))}</div></div>
        <div className="stat-card accent-orange"><div className="label">结果未知（待查询）</div><div className="value">{unknowns.length}</div><div className="sub">只能查原单，禁止换号重付</div></div>
        <div className="stat-card accent-green"><div className="label">成功到账</div><div className="value">{succeeded.length}</div><div className="sub">{fmtMoney(succeeded.reduce((s, p) => s + p.amount_cents, 0))} 累计收付</div></div>
        <div className="stat-card accent-purple"><div className="label">全部付款单</div><div className="value">{payments.length}</div><div className="sub">放款/净额/还款/追偿统一模拟</div></div>
      </div>

      <Card title="出纳收付款工作台（本地渠道模拟）">
        <Notice tone="info">
          规则：① 财务批准借款/结算后生成付款指令，出纳执行才划款；② 渠道超时返回 <b>unknown</b> 时保留原操作，只能「查询渠道」，
          <b>不能重新发起或换账号多付</b>；③ 员工还款由员工发起，出纳查询到账后才计入清偿；④ 出纳不能修改可报金额（接口已强制）。
        </Notice>
        <Tabs active={tab} onChange={setTab} tabs={[
          { key: 'todo', label: '待处理', count: pendingOut.length + unknowns.filter((p) => p.direction === 'in' || true).length },
          { key: 'unknown', label: '未知查询', count: unknowns.length },
          { key: 'succeeded', label: '已成功', count: succeeded.length },
          { key: 'all', label: '全部', count: payments.length },
        ]} />
        {loading ? <Loading /> : filtered.length === 0 ? <Empty text="没有付款单" /> : (
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr>
                <th>付款单号</th><th>方向/类型</th><th>对方</th><th className="num">金额</th><th>状态</th>
                <th>渠道流水/回执</th><th>账户</th><th>时间</th><th>操作</th>
              </tr></thead>
              <tbody>
                {filtered.map((p) => (
                  <tr key={p.id} className="clickable" onClick={() => setDetail(p)}>
                    <td className="mono small">{p.code}</td>
                    <td>{p.direction === 'out' ? '付出' : '收入'}<div className="small muted">{p.kind}</div></td>
                    <td>{p.employee_name}</td>
                    <td className="num"><b>{fmtMoney(p.amount_cents)}</b></td>
                    <td><Pill status={p.status} />{p.status === 'unknown' && <div className="small muted">已查 {p.query_count} 次</div>}</td>
                    <td className="mono small">{p.gateway_ref || p.receipt_ref || '—'}</td>
                    <td className="small" style={{ maxWidth: 200 }}>{p.account_label}</td>
                    <td className="nowrap small">{fmtDateTime(p.settled_at ?? p.created_at)}</td>
                    <td className="nowrap" onClick={(e) => e.stopPropagation()}>
                      {p.direction === 'out' && p.status === 'pending' && <Btn size="sm" variant="success" disabled={busy} onClick={() => setExecute(p)}>执行</Btn>}
                      {p.status === 'unknown' && <Btn size="sm" variant="warn" disabled={busy} onClick={() => query(p)}>查询渠道</Btn>}
                      {p.direction === 'in' && p.status === 'pending' && <Btn size="sm" variant="primary" disabled={busy} onClick={() => query(p)}>查询到账</Btn>}
                      {(p.status === 'succeeded' || p.status === 'failed') && <Btn size="sm" variant="ghost" onClick={() => setDetail(p)}>详情</Btn>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {execute && <ExecuteModal pay={execute} onClose={() => setExecute(null)} onDone={async (script) => {
        try {
          const r = await api.post<{ payment: PaymentOrder }>(`/api/cashier/payments/${execute.id}/execute`, { sim_script: script })
          toast.push({ type: r.payment.status === 'succeeded' ? 'success' : 'info', text: `执行结果：${r.payment.status}${r.payment.fail_reason ? `（${r.payment.fail_reason}）` : ''}` })
          setExecute(null); await reload()
        } catch (e) { toast.push({ type: 'error', text: (e as Error).message }) }
      }} />}
      {detail && <PaymentDetailModal p={detail} onClose={() => setDetail(null)} />}
    </div>
  )
}

function ExecuteModal({ pay, onClose, onDone }: { pay: PaymentOrder; onClose: () => void; onDone: (script: string) => void }) {
  const [script, setScript] = useState('normal')
  return (
    <Modal open onClose={onClose} title={`执行付款 · ${pay.code}`}>
      <dl className="kv-grid mb-12">
        <div className="kv"><dt>对方</dt><dd>{pay.employee_name}</dd></div>
        <div className="kv"><dt>金额</dt><dd>{fmtMoney(pay.amount_cents)}</dd></div>
        <div className="kv" style={{ gridColumn: '1 / -1' }}><dt>收款账户（不可改、不可换号）</dt><dd>{pay.account_label}</dd></div>
      </dl>
      <Field label="模拟支付渠道返回">
        <Select value={script} onChange={(e) => setScript(e.target.value)}>
          <option value="normal">正常成功</option>
          <option value="unknown_then_ok">超时未知（稍后查询可到账）</option>
          <option value="unknown_always">始终未知</option>
          <option value="fail">失败</option>
        </Select>
      </Field>
      <div className="flex justify-end gap-8 mt-16">
        <Btn variant="ghost" onClick={onClose}>取消</Btn>
        <Btn variant="success" onClick={() => onDone(script)}>确认执行</Btn>
      </div>
    </Modal>
  )
}

function PaymentDetailModal({ p, onClose }: { p: PaymentOrder; onClose: () => void }) {
  return (
    <Modal open onClose={onClose} title={`付款单详情 · ${p.code}`} wide>
      <dl className="kv-grid">
        <div className="kv"><dt>状态</dt><dd><Pill status={p.status} /></dd></div>
        <div className="kv"><dt>方向/类型</dt><dd>{p.direction} / {p.kind}</dd></div>
        <div className="kv"><dt>金额</dt><dd>{fmtMoney(p.amount_cents)}</dd></div>
        <div className="kv"><dt>对方</dt><dd>{p.employee_name}</dd></div>
        <div className="kv" style={{ gridColumn: '1 / -1' }}><dt>账户</dt><dd>{p.account_label}</dd></div>
        <div className="kv"><dt>渠道流水号</dt><dd className="mono">{p.gateway_ref || '—'}</dd></div>
        <div className="kv"><dt>还款回执号</dt><dd className="mono">{p.receipt_ref || '—'}</dd></div>
        <div className="kv"><dt>渠道查询次数</dt><dd>{p.query_count}</dd></div>
        <div className="kv"><dt>模拟脚本</dt><dd className="mono">{p.sim_script} / step {p.sim_step}</dd></div>
        <div className="kv"><dt>创建/执行/到账</dt><dd className="small">{fmtDateTime(p.created_at)} / {fmtDateTime(p.executed_at)} / {fmtDateTime(p.settled_at)}</dd></div>
        {p.fail_reason && <div className="kv" style={{ gridColumn: '1 / -1' }}><dt>失败原因</dt><dd style={{ color: 'var(--red)' }}>{p.fail_reason}</dd></div>}
      </dl>
      <div className="flex justify-end mt-16"><Btn variant="ghost" onClick={onClose}>关闭</Btn></div>
    </Modal>
  )
}
