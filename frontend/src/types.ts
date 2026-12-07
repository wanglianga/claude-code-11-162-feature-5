// 金额一律为整数分（*_cents）；展示用 yuan 字符串由 format.ts 处理。
export type Role = 'employee' | 'manager' | 'finance' | 'cashier' | 'admin' | 'assistant'

export interface UserBrief {
  id: number
  username: string
  name: string
  role: Role
  department: string
  manager_id: number | null
}

export interface ApiErrorBody {
  error: { code: string; message: string; details?: any }
}

export interface Receipt {
  id: number
  receipt_no: string
  issuer: string
  kind: string
  title: string
  total_cents: number
  total_yuan?: string
  service_start: string | null
  service_end: string | null
  period_evidence: string
  file_name: string
  file_aliases: string[]
  content_sha256: string
  sample: any
  registered_by: number
  registered_by_name?: string
  occupancy?: Occupancy | null
}

export interface Occupancy {
  line_id: number
  line_status: string
  report_id: number
  report_code: string
  report_status: string
  employee_id: number
  employee_name: string
}

export interface ExpenseLine {
  id: number
  report_id: number
  seq: number
  receipt_id: number
  category: string
  description: string
  payer_type: 'self' | 'company' | 'third_party'
  payer_name: string
  paid_cents: number
  business_cents: number
  private_cents: number
  recognized_cents: number | null
  status: 'draft' | 'submitted' | 'approved' | 'returned' | 'rejected' | 'denied' | 'cancelled'
  verify_note: string
  verified_by_name?: string
  verified_at?: string | null
  supplement_request: string
  supplement_evidence: string
  supplement_file: string
  returned_at?: string | null
  return_count: number
  denied_reason: string
  denied_at?: string | null
  service_start?: string | null
  service_end?: string | null
  period_basis: string
  payment_evidence?: string
  last_edited_by_name?: string
  last_edit_source?: string
  assistant_filled?: boolean
  employee_verified?: boolean
  employee_verified_at?: string | null
  employee_verify_note?: string
  verification_stale?: boolean
  receipt?: Receipt
}

export interface Trip {
  id: number
  code: string
  employee_id: number
  purpose: string
  destinations: string[]
  start_date: string
  end_date: string
  status: 'draft' | 'submitted' | 'approved' | 'rejected' | 'cancelled' | 'completed'
  scope_note: string
  approved_scope: Record<string, any>
  submitted_manager_id: number | null
  submitted_at?: string
  approved_by_name?: string | null
  approved_at?: string | null
  approve_note: string
  reject_reason: string
  employee?: UserBrief
}

export interface PaymentOrder {
  id: number
  code: string
  direction: 'out' | 'in'
  kind: 'loan_disbursement' | 'net_settlement' | 'repayment' | 'recovery_repayment'
  employee_id: number
  employee_name?: string
  amount_cents: number
  amount_yuan?: string
  status: 'pending' | 'succeeded' | 'failed' | 'unknown'
  account_label: string
  receipt_ref: string
  sim_script: string
  sim_step: number
  query_count: number
  gateway_ref: string
  fail_reason: string
  loan_id?: number | null
  report_id?: number | null
  settlement_id?: number | null
  adjustment_id?: number | null
  created_by_name?: string
  executed_by_name?: string
  executed_at?: string | null
  settled_at?: string | null
  created_at: string
}

export interface Loan {
  id: number
  code: string
  trip_id: number
  employee_id: number
  requested_cents: number
  approved_cents: number | null
  status: 'submitted' | 'approved' | 'disbursed' | 'settled' | 'closed' | 'rejected' | 'cancelled'
  reason: string
  submitted_at: string
  approved_by_name?: string | null
  approved_at?: string | null
  approve_note: string
  reject_reason: string
  employee?: UserBrief
  trip_code?: string
  payments: PaymentOrder[]
  disbursed_cents: number
  repaid_cents: number
  offset_cents: number
  outstanding_cents: number
}

export interface Settlement {
  id: number
  code: string
  report_id: number
  loan_id: number
  recognized_total_cents: number
  loan_balance_cents: number
  offset_cents: number
  net_payable_cents: number
  repayment_due_cents: number
  status: 'open' | 'awaiting_payment' | 'awaiting_repayment' | 'completed'
  created_at: string
  completed_at?: string | null
}

export interface Adjustment {
  id: number
  code: string
  report_id: number
  line_id?: number | null
  employee_id: number
  amount_cents: number
  repaid_cents: number
  outstanding_cents: number
  status: 'open' | 'partially_repaid' | 'repaid'
  reason: string
  evidence: string
  created_by_name?: string
  created_at: string
  resolved_at?: string | null
}

export interface Closure {
  can_close: boolean
  blockers: { code: string; message: string; count?: number }[]
}

