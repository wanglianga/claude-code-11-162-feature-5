import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, fmtDateTime } from '../api'
import { Btn, Card, ErrorBox, Field, Modal, Notice, Select, useToast, Loading, Empty } from '../components/ui'
import { useApi } from '../hooks'
import { ROLE_LABEL } from '../api'
import type { UserBrief } from '../types'

interface OrgChange {
  id: number
  employee_id: number
  employee_name: string
  old_manager_id: number | null
  old_manager_name: string | null
  new_manager_id: number
  new_manager_name: string
  reason: string
  changed_by_name: string | null
  created_at: string
}

export default function AdminPage() {
  const toast = useToast()
  const usersApi = useApi(() => api.get<{ users: UserBrief[] }>('/api/users'), [])
  const changesApi = useApi(() => api.get<{ changes: OrgChange[] }>('/api/org-changes'), [])
  const [resetOpen, setResetOpen] = useState(false)
  const [busy, setBusy] = useState(false)

  const users = usersApi.data?.users ?? []
  const managers = users.filter((u) => u.role === 'manager')
  const employees = users.filter((u) => u.role === 'employee')

  async function reset() {
    setBusy(true)
    try {
      const r = await api.post<{ counts: Record<string, number> }>('/api/demo/reset', {})
      toast.push({ type: 'success', text: `演示数据已重置：${r.counts.users} 个用户 / ${r.counts.reports} 张报销单 / ${r.counts.ledger_entries} 条分录` })
      setResetOpen(false)
      usersApi.reload(); changesApi.reload()
    } catch (e) { toast.push({ type: 'error', text: (e as Error).message }) } finally { setBusy(false) }
  }

  return (
    <div>
      <div className="grid grid-2">
        <Card title="组织架构 · 经理更换（HR 模拟）" extra={<Link to="/demo"><Btn size="sm" variant="ghost">看经理更换剧本 →</Btn></Link>}>
          <OrgChangeForm employees={employees} managers={managers} onDone={() => { usersApi.reload(); changesApi.reload() }} />
        </Card>
        <Card title="演示数据管理">
          <Notice tone="warn">重置会删除当前所有业务数据并重建标准种子（含八大场景基线、主案例台账与受托申报草稿），会话令牌也会清空，需要重新登录。</Notice>
          <div className="flex gap-8 mt-12">
            <Btn variant="danger" onClick={() => setResetOpen(true)}>♻️ 一键重置演示数据库</Btn>
            <Link to="/demo"><Btn variant="ghost">打开演示剧本中心</Btn></Link>
          </div>
          <div className="small muted mt-12">
            标准基线：12 个虚构账号（含 2 名部门助理，密码均为 demo1234）、受托申报草稿案例、6 张行程、4 张已结报销单与平衡台账分录。
          </div>
        </Card>
      </div>

      <AssistantDeactivateCard users={users} onDone={usersApi.reload} />

      <Card title={`人员名单（在职 ${users.length}）`}>
        {usersApi.loading ? <Loading /> : (
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th>ID</th><th>用户名</th><th>姓名</th><th>角色</th><th>部门</th><th>直属经理 ID</th></tr></thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id}>
                    <td className="mono">{u.id}</td>
                    <td className="mono">{u.username}</td>
                    <td><b>{u.name}</b></td>
                    <td><span className="pill pill-blue">{ROLE_LABEL[u.role]}</span></td>
                    <td className="small">{u.department}</td>
                    <td className="mono">{u.manager_id ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card title="组织变更留痕">
        {changesApi.loading ? <Loading /> : (changesApi.data?.changes.length ?? 0) === 0 ? <Empty text="暂无组织变更（可在上方执行一次经理更换）" /> : (
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th>时间</th><th>员工</th><th>原经理</th><th></th><th>新经理</th><th>原因</th><th>操作人</th></tr></thead>
              <tbody>
                {changesApi.data!.changes.map((c) => (
                  <tr key={c.id}>
                    <td className="nowrap small">{fmtDateTime(c.created_at)}</td>
                    <td><b>{c.employee_name}</b></td>
                    <td>{c.old_manager_name ?? '—'}</td>
                    <td>→</td>
                    <td><b>{c.new_manager_name}</b></td>
                    <td className="small" style={{ maxWidth: 280 }}>{c.reason}</td>
                    <td className="small">{c.changed_by_name}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {resetOpen && (
        <Modal open onClose={() => setResetOpen(false)} title="确认重置演示数据？">
          <p>将清空 SQLite 中全部业务数据并重新播种标准演示案例。此操作仅影响本地演示库，不涉及任何真实系统。</p>
          <ErrorBox error={null} />
          <div className="flex justify-end gap-8 mt-16">
            <Btn variant="ghost" onClick={() => setResetOpen(false)}>取消</Btn>
            <Btn variant="danger" disabled={busy} onClick={reset}>{busy ? '重置中…' : '确认重置'}</Btn>
          </div>
        </Modal>
      )}
    </div>
  )
}

function AssistantDeactivateCard({ users, onDone }: { users: UserBrief[]; onDone: () => void }) {
  const toast = useToast()
  const assistants = users.filter((u) => u.role === 'assistant')
  const [assistantId, setAssistantId] = useState(assistants[0]?.id ?? 0)
  const [reason, setReason] = useState('助理离职/调岗，终止全部受托授权')
  const [busy, setBusy] = useState(false)
  async function submit() {
    if (!assistantId) return
    if (!confirm('停用后该助理立即不能登录、不能再取材料或提交建议；其全部有效授权终止，已有建议受限保留。确认？')) return
    setBusy(true)
    try {
      const r = await api.post<{ revoked_delegations: number }>(`/api/admin/assistants/${assistantId}/deactivate`, { reason })
      toast.push({ type: 'success', text: `助理已停用，终止授权 ${r.revoked_delegations} 份；已有建议保留待员工处理` })
      onDone()
    } catch (e) { toast.push({ type: 'error', text: (e as Error).message }) } finally { setBusy(false) }
  }
  return (
    <Card title="部门助理离职/停用（终止受托，不抹除已看过的内容）">
      <Notice tone="warn">
        停用后立即停止该助理的新取材料与新提交；已产生的建议作为受限记录保留，由委托员工明确处理；系统不会恢复旧会话继续代报，也不承诺抹掉对方已经看过的内容。
      </Notice>
      <div className="form-row">
        <Field label="在职部门助理" required>
          <Select value={assistantId} onChange={(e) => setAssistantId(Number(e.target.value))}>
            {assistants.length === 0 && <option value={0}>暂无在职助理（可能已停用）</option>}
            {assistants.map((u) => <option key={u.id} value={u.id}>{u.name}（{u.username} · {u.department}）</option>)}
          </Select>
        </Field>
        <Field label="停用原因"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      </div>
      <Btn variant="danger" disabled={busy || !assistantId} onClick={submit}>{busy ? '处理中…' : '停用助理并终止其授权'}</Btn>
    </Card>
  )
}

function OrgChangeForm({ employees, managers, onDone }: { employees: UserBrief[]; managers: UserBrief[]; onDone: () => void }) {
  const toast = useToast()
  const [empId, setEmpId] = useState<number>(employees.find((e) => e.username === 'he')?.id ?? employees[0]?.id ?? 0)
  const [mgrId, setMgrId] = useState<number>(managers.find((m) => m.username === 'li')?.id ?? managers[0]?.id ?? 0)
  const [reason, setReason] = useState('项目调整，划转汇报关系（虚构演示）')
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  async function submit() {
    setErr(null); setBusy(true)
    try {
      await api.post('/api/admin/org-change', { employee_id: empId, new_manager_id: mgrId, reason })
      toast.push({ type: 'success', text: '汇报关系已变更并留痕；该员工待审批行程将按新经理路由' })
      onDone()
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }
  return (
    <div>
      <div className="form-row">
        <Field label="员工" required>
          <Select value={empId} onChange={(e) => setEmpId(Number(e.target.value))}>
            {employees.map((u) => <option key={u.id} value={u.id}>{u.name}（{u.username} · {u.department}）</option>)}
          </Select>
        </Field>
        <Field label="新任直属经理" required>
          <Select value={mgrId} onChange={(e) => setMgrId(Number(e.target.value))}>
            {managers.map((u) => <option key={u.id} value={u.id}>{u.name}（{u.username} · {u.department}）</option>)}
          </Select>
        </Field>
      </div>
      <Field label="变更原因"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      <ErrorBox error={err} />
      <Btn onClick={submit} disabled={busy}>{busy ? '提交中…' : '执行经理更换'}</Btn>
    </div>
  )
}
