import { Link } from 'react-router-dom'
import { useAuth } from '../auth'
import { api, fmtMoney } from '../api'
import { Card, Loading, Pill, Btn } from '../components/ui'
import { useApi } from '../hooks'
import type { Report, Loan, Trip, PaymentOrder, Adjustment } from '../types'

export default function DashboardPage() {
  const { user } = useAuth()
  const role = user!.role

  const trips = useApi(() => api.get<{ trips: Trip[] }>('/api/trips'), [])
  const reports = useApi(() => api.get<{ reports: Report[] }>('/api/reports'), [])
  const loans = useApi(() => api.get<{ loans: Loan[] }>('/api/loans'), [])
  const queue = useApi(() => (role === 'finance' || role === 'admin'
    ? api.get('/api/finance/queue') : Promise.resolve(null)), [role])
  const pays = useApi(() => (role === 'cashier' || role === 'admin'
    ? api.get<{ payments: PaymentOrder[] }>('/api/cashier/payments') : Promise.resolve(null)), [role])

  if (trips.loading || reports.loading || loans.loading) return <Loading />

  const myTrips = trips.data?.trips ?? []
  const myReports = reports.data?.reports ?? []
  const myLoans = loans.data?.loans ?? []
  const outstanding = myLoans.reduce((s, l) => s + (l.outstanding_cents || 0), 0)
  const openRepay = myReports.reduce((s, r) => {
    let due = 0
    if (r.settlement && r.settlement.repayment_due_cents > 0) {
      const paid = r.payments.filter((p) => p.kind === 'repayment' && p.status === 'succeeded')
        .reduce((a, p) => a + p.amount_cents, 0)
      due += Math.max(0, r.settlement.repayment_due_cents - paid)
    }
    due += r.adjustments.filter((a) => a.status !== 'repaid').reduce((a, x) => a + x.outstanding_cents, 0)
    return s + due
  }, 0)
  const needSupplement = myReports.filter((r) => r.status === 'needs_supplement')
  const draftReports = myReports.filter((r) => r.status === 'draft')

  const pendingTrips = myTrips.filter((t) => t.status === 'submitted')
  const q = queue.data
  const cashPays = pays.data?.payments ?? []
  const cashTodo = cashPays.filter((p) => p.status === 'pending' || p.status === 'unknown')

  return (
    <div>
      <div className="doc-banner">
        <div style={{ fontSize: 34 }}>🏗️</div>
        <div className="grow">
          <h2>欢迎，{user!.name}（{user!.department}）</h2>
          <p>本系统为虚构建设企业差旅借款与报销演练：行程批准 → 借款批准/到账分离 → 逐行票据核定 → 净额结算 → 关单闸门，全部资金动作在本地模拟。</p>
        </div>
        <Link to="/demo"><Btn variant="warn">🎬 打开演示剧本</Btn></Link>
      </div>

      {/* 角色统计 */}
      {role === 'employee' && (
        <div className="stat-grid">
          <Stat label="我的行程" value={String(myTrips.length)} sub={`待审批 ${myTrips.filter((t) => t.status === 'submitted').length} 单`} accent="blue" />
          <Stat label="报销单" value={String(myReports.length)} sub={`草稿 ${draftReports.length} · 待补证 ${needSupplement.length} 单`} accent="purple" />
          <Stat label="借款未清偿" value={fmtMoney(outstanding)} sub="已到账−已还−合规抵扣（实时算）" accent="orange" />
          <Stat label="待还/追偿" value={fmtMoney(openRepay)} sub="还款到账前不计清偿" accent={openRepay > 0 ? 'red' : 'green'} />
        </div>
      )}
      {role === 'manager' && (
        <div className="stat-grid">
          <Stat label="待我审批行程" value={String(pendingTrips.length)} sub="含直属团队与本人单（本人单将被拦截）" accent="orange" />
          <Stat label="我可见行程" value={String(myTrips.length)} sub="本人 + 直属下属" accent="blue" />
          <Stat label="团队报销单" value={String(myReports.length)} sub="可查看进度与台账" accent="purple" />
          <Stat label="团队借款" value={String(myLoans.length)} sub="批准由财务负责" accent="green" />
        </div>
      )}
      {(role === 'finance' || role === 'admin') && q && (
        <div className="stat-grid">
          <Stat label="借款待审批" value={String(q.loan_approvals.length)} sub="前提：行程已经理批准" accent="blue" />
          <Stat label="费用行待核定/补证" value={String(q.line_reviews.length)} sub="逐行认定可报金额" accent="purple" />
          <Stat label="结算中单据" value={String(q.reports.filter((r: Report) => ['settling', 'verified', 'needs_supplement'].includes(r.status)).length)} sub="核定终态后可净额结算" accent="orange" />
          <Stat label="未结追偿" value={String(q.adjustments.length)} sub="事后否认开追偿调整" accent="red" />
        </div>
      )}
      {role === 'cashier' && (
        <div className="stat-grid">
          <Stat label="待执行付款" value={String(cashPays.filter((p) => p.status === 'pending').length)} sub="放款/净额付款指令" accent="blue" />
          <Stat label="未知待查询" value={String(cashPays.filter((p) => p.status === 'unknown').length)} sub="只能查原单，不能重复付" accent="orange" />
          <Stat label="今日成功笔数" value={String(cashPays.filter((p) => p.status === 'succeeded').length)} sub="本地渠道模拟" accent="green" />
          <Stat label="全部付款单" value={String(cashPays.length)} sub="收付款统一台账" accent="purple" />
        </div>
      )}
      {role === 'assistant' && <AssistantTodo />}

      <div className="grid grid-2">
        {/* 角色待办 */}
        <Card title="📌 我的待办">
          {role === 'employee' && (
            <div>
              {needSupplement.length === 0 && draftReports.length === 0 && openRepay === 0 && (
                <div className="empty">暂无待办，可从「行程管理」发起新出差。</div>
              )}
              {needSupplement.map((r) => (
                <div key={r.id} className="checkline">
                  <span className="mark">🟠</span>
                  <div className="grow">
                    报销单 {r.code}「{r.title}」有费用行被退回补证，请在原费用行上补充期间依据（票据身份不变）
                    <div><Link to={`/reports/${r.id}`}>去补充材料 →</Link></div>
                  </div>
                  <Pill status="needs_supplement" />
                </div>
              ))}
              {draftReports.map((r) => (
                <div key={r.id} className="checkline">
                  <span className="mark">📝</span>
                  <div className="grow">草稿报销单 {r.code}「{r.title}」（{r.lines?.length ?? 0} 行）</div>
                  <Link to={`/reports/${r.id}`}><Btn size="sm">继续编辑</Btn></Link>
                </div>
              ))}
              {openRepay > 0 && (
                <div className="checkline">
                  <span className="mark">💸</span>
                  <div className="grow">有应还差额/追偿款待偿还，合计 <b>{fmtMoney(openRepay)}</b>（还款回执需出纳查询到账）</div>
                  <Link to="/loans"><Btn size="sm" variant="warn">去还款</Btn></Link>
                </div>
              )}
            </div>
          )}
          {role === 'manager' && (
            <div>
              {pendingTrips.length === 0 && <div className="empty">没有待审批行程。</div>}
              {pendingTrips.map((t) => (
                <div key={t.id} className="checkline">
                  <span className="mark">🧭</span>
                  <div className="grow">
                    <b>{t.code}</b> · {t.employee?.name} 申请「{t.purpose}」（{t.start_date} ~ {t.end_date}，{t.destinations.join('、')}）
                  </div>
                  <Link to="/trips"><Btn size="sm">去审批</Btn></Link>
                </div>
              ))}
            </div>
          )}
          {(role === 'finance' || role === 'admin') && q && (
            <div>
              <div className="checkline"><span>🔹</span><div className="grow">借款审批 <b>{q.loan_approvals.length}</b> 笔</div><Link to="/finance"><Btn size="sm">处理</Btn></Link></div>
              <div className="checkline"><span>🔹</span><div className="grow">费用行核定/补证 <b>{q.line_reviews.length}</b> 行</div><Link to="/finance"><Btn size="sm">处理</Btn></Link></div>
              <div className="checkline"><span>🔹</span><div className="grow">未结追偿 <b>{q.adjustments.length}</b> 笔</div><Link to="/finance"><Btn size="sm" variant="danger">查看</Btn></Link></div>
            </div>
          )}
          {role === 'cashier' && (
            <div>
              {cashTodo.length === 0 && <div className="empty">没有待处理收付款。</div>}
              {cashTodo.map((p) => (
                <div key={p.id} className="checkline">
                  <span className="mark">{p.status === 'unknown' ? '❓' : '⏳'}</span>
                  <div className="grow">{p.code} · {p.kind} · {fmtMoney(p.amount_cents)} · {p.employee_name}</div>
                  <Link to="/cashier"><Btn size="sm">处理</Btn></Link>
                </div>
              ))}
            </div>
          )}
        </Card>

        {/* 主案例速览 */}
        <Card title="⭐ 标准演算案例：林晓 · 西安" extra={<Link to="/demo">剧本中心</Link>}>
          <div className="chain-steps mb-12">
            <span className="chain-node">借款到账 ¥500</span><span className="chain-arrow">→</span>
            <span className="chain-node">酒店票 ¥800（4晚×200）</span><span className="chain-arrow">→</span>
            <span className="chain-node">公务3晚认定 ¥600</span><span className="chain-arrow">→</span>
            <span className="chain-node">交通 ¥200 补证后核准</span><span className="chain-arrow">→</span>
            <span className="chain-node" style={{ background: 'var(--green-soft)', color: 'var(--green)' }}>净额一笔付 ¥300</span>
          </div>
          <div className="small muted mb-8">第0日（2026-11-16）A=600 核准；B=200 因缺期间依据退回，补证后第3日（2026-11-19）核准并关单结算。</div>
          <div className="grid grid-2" style={{ gap: 8 }}>
            <div className="notice notice-warn" style={{ margin: 0 }}>第四晚私人延住 ¥200 由个人负担，原票 800 与个人负担 200 均保留。</div>
            <div className="notice notice-success" style={{ margin: 0 }}>净额协议：E=800 抵 L=500，仅划转 E−L=300 一笔；净流向员工与先付方式相同，但转账次数与未清暴露更少。</div>
          </div>
          <div className="mt-12 flex gap-8">
            <Link to="/reports"><Btn variant="ghost" size="sm">查看报销台账</Btn></Link>
            <Link to="/ledger"><Btn variant="ghost" size="sm">查看复式分录</Btn></Link>
            {user!.role === 'admin' && <Link to="/admin"><Btn variant="ghost" size="sm">重置演示数据</Btn></Link>}
          </div>
        </Card>
      </div>
    </div>
  )
}

