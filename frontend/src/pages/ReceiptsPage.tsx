import { useEffect, useState } from 'react'
import { api, fmtMoney, fmtDate, KIND_LABEL, ApiError } from '../api'
import { Btn, Card, ErrorBox, Field, Input, Modal, Notice, Pill, Select, Textarea, useToast, Loading, Empty } from '../components/ui'
import { useApi } from '../hooks'
import type { Receipt } from '../types'

interface Sample {
  key: string
  label: string
  receipt: any
  suggested_line?: any
  supplement_hint?: string
}

export default function ReceiptsPage() {
  const toast = useToast()
  const { data, loading, reload } = useApi(() => api.get<{ receipts: Receipt[] }>('/api/receipts'), [])
  const samples = useApi(() => api.get<{ samples: Sample[] }>('/api/meta/sample-receipts'), [])
  const [open, setOpen] = useState(false)
  const [detail, setDetail] = useState<Receipt | null>(null)
  const [prefill, setPrefill] = useState<any>(null)

  useEffect(() => { if (prefill) setOpen(true) }, [prefill])

  const receipts = data?.receipts ?? []

  return (
    <div>
      <Card title="票据库 · 原票据身份与结构化样例（不做 OCR）"
        extra={<Btn onClick={() => { setPrefill(null); setOpen(true) }}>＋ 登记票据</Btn>}>
        <Notice tone="info">
          票据身份 = 票据号码 + 开票方 + 文件内容指纹。<b>电子文件改名/另存不会生成新票</b>（同内容哈希自动归并并追加文件名别名）；
          一张票存在有效占用时，其他报销单不能重复认领。
        </Notice>
        {loading ? <Loading /> : receipts.length === 0 ? <Empty text="暂无票据" /> : (
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr>
                <th>票据身份</th><th>类型</th><th>开票方/标题</th><th className="num">原票总额</th>
                <th>服务期间</th><th>文件名/别名</th><th>占用状态</th><th></th>
              </tr></thead>
              <tbody>
                {receipts.map((r) => (
                  <tr key={r.id} className="clickable" onClick={() => setDetail(r)}>
                    <td className="mono">{r.receipt_no}</td>
                    <td><Pill status="gray" text={KIND_LABEL[r.kind] ?? r.kind} /></td>
                    <td><b>{r.issuer}</b><div className="small muted">{r.title}</div></td>
                    <td className="num"><b>{fmtMoney(r.total_cents)}</b></td>
                    <td className="nowrap small">{r.service_start ? `${fmtDate(r.service_start)} ~ ${fmtDate(r.service_end)}` : <span className="pill pill-orange">缺期间</span>}</td>
                    <td className="small" style={{ maxWidth: 200 }}>
                      <div className="mono">{r.file_name || '—'}</div>
                      {r.file_aliases?.length > 0 && <div className="muted">别名 ×{r.file_aliases.length}</div>}
                    </td>
                    <td>{r.occupancy
                      ? <Pill status="blue" text={`占用：${r.occupancy.report_code}`} />
                      : <Pill status="green" text="未占用" />}</td>
                    <td><Btn size="sm" variant="ghost">详情</Btn></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* 结构化样例快捷区 */}
      <Card title="结构化票据样例（点击载入登记表，可直接用于费用行）">
        {samples.loading ? <Loading /> : (
          <div className="grid grid-3">
            {(samples.data?.samples ?? []).map((s) => (
              <div key={s.key} className="scenario-card" style={{ boxShadow: 'none', border: '1px dashed var(--border)' }}>
                <div className="small" style={{ fontWeight: 700 }}>{s.label}</div>
                <div className="mono small muted">{s.receipt.receipt_no} · {fmtMoney(s.receipt.total_cents)}</div>
                <Btn size="sm" variant="ghost" onClick={() => { setPrefill(s.receipt); toast.push({ type: 'info', text: '已载入样例字段，请确认后登记' }) }}>
                  载入并登记
                </Btn>
              </div>
            ))}
          </div>
        )}
      </Card>

      {open && <ReceiptFormModal initial={prefill} onClose={() => setOpen(false)} onSaved={(created, reason) => {
        setOpen(false); reload()
        toast.push({ type: created ? 'success' : 'info', text: created ? '票据登记成功' : `命中去重（${reason}）：未生成新票据` })
      }} />}
      {detail && <ReceiptDetailModal receipt={detail} onClose={() => setDetail(null)} />}
    </div>
  )
}

function ReceiptFormModal({ initial, onClose, onSaved }: {
  initial: any | null; onClose: () => void; onSaved: (created: boolean, reason: string) => void
}) {
  const [f, setF] = useState({
    receipt_no: initial?.receipt_no ?? '', issuer: initial?.issuer ?? '', kind: initial?.kind ?? 'other',
    title: initial?.title ?? '', total_yuan: initial ? (initial.total_cents / 100).toString() : '',
    service_start: initial?.service_start ?? '', service_end: initial?.service_end ?? '',
    period_evidence: initial?.period_evidence ?? '', file_name: initial?.file_name ?? '',
    file_content: '', sample: initial?.sample ? JSON.stringify(initial.sample, null, 2) : '',
  })
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const set = (k: string, v: string) => setF((p) => ({ ...p, [k]: v }))

  async function submit() {
    setErr(null)
    if (!f.receipt_no.trim()) { setErr(new ApiError(400, { error: { code: 'v', message: '请填写原票据号码/身份' } })); return }
    const totalCents = Math.round(Number(f.total_yuan || 0) * 100)
    if (totalCents <= 0) { setErr(new ApiError(400, { error: { code: 'v', message: '票据总额必须大于 0（元）' } })); return }
    let sample: any = {}
    if (f.sample.trim()) { try { sample = JSON.parse(f.sample) } catch { setErr(new ApiError(400, { error: { code: 'v', message: '结构化样例 JSON 格式错误' } })); return } }
    setBusy(true)
    try {
      const r = await api.post<{ created: boolean; dedup_reason: string }>('/api/receipts', {
        receipt_no: f.receipt_no, issuer: f.issuer, kind: f.kind, title: f.title,
        total_cents: totalCents,
        service_start: f.service_start || null, service_end: f.service_end || null,
        period_evidence: f.period_evidence, file_name: f.file_name,
        file_content: f.file_content || undefined, sample,
      })
      onSaved(r.created, r.dedup_reason)
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }

  return (
    <Modal open onClose={onClose} title="登记票据（结构化，无需 OCR）" wide>
      <div className="form-row-3">
        <Field label="票据号码/原身份" required><Input value={f.receipt_no} onChange={(e) => set('receipt_no', e.target.value)} placeholder="如 HOTEL-XA-FOLIO-088" /></Field>
        <Field label="开票方"><Input value={f.issuer} onChange={(e) => set('issuer', e.target.value)} /></Field>
        <Field label="票据类型">
          <Select value={f.kind} onChange={(e) => set('kind', e.target.value)}>
            {Object.entries(KIND_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
        </Field>
      </div>
      <div className="form-row">
        <Field label="标题"><Input value={f.title} onChange={(e) => set('title', e.target.value)} /></Field>
        <Field label="原票实付总额（元）" required><Input type="number" step="0.01" value={f.total_yuan} onChange={(e) => set('total_yuan', e.target.value)} /></Field>
      </div>
      <div className="form-row">
        <Field label="服务开始日期"><Input type="date" value={f.service_start} onChange={(e) => set('service_start', e.target.value)} /></Field>
        <Field label="服务结束日期"><Input type="date" value={f.service_end} onChange={(e) => set('service_end', e.target.value)} /></Field>
      </div>
      <Field label="期间依据说明（如逐晚明细/行程单）"><Input value={f.period_evidence} onChange={(e) => set('period_evidence', e.target.value)} /></Field>
      <div className="form-row">
        <Field label="电子文件名"><Input value={f.file_name} onChange={(e) => set('file_name', e.target.value)} placeholder="如 西安酒店账单_088.pdf" /></Field>
        <Field label="模拟文件内容（用于内容指纹/改名去重，可留空）">
          <Input value={f.file_content} onChange={(e) => set('file_content', e.target.value)} placeholder="粘贴任意文本；相同内容改名即判定同票" />
        </Field>
      </div>
      <Field label="结构化票据样例（JSON，可选）">
        <Textarea className="mono" style={{ minHeight: 120 }} value={f.sample} onChange={(e) => set('sample', e.target.value)} placeholder='{"nights":[...]}' />
      </Field>
      {err ? <ErrorBox error={err} /> : null}
      <div className="flex justify-between mt-16">
        <Btn variant="ghost" onClick={onClose}>取消</Btn>
        <Btn onClick={submit} disabled={busy}>{busy ? '登记中…' : '登记票据'}</Btn>
      </div>
    </Modal>
  )
}

function ReceiptDetailModal({ receipt, onClose }: { receipt: Receipt; onClose: () => void }) {
  return (
    <Modal open onClose={onClose} title={`票据详情 · ${receipt.receipt_no}`} wide>
      <dl className="kv-grid">
        <div className="kv"><dt>开票方</dt><dd>{receipt.issuer}</dd></div>
        <div className="kv"><dt>类型</dt><dd>{KIND_LABEL[receipt.kind] ?? receipt.kind}</dd></div>
        <div className="kv"><dt>原票总额</dt><dd>{fmtMoney(receipt.total_cents)}</dd></div>
        <div className="kv"><dt>服务期间</dt><dd>{receipt.service_start ? `${fmtDate(receipt.service_start)} ~ ${fmtDate(receipt.service_end)}` : '未登记（缺期间依据）'}</dd></div>
        <div className="kv"><dt>当前文件名</dt><dd className="mono">{receipt.file_name || '—'}</dd></div>
        <div className="kv"><dt>内容指纹</dt><dd className="mono small">{receipt.content_sha256?.slice(0, 24)}…</dd></div>
      </dl>
      {receipt.file_aliases?.length > 0 && (
        <Card title="文件名别名（改名历史，均指向同一票据）" className="mt-12">
          <div className="flex flex-wrap gap-8">{receipt.file_aliases.map((a) => <Pill key={a} status="gray" text={a} />)}</div>
        </Card>
      )}
      {receipt.occupancy && (
        <Notice tone="warn" >有效占用：报销单 <b>{receipt.occupancy.report_code}</b> 的费用行 #{receipt.occupancy.line_id}（{receipt.occupancy.employee_name}，状态 {receipt.occupancy.line_status}）。</Notice>
      )}
      {receipt.sample && Object.keys(receipt.sample).length > 0 && (
        <Card title="结构化票据样例" className="mt-12">
          <pre className="mono small" style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{JSON.stringify(receipt.sample, null, 2)}</pre>
        </Card>
      )}
      <div className="flex justify-end mt-16"><Btn variant="ghost" onClick={onClose}>关闭</Btn></div>
    </Modal>
  )
}
