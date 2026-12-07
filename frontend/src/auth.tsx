import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, tokenStore } from './api'
import type { UserBrief } from './types'

interface AuthCtx {
  user: UserBrief | null
  loading: boolean
  login: (username: string, password: string) => Promise<UserBrief>
  logout: () => void
  refresh: () => Promise<void>
}

const Ctx = createContext<AuthCtx>(null as any)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserBrief | null>(tokenStore.getUser())
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (!tokenStore.get()) {
      setLoading(false)
      return
    }
    api
      .get<{ user: UserBrief }>('/api/auth/me')
      .then((d) => {
        setUser(d.user)
        tokenStore.setUser(d.user)
      })
      .catch(() => {
        tokenStore.clear()
        setUser(null)
      })
      .finally(() => setLoading(false))
  }, [])

  async function login(username: string, password: string) {
    const d = await api.post<{ token: string; user: UserBrief }>('/api/auth/login', { username, password })
    tokenStore.set(d.token)
    tokenStore.setUser(d.user)
    setUser(d.user)
    return d.user
  }

  function logout() {
    tokenStore.clear()
    setUser(null)
  }

  async function refresh() {
    const d = await api.get<{ user: UserBrief }>('/api/auth/me')
    setUser(d.user)
    tokenStore.setUser(d.user)
  }

  return <Ctx.Provider value={{ user, loading, login, logout, refresh }}>{children}</Ctx.Provider>
}

export function useAuth() {
  return useContext(Ctx)
}
