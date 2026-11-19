import type { ReactNode } from 'react'

import { useAuth } from '../features/auth/AuthContext'

export type View = 'dashboard' | 'providers' | 'evals' | 'workflow'

// The workflow view is reached from the dashboard, so it is not a nav destination —
// clicking it while inside a workflow would have nowhere to go.
const NAV: { view: Exclude<View, 'workflow'>; label: string }[] = [
  { view: 'dashboard', label: 'Dashboard' },
  { view: 'providers', label: 'Providers' },
  { view: 'evals', label: 'Evaluations' },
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
      <header className="border-b border-ink-800">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-x-6 gap-y-2 px-6 py-3">
          <div className="flex items-baseline gap-5">
            <span className="font-serif text-[19px] leading-none tracking-tight text-bone">
              Auron
            </span>
            <span className="label-micro hidden sm:inline">multi-agent workflow platform</span>
          </div>

          <div className="flex items-center gap-6">
            <nav aria-label="Main" className="flex items-center gap-5">
              {NAV.map((item) => (
                <button
                  key={item.view}
                  type="button"
                  aria-current={current === item.view ? 'page' : undefined}
                  onClick={() => onNavigate(item.view)}
                  className={`cursor-pointer border-b-2 pb-0.5 text-[13px] transition-colors ${
                    current === item.view
                      ? 'border-ember text-bone'
                      : 'border-transparent text-ink-500 hover:text-ink-300'
                  }`}
                >
                  {item.label}
                </button>
              ))}
            </nav>

            <div className="flex items-center gap-4 border-l border-ink-800 pl-4">
              {user !== null && (
                <span className="hidden font-mono text-[11px] text-ink-500 md:inline">
                  {user.email}
                </span>
              )}
              <button
                type="button"
                onClick={() => {
                  void signOut()
                }}
                className="btn-quiet"
              >
                Sign out
              </button>
            </div>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-10">{children}</main>

      <footer className="border-t border-ink-800 px-6 py-4">
        <p className="mx-auto max-w-5xl font-mono text-[10px] uppercase tracking-[0.14em] text-ink-600">
          Generated content is AI-produced and may be inaccurate · sources are retained for
          review
        </p>
      </footer>
    </div>
  )
}
