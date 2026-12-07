import { createContext, useCallback, useContext, useState, type CSSProperties, type ReactNode } from 'react'
import { statusPill } from '../api'

// ---------------------------------------------------------------- Toast
interface ToastMsg {
  id: number
  type: 'success' | 'error' | 'info'
  text: string
}
const ToastCtx = createContext<{ push: (t: Omit<ToastMsg, 'id'>) => void }>({ push: () => {} })
export const useToast = () => useContext(ToastCtx)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastMsg[]>([])
  const push = useCallback((t: Omit<ToastMsg, 'id'>) => {
    const id = Date.now() + Math.random()
    setToasts((xs) => [...xs, { ...t, id }])
    setTimeout(() => setToasts((xs) => xs.filter((x) => x.id !== id)), 4200)
  }, [])
  return (
    <ToastCtx.Provider value={{ push }}>
      {children}
      <div className="toast-stack">
        {toasts.map((t) => (
          <div key={t.id} className={`toast toast-${t.type}`}>
            {t.type === 'success' ? '✅' : t.type === 'error' ? '⛔' : 'ℹ️'} <span>{t.text}</span>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  )
}

// ---------------------------------------------------------------- 基础组件
export function Pill({ status, text }: { status: string; text?: string }) {
  const m = statusPill(status)
  return <span className={`pill pill-${m.cls}`}>{text ?? m.text}</span>
}

export function Card({ title, extra, children, className = '' }: {
  title?: ReactNode; extra?: ReactNode; children: ReactNode; className?: string
}) {
  return (
    <section className={`card ${className}`}>
      {title !== undefined && (
        <header className="card-head">
          <h3>{title}</h3>
          {extra}
        </header>
      )}
      <div className="card-body">{children}</div>
    </section>
  )
}

export function Btn({ children, onClick, variant = 'primary', size, disabled, type = 'button', title, style }: {
  children: ReactNode; onClick?: () => void; variant?: 'primary' | 'ghost' | 'danger' | 'success' | 'warn' | 'link'
  size?: 'sm'; disabled?: boolean; type?: 'button' | 'submit'; title?: string; style?: CSSProperties
}) {
  return (
    <button type={type} title={title} disabled={disabled} style={style}
      className={`btn btn-${variant}${size === 'sm' ? ' btn-sm' : ''}`} onClick={onClick}>
      {children}
    </button>
  )
}

export function Modal({ open, onClose, title, children, wide }: {
  open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; wide?: boolean
}) {
  if (!open) return null
  return (
    <div className="modal-mask" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div className={`modal${wide ? ' modal-wide' : ''}`}>
        <header className="modal-head">
          <h2>{title}</h2>
          <button className="modal-x" onClick={onClose} aria-label="关闭">×</button>
        </header>
        <div className="modal-body">{children}</div>
      </div>
    </div>
  )
}

export function Field({ label, required, children, hint }: {
  label: string; required?: boolean; children: ReactNode; hint?: string
}) {
  return (
    <label className="field">
      <span className="field-label">{label}{required && <em> *</em>}</span>
      {children}
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  )
}

export const Input = (props: React.InputHTMLAttributes<HTMLInputElement>) => <input className="input" {...props} />
export const Textarea = (props: React.TextareaHTMLAttributes<HTMLTextAreaElement>) => <textarea className="input textarea" {...props} />
export const Select = (props: React.SelectHTMLAttributes<HTMLSelectElement>) => <select className="input" {...props} />

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null
  const e = error as any
  const msg = e?.message || String(error)
  const details = e?.details
  return (
    <div className="error-box">
      <strong>操作被拒绝：</strong>{msg}
      {details && typeof details === 'object' && (
        <pre className="error-details">{JSON.stringify(details, null, 2)}</pre>
      )}
    </div>
  )
}

export function Notice({ tone = 'info', children, style }: { tone?: 'info' | 'warn' | 'success' | 'blocked'; children: ReactNode; style?: CSSProperties }) {
  return <div className={`notice notice-${tone}`} style={style}>{children}</div>
}

export function Loading({ text = '加载中…' }: { text?: string }) {
  return <div className="loading">{text}</div>
}

export function Empty({ text }: { text: string }) {
  return <div className="empty">📭 {text}</div>
}

export function Tabs({ tabs, active, onChange }: {
  tabs: { key: string; label: ReactNode; count?: number }[]
  active: string; onChange: (k: string) => void
}) {
  return (
    <div className="tabs">
      {tabs.map((t) => (
        <button key={t.key} className={`tab${active === t.key ? ' active' : ''}`} onClick={() => onChange(t.key)}>
          {t.label}
          {t.count !== undefined && <span className="tab-count">{t.count}</span>}
        </button>
      ))}
    </div>
  )
}

export function Kv({ k, v, mono }: { k: ReactNode; v: ReactNode; mono?: boolean }) {
  return (
    <div className="kv">
      <dt>{k}</dt>
      <dd className={mono ? 'mono' : ''}>{v ?? '—'}</dd>
    </div>
  )
}
