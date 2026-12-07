import { useMemo, useState } from 'react'
import { api, fmtMoney, fmtDateTime } from '../api'
import { Card, Notice, Select, Loading } from '../components/ui'
import { useApi as useApiHook } from '../hooks'
import type { LedgerEntry } from '../types'

interface Balance { account: string; name: string; debit_minus_credit_cents: number; debit_minus_credit_yuan: string }

export default function LedgerPage() {
  const balances = useApiHook(() => api.get<{ balances: Balance[]; trial_balance: { debit_total_cents: number; credit_total_cents: number; balanced: boolean } }>('/api/ledger/balances'), [])
  const entries = useApiHook(() => api.get<{ entries: LedgerEntry[] }>('/api/ledger/entries?limit=1000'), [])
  const [account, setAccount] = useState('')

  const allEntries = entries.data?.entries ?? []
  const shown = useMemo(() => account ? allEntries.filter((e) => e.account === account || e.account.startsWith(account + ':')) : allEntries, [allEntries, account])
  const tb = balances.data?.trial_balance

  return (
    <div>
      {tb && (
        <Notice tone={tb.balanced ? 'success' : 'blocked'}>
          试算平衡：借方合计 <b>{fmtMoney(tb.debit_total_cents)}</b> ＝ 贷方合计 <b>{fmtMoney(tb.credit_total_cents)}</b>
          {tb.balanced ? ' ✅（所有事件借贷平衡，余额均由分录实时汇总）' : ' ❌'}
        </Notice>
      )}

      <Card title="账户余额（借−贷净额；资产/费用为借方余额，负债/权益方向相反）">
        {balances.loading ? <Loading /> : (
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th>账户</th><th>名称</th><th className="num">借−贷（分）</th><th className="num">金额</th></tr></thead>
              <tbody>
                {(balances.data?.balances ?? []).map((b) => (
                  <tr key={b.account}>
                    <td className="mono">{b.account}</td>
                    <td>{b.name}</td>
                    <td className="num mono">{b.debit_minus_credit_cents}</td>
                    <td className="num"><b className={b.debit_minus_credit_cents > 0 ? 'amt-debit' : b.debit_minus_credit_cents < 0 ? 'amt-credit' : ''}>{fmtMoney(Math.abs(b.debit_minus_credit_cents))}</b></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card title="分录流水（事实台账，只追加不改写）"
        extra={
          <Select value={account} onChange={(e) => setAccount(e.target.value)} style={{ width: 260 }}>
            <option value="">全部账户</option>
            {(balances.data?.balances ?? []).map((b) => <option key={b.account} value={b.account}>{b.name}（{b.account}）</option>)}
          </Select>
        }>
        {entries.loading ? <Loading /> : (
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th>时间</th><th>事件键</th><th>账户</th><th>摘要</th><th className="num">借</th><th className="num">贷</th></tr></thead>
              <tbody>
                {shown.slice(0, 300).map((e) => (
                  <tr key={e.id}>
                    <td className="nowrap small">{fmtDateTime(e.occurred_at)}</td>
                    <td className="mono small">{e.event_key}</td>
                    <td className="small ledger-account">{e.account_name ?? e.account}</td>
                    <td className="small" style={{ maxWidth: 380 }}>{e.memo}</td>
                    <td className="num amt-debit">{e.direction === 'debit' ? fmtMoney(e.amount_cents) : ''}</td>
                    <td className="num amt-credit">{e.direction === 'credit' ? fmtMoney(e.amount_cents) : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  )
}