function Stat({ label, value, sub, accent }: { label: string; value: string; sub?: string; accent: string }) {
  return (
    <div className={`stat-card accent-${accent}`}>
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {sub && <div className="sub">{sub}</div>}
    </div>
  )
}

function AssistantTodo() {
  const ws = useApi(() => api.get<{ delegations: any[] }>('/api/assistant/workspace'), [])
  const items = ws.data?.delegations ?? []
  const active = items.filter((d) => d.status === 'active')
  const stopped = items.filter((d) => d.status !== 'active')
  const pending = items.reduce((s, d) => s + (d.pending_suggestions ?? 0), 0)
  return (
    <div className="grid grid-2">
      <Card title={`🤝 我的受托授权（有效 ${active.length}）`} extra={<Link to="/assistant">受托工作台 →</Link>}>
        {active.length === 0 && <div className="empty">当前没有有效受托授权。</div>}
        {active.map((d) => (
          <div key={d.id} className="checkline">
            <span className="mark">📥</span>
            <div className="grow">
              <b className="mono">{d.code}</b> · 委托人 {d.employee?.name} · {d.report?.code}
              <div className="small muted">{d.receipts?.length ?? 0} 张授权票 · 到期 {d.expires_at?.slice(0, 16).replace('T', ' ')}</div>
            </div>
            {d.pending_suggestions ? <Pill status="orange" text={`待员工处理 ${d.pending_suggestions}`} /> : <Pill status="active" text="可整理" />}
          </div>
        ))}
        {stopped.length > 0 && (
          <div className="small muted mt-12">已终止授权 {stopped.length} 份（撤权/到期/闭环），停止新材料下发，已有建议受限保留。</div>
        )}
        <div className="small muted mt-8">待员工处理建议/问题合计：{pending}；你不能作真实性声明、批准、借款或改账户。</div>
      </Card>
      <Card title="受托边界提醒">
        <div className="small" style={{ lineHeight: 1.9 }}>
          ✅ 可以做：草稿公务分类、公务范围关联、就缺材料向员工提问、提交独立代整理建议。<br />
          ⛔ 不能做：替员工声明真实、经理批准、领取借款、修改收款账户、直接覆盖员工稿。<br />
          🔒 服务端已裁剪：私人消费行金额、完整卡号、其他单据内容不会下发到你的页面。<br />
          ⏱️ 授权到期或员工撤权后，旧页面再保存会被服务端拒绝（不存在“最后保存者赢”）。
        </div>
      </Card>
    </div>
  )
}
