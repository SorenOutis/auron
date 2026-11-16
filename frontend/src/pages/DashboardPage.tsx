import { useCallback, useEffect, useState } from 'react'

import { describeError, useAuth } from '../features/auth/AuthContext'
import { api } from '../lib/api'
import type { Health } from '../lib/api'

function StatusPill({ health }: { health: Health | null }) {
  if (health === null) {
    return (
      <span className="rounded-full border border-white/10 px-2.5 py-0.5 text-xs text-slate-400">
        checking…
      </span>
    )
  }

  const ok = health.status === 'ok'
  const classes = ok
    ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
    : 'border-amber-500/30 bg-amber-500/10 text-amber-300'

  return (
    <span className={`rounded-full border px-2.5 py-0.5 text-xs ${classes}`}>
      {ok ? 'healthy' : 'degraded'}
    </span>
  )
}

function Card({
  title,
  action,
  children,
}: {
  title: string
  action?: React.ReactNode
  children: React.ReactNode
}) {
  return (
    <section className="rounded-xl border border-white/10 bg-white/[0.03] p-5">
      <div className="mb-4 flex items-center justify-between">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-400">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  )
}

export function DashboardPage({ onManageProviders }: { onManageProviders: () => void }) {
  const { user } = useAuth()
  const [health, setHealth] = useState<Health | null>(null)
  const [healthError, setHealthError] = useState<string | null>(null)

  const refreshHealth = useCallback(async () => {
    setHealthError(null)
    try {
      setHealth(await api.health())
    } catch (caught) {
      setHealth(null)
      setHealthError(describeError(caught))
    }
  }, [])

  useEffect(() => {
    void refreshHealth()
  }, [refreshHealth])

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-white">
          Welcome back{user !== null ? `, ${user.name}` : ''}
        </h1>
        <p className="mt-1 text-sm text-slate-400">
          Submit a task, then watch the agents work through it step by step.
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <Card
          title="System status"
          action={
            <button
              type="button"
              onClick={() => {
                void refreshHealth()
              }}
              className="text-xs text-slate-400 underline-offset-2 hover:text-white hover:underline"
            >
              Refresh
            </button>
          }
        >
          <div className="flex items-center gap-3">
            <StatusPill health={health} />
            {health !== null && (
              <span className="text-xs text-slate-500">API v{health.version}</span>
            )}
          </div>

          {health !== null && (
            <ul className="mt-4 space-y-2">
              {Object.entries(health.checks).map(([name, check]) => (
                <li key={name} className="flex items-start gap-2 text-sm">
                  <span
                    className={check.ok ? 'text-emerald-400' : 'text-amber-400'}
                    aria-hidden="true"
                  >
                    {check.ok ? '●' : '▲'}
                  </span>
                  <span className="text-slate-300">{name}</span>
                  <span className="text-slate-500">{check.detail}</span>
                </li>
              ))}
            </ul>
          )}

          {healthError !== null && (
            <p role="alert" className="mt-4 text-sm text-red-300">
              {healthError}
            </p>
          )}
        </Card>

        <Card title="Model providers">
          <p className="text-sm text-slate-400">
            No provider is configured yet. Auron needs an OpenAI-compatible endpoint or a
            local Ollama runtime before a workflow can run.
          </p>
          <button
            type="button"
            onClick={onManageProviders}
            className="mt-4 rounded-lg border border-white/10 px-3 py-1.5 text-sm text-slate-200 hover:border-white/25"
          >
            Add provider
          </button>
        </Card>
      </div>

      <Card
        title="Recent workflows"
        action={
          <button
            type="button"
            disabled
            className="cursor-not-allowed rounded-lg border border-white/10 px-3 py-1.5 text-sm text-slate-500"
          >
            New workflow — Phase 3
          </button>
        }
      >
        <p className="text-sm text-slate-400">
          No workflows yet. Task creation arrives with the orchestration engine.
        </p>
      </Card>
    </div>
  )
}