export interface Report {
  id: number
  code: string
  employee_id: number
  trip_id: number
  title: string
  status: 'draft' | 'submitted' | 'needs_supplement' | 'verified' | 'settling' | 'settled' | 'closed' | 'cancelled'
  created_at: string
  updated_at: string
  submitted_at?: string | null
  closed_at?: string | null
  reopen_count: number
  employee?: UserBrief
  trip?: Trip
  lines: ExpenseLine[]
  totals: {
    line_count: number
    paid_total: number
    business_total: number
    private_total: number
    recognized_total: number
    open_lines: number
    returned_lines: number
    approved_lines: number
    rejected_lines: number
    denied_lines: number
  }
  settlement?: Settlement | null
  adjustments: Adjustment[]
  payments: PaymentOrder[]
  closure: Closure
  assistant_filled_seqs?: number[]
  verified_line_ids?: number[]
  truth_declaration?: TruthDeclaration | null
  delegations?: {
    id: number
    code: string
    status: string
    assistant_id: number
    assistant_name: string
    expires_at: string
    revoke_reason: string
    revoked_at?: string | null
  }[]
}

export interface LedgerEntry {
  id: number
  event_key: string
  occurred_at: string
  account: string
  account_name?: string
  direction: 'debit' | 'credit'
  amount_cents: number
  ref_type: string
  ref_id?: number | null
  memo: string
}

export interface Scenario {
  key: string
  title: string
  desc: string
  icon: string
}

export interface DemoStep {
  title: string
  detail: string
  tone: 'info' | 'success' | 'warn' | 'blocked' | 'error'
}

export interface DemoResult {
  key: string
  title: string
  ok: boolean
  blocked?: boolean
  steps: DemoStep[]
  summary: string
}

// ---------------------------------------------------------------- 受托申报
export interface AssistantBrief {
  id: number
  username: string
  name: string
  role: 'assistant'
  department: string
  active: number
}

export interface CroppedReceipt {
  id: number
  receipt_no: string
  issuer?: string
  kind?: string
  title?: string
  total_cents?: number
  service_start?: string | null
  service_end?: string | null
  period_evidence?: string
  file_name?: string
  sample?: any
  _cropped?: boolean
  _allowed_fields?: string[]
}

export interface CroppedLine {
  id: number
  seq: number
  receipt_id: number
  category?: string
  description?: string
  business_cents?: number
  payer_type?: string
  payer_name?: string
  service_start?: string | null
  service_end?: string | null
  period_basis?: string
  payment_evidence?: string
  private_cents: null
  _private_cents_hidden: boolean
  _cropped?: boolean
}

export interface SuggestionPayload {
  category?: string
  description?: string
  payer_type?: string
  payer_name?: string
  paid_cents?: number
  business_cents?: number
  private_cents?: number
  service_start?: string | null
  service_end?: string | null
  period_basis?: string
  payment_evidence?: string
  note?: string
  question?: string
  answer?: string
}

export interface AssistantSuggestion {
  id: number
  delegation_id: number
  report_id: number
  receipt_id: number
  line_id: number | null
  kind: 'line_draft' | 'question'
  status: 'pending' | 'accepted' | 'rejected' | 'superseded' | 'obsolete' | 'answered'
  payload: SuggestionPayload
  base_snapshot: Record<string, any> | null
  conflict_state: 'none' | 'conflict' | 'obsolete'
  employee_decision_note: string
  decided_by_name: string | null
  decided_at?: string | null
  created_by: number
  created_by_name: string
  created_at: string
  receipt_no: string
  issuer: string
  receipt_total_cents: number | null
}

export interface Delegation {
  id: number
  code: string
  report_id: number
  employee_id: number
  assistant_id: number
  visible_fields: string[]
  receipt_scope: number[]
  expires_at: string
  status: 'active' | 'revoked' | 'expired' | 'closed'
  revoke_reason: string
  revoked_at?: string | null
  created_at: string
  assistant?: { id: number; name: string; username: string; role: string; active: number; department?: string }
  employee?: { id: number; name: string; department?: string }
  suggestions?: AssistantSuggestion[]
  pending_count?: number
  conflict_count?: number
  // 助理工作台视图附加
  report?: { id: number; code: string; title: string; status: string }
  trip?: { code: string; purpose: string; start_date: string; end_date: string; approved_scope: any }
  receipts?: CroppedReceipt[]
  lines?: CroppedLine[]
  pending_suggestions?: number
  materials_stopped?: boolean
  visible_receipt_fields?: string[]
  visible_line_fields?: string[]
}

export interface LineVerification {
  id: number
  report_id: number
  line_id: number
  fingerprint: Record<string, any>
  status: 'verified' | 'reset'
  verified_by: number
  verified_by_name: string
  note: string
  created_at: string
  reset_at?: string | null
}

export interface TruthDeclaration {
  id: number
  report_id: number
  employee_id: number
  declaration_text: string
  line_fingerprints: any[]
  created_at: string
}

export interface CollaborationEvent {
  id: number
  delegation_id: number | null
  report_id: number
  actor_id: number | null
  actor_name: string
  actor_role: string
  event_type: string
  detail: Record<string, any>
  created_at: string
}

export interface CollaborationView {
  report_id: number
  delegations: Delegation[]
  suggestions: AssistantSuggestion[]
  verifications: LineVerification[]
  declarations: TruthDeclaration[]
  events: CollaborationEvent[]
}
