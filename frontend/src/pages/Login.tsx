import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../auth'
import { ApiError } from '../api'
import { Btn, ErrorBox, Field, Input } from '../components/ui'

const QUICK = [
  { u: 'lin', label: '林晓 · 员工（主案例/委托人）' },
  { u: 'zhao', label: '赵敏 · 部门助理（受托整理）' },
  { u: 'zhou', label: '周建国 · 经理' },
  { u: 'chen', label: '陈静 · 财务复核' },
  { u: 'wang', label: '王秀兰 · 出纳' },
  { u: 'admin', label: '秦观澜 · 管理员' },
  { u: 'he', label: '何静 · 待还/回执丢失' },
  { u: 'zheng', label: '郑凯 · 追偿案例' },
  { u: 'li', label: '李海涛 · 新经理' },
  { u: 'sun', label: '孙鹏 · 代付/第二委托人' },
]

export default function LoginPage() {
  const { login } = useAuth()
  const nav = useNavigate()
  const [username, setUsername] = useState('lin')
  const [password, setPassword] = useState('demo1234')
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  async function submit(e?: React.FormEvent) {
    e?.preventDefault()
    setErr(null)
    setBusy(true)
    try {
      await login(username.trim(), password)
      nav('/')
    } catch (ex) {
      setErr(ex)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login-page">
      <div className="login-card">
        <div className="login-brand">
          <div className="logo">宏基建设</div>
          <div className="sub">建设企业 · 差旅借款与报销协同平台</div>
          <ul>
            <li>行程范围经理批准 → 财务审批借款 → 出纳模拟到账</li>
            <li>逐行登记真实付款人、服务期间、公务/私人范围与原票据身份</li>
            <li>财务按证据认定可报金额：800 元旅店票最多认 600 元</li>
            <li>净额结清：500 借款抵 800 核定，第 3 日仅付净额 300</li>
            <li>受托申报：助理建议制代整理、服务端裁剪票面、逐票核实与本人真实性声明</li>
            <li>票据占用、补证身份、未知付款查询、事后追偿与关单闸门</li>
          </ul>
          <div className="small" style={{ opacity: .8, marginTop: 'auto' }}>
            公司、人员、票据、银行与支付渠道均为虚构，仅用于教学演示
          </div>
        </div>
        <div className="login-form-wrap">
          <h1>登录工作台</h1>
          <div className="tagline">演示环境统一密码：<b>demo1234</b>（下方账号可一键填充）</div>
          <form onSubmit={submit}>
            <Field label="用户名">
              <Input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="如 lin / chen / wang" autoFocus />
            </Field>
            <Field label="密码">
              <Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
            </Field>
            {err ? <ErrorBox error={err} /> : null}
            <Btn type="submit" disabled={busy} style={{ width: '100%', padding: '11px' }}>
              {busy ? '登录中…' : '登 录'}
            </Btn>
          </form>
          <div className="login-accounts">
            <h4>测试账号（点击填充，密码均为 demo1234）</h4>
            <div className="acct-chips">
              {QUICK.map((q) => (
                <button key={q.u} type="button" className="acct-chip"
                  onClick={() => { setUsername(q.u); setPassword('demo1234'); setErr(null) }}>
                  {q.label}
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
