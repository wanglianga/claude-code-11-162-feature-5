import { Navigate, Route, Routes, Link, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from './auth'
import { ROLE_LABEL } from './api'
import LoginPage from './pages/Login'
import DashboardPage from './pages/Dashboard'
import TripsPage from './pages/TripsPage'
import ReceiptsPage from './pages/ReceiptsPage'
import ReportsListPage from './pages/ReportsListPage'
import ReportDetailPage from './pages/ReportDetailPage'
import LoansPage from './pages/LoansPage'
import FinancePage from './pages/FinancePage'
import CashierPage from './pages/CashierPage'
import AdminPage from './pages/AdminPage'
import LedgerPage from './pages/LedgerPage'
import DemoPage from './pages/DemoPage'
import AssistantPage from './pages/AssistantPage'
import DelegationPage from './pages/DelegationPage'
import type { Role } from './types'

interface NavItem {
  to: string
  label: string | ((r: Role) => string)
  ico: string
  roles: Role[]
  group?: string
}

const NAV_ITEMS: NavItem[] = [
  { to: '/', label: '工作台', ico: '🏠', roles: ['employee', 'manager', 'finance', 'cashier', 'admin', 'assistant'] },
  { to: '/delegations', label: '受托申报', ico: '🤝', roles: ['employee'], group: '受托协同' },
  { to: '/assistant', label: '受托工作台', ico: '🧑‍💼', roles: ['assistant'], group: '受托协同' },
  { to: '/trips', label: (r) => (r === 'manager' ? '行程审批' : '行程管理'), ico: '🧭',
    roles: ['employee', 'manager', 'finance', 'cashier', 'admin'], group: '业务流程' },
  { to: '/receipts', label: '票据库', ico: '🧾', roles: ['employee', 'manager', 'finance', 'cashier', 'admin'] },
  { to: '/reports', label: '报销单', ico: '📑', roles: ['employee', 'manager', 'finance', 'cashier', 'admin'] },
  { to: '/loans', label: '借款与待还', ico: '💰', roles: ['employee', 'manager', 'finance', 'cashier', 'admin'] },
  { to: '/finance', label: '财务复核 / 结算', ico: '✅', roles: ['finance', 'admin'], group: '财务与资金' },
  { to: '/cashier', label: '出纳收付', ico: '🏦', roles: ['cashier', 'admin'] },
  { to: '/ledger', label: '事实台账', ico: '📊', roles: ['employee', 'manager', 'finance', 'cashier', 'admin'] },
  { to: '/admin', label: '管理后台', ico: '⚙️', roles: ['admin'], group: '系统与演示' },
  { to: '/demo', label: '演示剧本中心', ico: '🎬', roles: ['employee', 'manager', 'finance', 'cashier', 'admin', 'assistant'] },
]

const TITLES: [string, string][] = [
  ['/reports/', '报销单详情'],
  ['/reports', '报销单'],
  ['/delegations', '受托申报 · 委托与逐票核实'],
  ['/assistant', '部门助理受托工作台'],
  ['/trips', '行程申请与审批'],
  ['/receipts', '票据库（结构化样例）'],
  ['/loans', '借款、到账与待还'],
  ['/finance', '财务复核与净额结算'],
  ['/cashier', '出纳收付款模拟'],
  ['/ledger', '事实台账与试算平衡'],
  ['/admin', '管理后台 · 组织与演示数据'],
  ['/demo', '演示剧本中心'],
  ['/', '工作台'],
]

function titleFor(path: string) {
  for (const [prefix, t] of TITLES) if (path.startsWith(prefix)) return t
  return '差旅借款与报销'
}

function Shell() {
  const { user, logout } = useAuth()
  const loc = useLocation()
  const nav = useNavigate()
  if (!user) return <Navigate to="/login" replace />
  const items = NAV_ITEMS.filter((i) => i.roles.includes(user.role))
  let lastGroup = ''
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="name">宏基建设</div>
          <div className="org">差旅借款与报销系统 · 虚构演示</div>
        </div>
        <nav className="nav">
          {items.map((it) => {
            const group = it.group || ''
            const showGroup = group && group !== lastGroup
            if (group) lastGroup = group
            return (
              <div key={it.to}>
                {showGroup && <div className="nav-group">{group}</div>}
                <Link to={it.to} className={loc.pathname === it.to || (it.to !== '/' && loc.pathname.startsWith(it.to)) ? 'active' : ''}>
                  <span className="ico">{it.ico}</span>
                  <span>{typeof it.label === 'function' ? it.label(user.role) : it.label}</span>
                </Link>
              </div>
            )
          })}
        </nav>
        <div className="spacer" />
        <div className="user-box">
          <div className="uname">{user.name}</div>
          <div className="urole">{ROLE_LABEL[user.role]} · {user.department}</div>
          <button className="btn btn-ghost btn-sm logout-btn" onClick={() => { logout(); nav('/login') }}>
            退出登录
          </button>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <div className="page-title">{titleFor(loc.pathname)}</div>
          <span className="env-tag">本地模拟 · 不接真实税务/银行</span>
          <div className="grow" />
          <span className="small muted">{new Date().toLocaleDateString('zh-CN')}</span>
        </header>
        <main className="content">
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/delegations" element={<DelegationPage />} />
            <Route path="/assistant" element={<AssistantPage />} />
            <Route path="/trips" element={<TripsPage />} />
            <Route path="/receipts" element={<ReceiptsPage />} />
            <Route path="/reports" element={<ReportsListPage />} />
            <Route path="/reports/:id" element={<ReportDetailPage />} />
            <Route path="/loans" element={<LoansPage />} />
            <Route path="/finance" element={<FinancePage />} />
            <Route path="/cashier" element={<CashierPage />} />
            <Route path="/admin" element={<AdminPage />} />
            <Route path="/ledger" element={<LedgerPage />} />
            <Route path="/demo" element={<DemoPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
          <div className="footer-note">
            宏基建工集团有限公司（虚构） · 政策编号 HJ-TRAVEL-2026-V1 · 金额以 SQLite 整数分记账 · 结算协议：净额结清
          </div>
        </main>
      </div>
    </div>
  )
}

export default function App() {
  const { loading } = useAuth()
  const loc = useLocation()
  if (loading) return <div className="loading" style={{ minHeight: '100vh', fontSize: 16 }}>正在加载宏基建设差旅系统…</div>
  if (loc.pathname === '/login') return <LoginPage />
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/*" element={<Shell />} />
    </Routes>
  )
}
