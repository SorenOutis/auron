import { useCallback, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'

import { api } from '../../lib/api'
import type { User } from '../../lib/api'
import { AuthContext } from './auth-context'
import type { AuthContextValue, AuthStatus } from './auth-context'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [status, setStatus] = useState<AuthStatus>('loading')

  // A 401 here is the expected anonymous case, not an error to report.
  useEffect(() => {
    let cancelled = false

    api
      .me()
      .then((current) => {
        if (cancelled) return
        setUser(current)
        setStatus('authenticated')
      })
      .catch(() => {
        if (cancelled) return
        setUser(null)
        setStatus('anonymous')
      })

    return () => {
      cancelled = true
    }
  }, [])

  const signIn = useCallback(async (email: string, password: string) => {
    const current = await api.login(email, password)
    setUser(current)
    setStatus('authenticated')
  }, [])

  const signOut = useCallback(async () => {
    try {
      await api.logout()
    } finally {
      // Even if the request fails, drop the local session so the UI cannot show a
      // signed-in state backed by a cookie that no longer exists.
      setUser(null)
      setStatus('anonymous')
    }
  }, [])

  const value = useMemo<AuthContextValue>(
    () => ({ user, status, signIn, signOut }),
    [user, status, signIn, signOut],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
