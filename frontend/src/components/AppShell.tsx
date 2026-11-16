import type { ReactNode } from 'react'

import { useAuth } from '../features/auth/AuthContext'

export type View = 'dashboard' | 'providers'

const NAV: { view: View; label: string }[] = [
  { view: 'dashboard', label: 'Dashboard' },
  { view: 'providers', label: 'Providers' },
]

export function AppShell({
  current,
  onNavigate,
  children,
}: {
  current: View
  onNavigate: (view: View) => void
  children: ReactNode
}) {
  const { user, signOut } = useAuth()

  return (
    <div className="flex min-h-full flex-col">
      <header className="border-b border-white/10 bg-auron-900/60 backdrop-blur">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-6 py-3">
          <div className="flex items-center gap-6">
            <span className="text-lg font-semibold tracking-tight text-white">Auron</span>
            <nav aria-label="Main" className="flex gap-1">
              {NAV.map((item) => (
                <button
                  key={item.view}
                  type="button"
                  aria-current={current === item.view ? 'page' : undefined}
                  onClick={() => onNavigate(item.view)}
                  className={`rounded-lg px-3 py-1.5 text-sm transition ${
                    current === item.view
                      ? 'bg-white/10 text-white'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  {item.label}
                </button>
              ))}
            </nav>
          </div>

          <div className="flex items-center gap-4">
            {user !== null && (
              <span className="hidden text-sm text-slate-400 sm:inline">{user.email}</span>
            )}
            <button
              type="button"
              onClick={() => {
                void signOut()
              }}
              className="rounded-lg border border-white/10 px-3 py-1.5 text-sm text-slate-300 transition hover:border-white/20 hover:text-white"
            >
              Sign out
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-10">{children}</main>

      <footer className="border-t border-white/5 px-6 py-4 text-center text-xs text-slate-600">
        Generated content is AI-produced and may be inaccurate. Sources are retained for
        review.
      </footer>
    </div>
  )
}
