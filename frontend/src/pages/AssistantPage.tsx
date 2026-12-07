import { useState } from 'react'
import { api, centsToYuan, fmtDateTime, fmtDate, yuanToCents, KIND_LABEL, ApiError } from '../api'
import {
  Btn, Card, Empty, ErrorBox, Field, Input, Loading, Modal, Notice, Pill, Select, Textarea, useToast,
} from '../components/ui'
import { useApi } from '../hooks'
import type { Delegation, AssistantSuggestion, CroppedReceipt } from '../types'

/**
 * 部门助理受托工作台：
 * - 只显示逐单授权范围内、经服务端裁剪后的票面与员工稿（私人消费行/完整卡号不下发）；
 * - 助理只能提交独立建议或缺材料问题，不能直接改员工稿、不能声明/批准/借款/改账户；
 * - 撤权/到期/离职后停止新材料下发，已有建议受限保留。
 */
export default function AssistantPage() {
  const toast = useToast()
  const ws = useApi(() => api.get<{ delegations: Delegation[] }>('/api/assistant/workspace'), [])
  const [suggestFor, setSuggestFor] = useState<{ dlg: Delegation; receipt?: CroppedReceipt } | null>(null)
  const [questionFor, setQuestionFor] = useState<{ dlg: Delegation; receipt?: CroppedReceipt } | null>(null)
  const [openId, setOpenId] = useState<number | null>(null)

  if (ws.loading) return <Loading />
  const delegations = ws.data?.delegations ?? []

  return (
    <div>
      <div className="doc-banner">
        <div style={{ fontSize: 32 }}>🤝</div>
        <div className="grow">
          <h2>受托整理工作台（建议制）</h2>
          <p>
            你只能在员工逐单授权范围内整理：草稿分类、公务范围关联、提出缺材料问题。
            服务端已按下发字段白名单裁剪票面与付款依据——<b>私人消费行金额、完整卡号与其他单据内容不会到达本页面</b>。
            你的修改以「建议」形式提交，员工本人核实裁决后才生效；你不能作真实性声明、经理批准、领取借款或修改收款账户。
          </p>
        </div>
      </div>

      {delegations.length === 0 && <Empty text="当前没有受托授权。请员工在「受托申报」页把报销单委托给你。" />}

      <div className="grid" style={{ gap: 14 }}>
        {delegations.map((d) => {
          const open = openId === d.id
          const stopped = d.materials_stopped
          return (
            <Card key={d.id}>
              <div className="flex items-center gap-12 flex-wrap">
                <div className="grow">
                  <div className="flex items-center gap-8 flex-wrap">
                    <h3 style={{ fontSize: 15 }} className="mono">{d.code}</h3>
                    <Pill status={d.status} />
                    {stopped && <Pill status="red" text="已停止取材料/提交" />}
                    {d.pending_suggestions ? <Pill status="orange" text={`待员工处理 ${d.pending_suggestions}`} /> : null}
                  </div>
                  <div className="small muted mt-8">
                    委托人 <b>{d.employee?.name ?? '—'}</b>（{d.employee?.department}） · 报销单 {d.report?.code}「{d.report?.title}」 ·
                    行程 {d.trip?.code}（{fmtDate(d.trip?.start_date)} ~ {fmtDate(d.trip?.end_date)}） · 到期 {fmtDateTime(d.expires_at)}
                  </div>
                  {d.status === 'revoked' && d.revoke_reason && (
                    <div className="small mt-8" style={{ color: 'var(--red)' }}>撤权原因：{d.revoke_reason}（已有建议作为受限记录保留，不恢复旧会话）</div>
                  )}
                </div>
                <div className="flex gap-8">
                  <Btn size="sm" variant="ghost" onClick={() => setOpenId(open ? null : d.id)}>
                    {open ? '收起' : `查看授权材料（${d.receipts?.length ?? 0} 票）`}
                  </Btn>
                  {!stopped && (
                    <>
                      <Btn size="sm" onClick={() => setSuggestFor({ dlg: d })}>＋ 代整理建议</Btn>
                      <Btn size="sm" variant="warn" onClick={() => setQuestionFor({ dlg: d })}>❓ 缺材料提问</Btn>
                    </>
                  )}
                </div>
              </div>

              {open && (
                <div className="mt-12">
                  <Notice tone="info">
                    本单授权可见字段：票面 {d.visible_receipt_fields?.join('、')}；员工稿 {d.visible_line_fields?.join('、')}。
                    私人消费拆分、财务核定、补证附件等不在下发范围。
                  </Notice>
                  {stopped && <Notice tone="blocked">授权已终止，服务端不再下发任何新材料；以下为终止前最后一次可见的裁剪快照。</Notice>}

                  <h4 style={{ margin: '10px 0 8px' }}>票面材料（服务端裁剪后）</h4>
                  <div className="table-wrap">
                    <table className="tbl">
                      <thead><tr><th>票据</th><th>开票方/种类</th><th className="num">票面总额</th><th>服务期间</th><th>结构化票面/付款依据</th></tr></thead>
                      <tbody>
                        {d.receipts?.map((r) => (
                          <tr key={r.id}>
                            <td className="mono small">{r.receipt_no}<div className="muted">{r.title}</div></td>
                            <td className="small">{r.issuer}<div className="muted">{r.kind ? KIND_LABEL[r.kind] : ''}</div></td>
                            <td className="num">{r.total_cents != null ? `¥${centsToYuan(r.total_cents)}` : '—'}</td>
                            <td className="small nowrap">{r.service_start ? `${fmtDate(r.service_start)} ~ ${fmtDate(r.service_end ?? r.service_start)}` : '未载明'}</td>
                            <td className="small" style={{ maxWidth: 360 }}>
                              <pre className="mono" style={{ margin: 0, whiteSpace: 'pre-wrap', fontSize: 11.5, background: 'var(--gray-soft)', padding: 8, borderRadius: 8 }}>
                                {JSON.stringify(r.sample ?? {}, null, 2)}
                              </pre>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  <h4 style={{ margin: '14px 0 8px' }}>员工草稿（私人金额已在服务端剔除）</h4>
                  {d.lines && d.lines.length > 0 ? (
                    <div className="table-wrap">
                      <table className="tbl">
                        <thead><tr><th>#</th><th>分类/用途</th><th className="num">公务金额</th><th>付款人</th><th>期间依据/付款依据</th></tr></thead>
                        <tbody>
                          {d.lines.map((l) => (
                            <tr key={l.id}>
                              <td>{l.seq}</td>
                              <td className="small"><b>{l.category}</b><div className="muted">{l.description}</div></td>
                              <td className="num">{l.business_cents != null ? `¥${centsToYuan(l.business_cents)}` : '—'}
                                <div className="pill pill-gray" style={{ marginTop: 4 }}>私人拆分：不可见</div></td>
                              <td className="small">{l.payer_type === 'third_party' ? `他人代付（${l.payer_name}）` : l.payer_type === 'company' ? '公司直付' : '本人支付'}</td>
                              <td className="small" style={{ maxWidth: 320 }}>
                                <div>{l.period_basis || '—'}</div>
                                {l.payment_evidence && <div className="muted mt-8">付款依据：{l.payment_evidence}</div>}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : <Empty text="员工尚未建立费用行，你可以先就票据提出代整理建议，员工采纳时自动建行。" />}

                  <DelegationSuggestions dlg={d} />
                </div>
              )}
            </Card>
          )
        })}
      </div>

      {suggestFor && (
        <SuggestionModal dlg={suggestFor.dlg} defaultReceipt={suggestFor.receipt} onClose={() => setSuggestFor(null)}
          onSaved={() => { setSuggestFor(null); ws.reload(); toast.push({ type: 'success', text: '代整理建议已提交，等待员工本人核实裁决' }) }} />
      )}
      {questionFor && (
        <QuestionModal dlg={questionFor.dlg} defaultReceipt={questionFor.receipt} onClose={() => setQuestionFor(null)}
          onSaved={() => { setQuestionFor(null); ws.reload(); toast.push({ type: 'success', text: '缺材料问题已发送给员工' }) }} />
      )}
    </div>
  )
}

function DelegationSuggestions({ dlg }: { dlg: Delegation }) {
  const detail = useApi(() => api.get<{ delegation: Delegation & { suggestions: AssistantSuggestion[] } }>(
    `/api/assistant/delegations/${dlg.id}`), [dlg.id])
  const items = detail.data?.delegation.suggestions ?? []
  if (items.length === 0) return <div className="small muted mt-12">本单还没有你提交的建议/问题。</div>
  return (
    <div className="mt-12">
      <h4 style={{ marginBottom: 8 }}>我提交的建议与问题（独立于员工稿，不直接覆盖）</h4>
      <div className="grid" style={{ gap: 8 }}>
        {items.map((s) => (
          <div key={s.id} className="card" style={{ boxShadow: 'none', marginBottom: 0 }}>
            <div className="card-body" style={{ padding: 12 }}>
              <div className="flex items-center gap-8 flex-wrap">
                <b className="mono small">#{s.id} {s.kind === 'question' ? '❓ 缺材料问题' : '📝 代整理建议'}</b>
                <span className="mono small muted">{s.receipt_no}</span>
                <Pill status={s.status} />
                {s.status === 'pending' && <Pill status={s.conflict_state} text={s.conflict_state === 'conflict' ? '员工稿已变：并列冲突' : '员工稿未变'} />}
                <span className="small muted grow" style={{ textAlign: 'right' }}>{fmtDateTime(s.created_at)}</span>
              </div>
              {s.kind === 'line_draft' ? (
                <div className="small mt-8">
                  建议：{s.payload.category} · {s.payload.description} · 票面实付 ¥{centsToYuan(s.payload.paid_cents ?? 0)} ·
                  公务 <b>¥{centsToYuan(s.payload.business_cents ?? 0)}</b>（私人部分由员工本人处理，助理不可见）
                  {s.payload.note && <div className="muted">说明：{s.payload.note}</div>}
                  {s.base_snapshot && (
                    <div className="muted mt-8">
                      据以整理的员工稿原值：实付 ¥{centsToYuan(s.base_snapshot.paid_cents)}、公务 ¥{centsToYuan(s.base_snapshot.business_cents)}、
                      付款依据 {s.base_snapshot.payment_evidence ? '已记录' : '空'}
                    </div>
                  )}
                </div>
              ) : (
                <div className="small mt-8">问题：{s.payload.question}
                  {s.payload.answer && <div className="mt-8" style={{ color: 'var(--green)' }}>员工答复：{s.payload.answer}</div>}
                </div>
              )}
              {s.employee_decision_note && <div className="small mt-8" style={{ color: 'var(--purple)' }}>员工裁决说明：{s.employee_decision_note}</div>}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

function SuggestionModal({ dlg, defaultReceipt, onClose, onSaved }: {
  dlg: Delegation; defaultReceipt?: CroppedReceipt; onClose: () => void; onSaved: () => void
}) {
  const receipts = dlg.receipts ?? []
  const [receiptId, setReceiptId] = useState(defaultReceipt?.id ?? receipts[0]?.id ?? 0)
  const [category, setCategory] = useState('住宿费')
  const [desc, setDesc] = useState('')
  const [paidYuan, setPaidYuan] = useState('')
  const [bizYuan, setBizYuan] = useState('')
  const [periodBasis, setPeriodBasis] = useState('')
  const [evidence, setEvidence] = useState('')
  const [note, setNote] = useState('')
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const rc = receipts.find((x) => x.id === receiptId)
  const paid = yuanToCents(paidYuan); const biz = yuanToCents(bizYuan)
  const valid = receiptId > 0 && paid > 0 && biz >= 0 && biz <= paid

  async function submit() {
    setErr(null); setBusy(true)
    try {
      await api.post(`/api/assistant/delegations/${dlg.id}/suggestions`, {
        receipt_id: receiptId, category, description: desc, payer_type: 'self', payer_name: '',
        paid_cents: paid, business_cents: biz, private_cents: paid - biz,
        service_start: rc?.service_start ?? null, service_end: rc?.service_end ?? null,
        period_basis: periodBasis, payment_evidence: evidence, note,
      })
      onSaved()
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }

  return (
    <Modal open onClose={onClose} title={`代整理建议 · ${dlg.code}`} wide>
      <Notice tone="warn">
        本操作只生成一条<b>独立建议</b>，不会直接修改员工稿；员工稿已变时会与你的建议并列冲突，由员工本人裁决（不存在“最后保存者赢”）。
        私人消费金额对你不可见，私人拆分由服务端按 票面−公务 推导并提示员工复核。
      </Notice>
      <Field label="选择授权票据" required>
        <Select value={receiptId} onChange={(e) => {
          const id = Number(e.target.value); setReceiptId(id)
          const r = receipts.find((x) => x.id === id)
          if (r?.total_cents) { setPaidYuan(centsToYuan(r.total_cents)); setBizYuan(centsToYuan(r.total_cents)) }
        }}>
          {receipts.map((r) => <option key={r.id} value={r.id}>{r.receipt_no} · {r.title} · 票面 {r.total_cents != null ? centsToYuan(r.total_cents) : '—'} 元</option>)}
        </Select>
      </Field>
      <div className="form-row">
        <Field label="草稿公务分类"><Input value={category} onChange={(e) => setCategory(e.target.value)} /></Field>
        <Field label="公务范围关联说明"><Input value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="如：两晚房费属批准公务范围" /></Field>
      </div>
      <div className="form-row-3">
        <Field label="票面实付（元）" required><Input type="number" step="0.01" value={paidYuan} onChange={(e) => setPaidYuan(e.target.value)} /></Field>
        <Field label="其中公务金额（元）" required><Input type="number" step="0.01" value={bizYuan} onChange={(e) => setBizYuan(e.target.value)} /></Field>
        <Field label="校验">
          <div className="input" style={{ borderColor: valid ? 'var(--green)' : 'var(--red)', color: valid ? 'var(--green)' : 'var(--red)', fontWeight: 700, alignContent: 'center' }}>
            {valid ? '✓ 公务≤实付' : '公务须在 0~实付'}
          </div>
        </Field>
      </div>
      <Field label="服务期间依据"><Textarea value={periodBasis} onChange={(e) => setPeriodBasis(e.target.value)} placeholder="如：结账单逐晚明细/12306 客票日期" /></Field>
      <Field label="付款依据（支付凭证/流水；完整卡号服务端会自动裁剪）"><Input value={evidence} onChange={(e) => setEvidence(e.target.value)} placeholder="如：微信支付凭证 WX-xxx 扣款记录" /></Field>
      <Field label="给员工的核票说明"><Textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder="如：核票发现房费应为每晚380，建议剔除私人消费" /></Field>
      {err ? <ErrorBox error={err} /> : null}
      <div className="flex justify-between mt-16">
        <Btn variant="ghost" onClick={onClose}>取消</Btn>
        <Btn disabled={!valid || busy} onClick={submit}>{busy ? '提交中…' : '提交代整理建议'}</Btn>
      </div>
    </Modal>
  )
}

function QuestionModal({ dlg, defaultReceipt, onClose, onSaved }: {
  dlg: Delegation; defaultReceipt?: CroppedReceipt; onClose: () => void; onSaved: () => void
}) {
  const receipts = dlg.receipts ?? []
  const [receiptId, setReceiptId] = useState(defaultReceipt?.id ?? receipts[0]?.id ?? 0)
  const [question, setQuestion] = useState('')
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  async function submit() {
    setErr(null); setBusy(true)
    try {
      await api.post(`/api/assistant/delegations/${dlg.id}/questions`, { receipt_id: receiptId, question })
      onSaved()
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }
  return (
    <Modal open onClose={onClose} title={`缺材料提问 · ${dlg.code}`}>
      <Notice tone="info">只能就授权票据提出缺材料问题；员工答复前该票处于未决状态，不能进入正式申报。</Notice>
      <Field label="票据" required>
        <Select value={receiptId} onChange={(e) => setReceiptId(Number(e.target.value))}>
          {receipts.map((r) => <option key={r.id} value={r.id}>{r.receipt_no} · {r.title}</option>)}
        </Select>
      </Field>
      <Field label="缺什么材料/依据" required>
        <Textarea value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="如：整笔扣款含私人消费，请补充对应付款记录说明" />
      </Field>
      {err ? <ErrorBox error={err} /> : null}
      <div className="flex justify-end gap-8 mt-16">
        <Btn variant="ghost" onClick={onClose}>取消</Btn>
        <Btn variant="warn" disabled={question.trim().length < 2 || busy} onClick={submit}>发送问题</Btn>
      </div>
    </Modal>
  )
}

export { ApiError }
