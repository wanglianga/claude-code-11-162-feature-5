import { useState } from 'react'
import { useAuth } from '../auth'
import { api } from '../api'
import { Btn, Card, Notice, useToast, Loading } from '../components/ui'
import { useApi } from '../hooks'
import type { Scenario, DemoResult } from '../types'

export default function DemoPage() {
  const { user } = useAuth()
  const toast = useToast()
  const isAdmin = user!.role === 'admin'
  const scenarios = useApi(() => api.get<{ scenarios: Scenario[] }>('/api/meta/scenarios'), [])
  const [running, setRunning] = useState<string | null>(null)
  const [results, setResults] = useState<Record<string, DemoResult>>({})
  const [resetting, setResetting] = useState(false)

  async function run(key: string) {
    setRunning(key)
    try {
      const r = await api.post<{ ok: boolean; result: DemoResult }>('/api/demo/action', { key })
      setResults((m) => ({ ...m, [key]: r.result }))
      toast.push({ type: r.result.ok ? 'success' : 'error', text: `剧本「${r.result.title}」执行完成` })
    } catch (e) {
      toast.push({ type: 'error', text: (e as Error).message })
    } finally {
      setRunning(null)
    }
  }

  async function reset() {
    if (!confirm('重置演示数据库到标准基线？当前所有操作数据将被清除（会话可能失效，需重新登录）。')) return
    setResetting(true)
    try {
      await api.post('/api/demo/reset', {})
      toast.push({ type: 'success', text: '已重置为标准演示基线' })
      setResults({})
    } catch (e) {
      toast.push({ type: 'error', text: (e as Error).message })
    } finally {
      setResetting(false)
    }
  }

  return (
    <div>
      <div className="doc-banner">
        <div style={{ fontSize: 34 }}>🎬</div>
        <div className="grow">
          <h2>八大业务场景 · 可一键真实执行</h2>
          <p>每个剧本都在后端真实调用领域服务与本地收付款模拟，被规则拒绝的动作也会原样展示；所有结果均可在「事实台账」复核。</p>
        </div>
        {isAdmin && <Btn variant="warn" disabled={resetting} onClick={reset}>{resetting ? '重置中…' : '♻️ 重置基线数据'}</Btn>}
      </div>
      {!isAdmin && <Notice tone="info">你当前以「{user!.name}（{user!.role}）」身份浏览；剧本动作由服务端以对应业务身份（员工/经理/财务/出纳）执行。需要重置数据请用 <b>admin / demo1234</b> 登录管理后台或本页。</Notice>}

      {scenarios.loading ? <Loading /> : (
        <div className="scenario-grid mb-16">
          {(scenarios.data?.scenarios ?? []).map((s) => (
            <div key={s.key} className="scenario-card">
              <div className="ico">{s.icon}</div>
              <h4>{s.title}</h4>
              <p>{s.desc}</p>
              <Btn size="sm" variant={results[s.key] ? 'ghost' : 'primary'} disabled={running !== null}
                onClick={() => run(s.key)}>
                {running === s.key ? '执行中…' : results[s.key] ? '▶ 再次运行' : '▶ 运行剧本'}
              </Btn>
            </div>
          ))}
        </div>
      )}

      {Object.values(results).map((res) => (
        <Card key={res.key} title={`${res.title}`} extra={
          <span className={`pill ${res.ok ? 'pill-green' : 'pill-red'}`}>{res.ok ? '规则验证通过' : '存在异常'}</span>
        } className="mb-16">
          <div className="timeline">
            {res.steps.map((st, i) => (
              <div key={i} className={`tl-item tone-${st.tone}`}>
                <div className="tl-title">{st.title}</div>
                <div className="tl-detail">{st.detail}</div>
              </div>
            ))}
          </div>
          <Notice tone={res.ok ? 'success' : 'blocked'} >结论：{res.summary}</Notice>
        </Card>
      ))}

      <Card title="推荐体验路径（用不同账号登录）">
        <div className="grid grid-2">
          <div className="small" style={{ display: 'grid', gap: 8 }}>
            <div>1️⃣ <b>lin / demo1234</b>：查看林晓主案例（800 旅店→认 600、B 行补证、净额 300 台账），并可在报销单详情尝试争票/补证/还款。</div>
            <div>2️⃣ <b>zhou</b>：行程审批中尝试批准本人「集团巡检」单 → 应被 403 拦截；审批林晓/何静行程。</div>
            <div>3️⃣ <b>li</b>：运行「经理更换」剧本后，李海涛审批何静咸阳行程；查看孙鹏/郑凯团队。</div>
            <div>4️⃣ <b>chen</b>：财务复核队列核定新行、结算、关单、对郑凯案例发起事后否认。</div>
            <div>5️⃣ <b>wang</b>：出纳执行放款/净额付款；对何静丢失回执的未知还款两次查询至到账；处理追偿款。</div>
            <div>6️⃣ <b>he</b>：查看应还差额 140 与待还入口；<b>zheng</b>：查看追偿与还款；<b>admin</b>：组织变更与重置。</div>
            <div>7️⃣ <b>zhao（赵敏，部门助理）</b>：受托工作台只见裁剪票面（无私人金额/完整卡号），提交 760 建议或缺材料问题；再用 <b>lin</b> 在「受托申报」页看 760 与本人 720 并列冲突、拒绝/采纳、逐票核实后本人声明提交。</div>
          </div>
        </div>
      </Card>
    </div>
  )
}
