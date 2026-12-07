// 统一 API 客户端：令牌存 localStorage，错误抛出带 code/message 的 ApiError。
import type { ApiErrorBody } from './types'

const TOKEN_KEY = 'hj_travel_token'
const USER_KEY = 'hj_travel_user'

export const tokenStore = {
  get(): string | null {
    return localStorage.getItem(TOKEN_KEY)
  },
  set(token: string) {
    localStorage.setItem(TOKEN_KEY, token)
  },
  clear() {
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(USER_KEY)
  },
  getUser(): any | null {
    const raw = localStorage.getItem(USER_KEY)
    return raw ? JSON.parse(raw) : null
  },
  setUser(u: any) {
    localStorage.setItem(USER_KEY, JSON.stringify(u))
  },
}

export class ApiError extends Error {
  status: number
  code: string
  details: any
  constructor(status: number, body: ApiErrorBody | string) {
    const e = typeof body === 'string' ? { error: { code: 'error', message: body } } : body
    super(e?.error?.message || `请求失败（${status}）`)
    this.status = status
    this.code = e?.error?.code || 'error'
    this.details = e?.error?.details
  }
}

async function request<T = any>(method: string, path: string, body?: any): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  const token = tokenStore.get()
  if (token) headers.Authorization = `Bearer ${token}`
  const res = await fetch(path, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })
  const text = await res.text()
  let data: any = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = text
  }
  if (!res.ok) {
    throw new ApiError(res.status, data || `HTTP ${res.status}`)
  }
  return data as T
}

export const api = {
  get: <T = any>(path: string) => request<T>('GET', path),
  post: <T = any>(path: string, body?: any) => request<T>('POST', path, body ?? {}),
  put: <T = any>(path: string, body?: any) => request<T>('PUT', path, body ?? {}),
  del: <T = any>(path: string) => request<T>('DELETE', path),
}

// 金额输入：元字符串 -> 整数分（与后端 parse_cents_payload 一致，含千分位）
export function yuanToCents(v: string | number): number {
  if (typeof v === 'number') return Math.round(v * 100)
  const s = v.trim().replace(/,/g, '').replace(/[￥¥]/g, '')
  if (!s) return 0
  const neg = s.startsWith('-')
  const [intPart, frac = ''] = s.replace('-', '').split('.')
  const cents = Number(intPart || '0') * 100 + Number((frac + '00').slice(0, 2))
  return neg ? -cents : cents
}

export function centsToYuan(c: number | null | undefined): string {
  if (c === null || c === undefined) return '—'
  const sign = c < 0 ? '-' : ''
  const n = Math.abs(c)
  return `${sign}${Math.floor(n / 100)}.${String(n % 100).padStart(2, '0')}`
}

export function fmtMoney(c: number | null | undefined): string {
  if (c === null || c === undefined) return '—'
  const sign = c < 0 ? '-' : ''
  const n = Math.abs(c)
  const yuan = Math.floor(n / 100).toLocaleString('zh-CN')
  return `${sign}¥${yuan}.${String(n % 100).padStart(2, '0')}`
}

export function fmtDateTime(s?: string | null): string {
  if (!s) return '—'
  return s.replace('T', ' ').slice(0, 16)
}

export function fmtDate(s?: string | null): string {
  if (!s) return '—'
  return s.slice(0, 10)
}

export const STATUS_LABEL: Record<string, { text: string; cls: string }> = {
  draft: { text: '草稿', cls: 'gray' },
  submitted: { text: '已提交/待处理', cls: 'blue' },
  approving: { text: '审批中', cls: 'blue' },
  approved: { text: '已批准/已核定', cls: 'green' },
  rejected: { text: '已驳回', cls: 'red' },
  cancelled: { text: '已取消', cls: 'gray' },
  completed: { text: '已完成', cls: 'green' },
  needs_supplement: { text: '待补证', cls: 'orange' },
  verified: { text: '核定完成待结算', cls: 'purple' },
  settling: { text: '结算中', cls: 'blue' },
  settled: { text: '已结算待关单', cls: 'teal' },
  closed: { text: '已关单', cls: 'green' },
  returned: { text: '退回补证', cls: 'orange' },
  denied: { text: '事后否认', cls: 'red' },
  disbursed: { text: '已到账', cls: 'green' },
  open: { text: '待处理', cls: 'orange' },
  awaiting_payment: { text: '待付款', cls: 'orange' },
  awaiting_repayment: { text: '待员工还款', cls: 'orange' },
  pending: { text: '待执行', cls: 'orange' },
  succeeded: { text: '成功到账', cls: 'green' },
  failed: { text: '失败', cls: 'red' },
  unknown: { text: '结果未知', cls: 'orange' },
  partially_repaid: { text: '部分追回', cls: 'orange' },
  repaid: { text: '已追回', cls: 'green' },
  // 受托申报
  active: { text: '授权有效', cls: 'green' },
  revoked: { text: '已撤权', cls: 'red' },
  expired: { text: '已到期', cls: 'gray' },
  accepted: { text: '已采纳', cls: 'green' },
  answered: { text: '已答复', cls: 'teal' },
  superseded: { text: '被新建议取代', cls: 'gray' },
  obsolete: { text: '依据已失效', cls: 'gray' },
  conflict: { text: '并列冲突', cls: 'red' },
  none: { text: '无冲突', cls: 'green' },
}

export function statusPill(status: string) {
  const m = STATUS_LABEL[status] || { text: status, cls: 'gray' }
  return m
}

export const ROLE_LABEL: Record<string, string> = {
  employee: '员工',
  manager: '直属经理',
  finance: '财务复核',
  cashier: '出纳',
  admin: '管理员',
  assistant: '部门助理',
}

export const PAYER_LABEL: Record<string, string> = {
  self: '员工本人支付',
  company: '公司直接支付',
  third_party: '他人代付',
}

export const KIND_LABEL: Record<string, string> = {
  hotel: '住宿',
  taxi: '交通/出租车',
  train: '火车/高铁',
  meal: '餐饮',
  flight: '机票',
  other: '其他',
}
