import { useCallback, useEffect, useState } from 'react'

import { describeError, useAuth } from '../features/auth/AuthContext'
import { api } from '../lib/api'
import type { Health } from '../lib/api'

function statusOf(health: Health | null): { label: string; glyph: string; tone: string } {
  if (health === null) {
    return { label: 'unknown', glyph: 'glyph-idle', tone: 'text-ink-500' }
  }
  if (health.status === 'ok') {
    return { label: 'healthy', glyph: 'glyph-ok', tone: 'text-moss' }
  }
  return { label: 'degraded', glyph: 'glyph-warn', tone: 'text-ochre' }
}

function StatCell({
  label,
  value,
  detail,
  glyph,
  tone,
}: {
  label: string
  value: string
  detail?: string
  glyph?: string
  tone?: string
}) {
  return (
    <div className="border-t border-ink-800 px-0 py-4 sm:px-5 sm:first:pl-0 sm:border-l sm:first:border-l-0">
      <div className="flex items-center gap-2">
        {glyph !== undefined && <span className={`glyph ${glyph}`} aria-hidden="true" />}
        <span className="label-micro">{label}</span>
      </div>
      <p className={`mt-2 font-mono text-[15px] ${tone ?? 'text-bone'}`}>{value}</p>
      {detail !== undefined && (
        <p className="mt-1 truncate font-mono text-[11px] text-ink-600" title={detail}>
          {detail}
        </p>
      )}
    </div>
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

  const status = statusOf(health)
  const database = health?.checks.database

  return (
    <div className="space-y-10">
      <div>
        <h1 className="font-serif text-[26px] leading-none tracking-tight text-bone">
          Welcome back{user !== null ? `, ${user.name}` : ''}
        </h1>
        <p className="mt-2 text-[13px] text-ink-400">
          Submit a task, then follow each agent as it works through it.
        </p>
      </div>

      <section aria-labelledby="system-heading">
        <div className="flex items-center justify-between">
          <h2 id="system-heading" className="label-micro">
            System
          </h2>
          <button
            type="button"
            onClick={() => {
              void refreshHealth()
            }}
            className="btn-quiet"
          >
            Refresh
          </button>
        </div>

        <div className="mt-1 grid grid-cols-1 gap-y-0 sm:grid-cols-3">
          <StatCell
            label="API"
            value={status.label}
            glyph={status.glyph}
            tone={status.tone}
          />
          <StatCell
            label="Database"
            value={database === undefined ? 'unknown' : database.ok ? 'reachable' : 'unreachable'}
            detail={database?.detail}
            glyph={database === undefined ? 'glyph-idle' : database.ok ? 'glyph-ok' : 'glyph-bad'}
            tone={database === undefined ? undefined : database.ok ? 'text-moss' : 'text-rust'}
          />
          <StatCell label="Version" value={health?.version ?? '—'} />
        </div>

        {healthError !== null && (
          <p role="alert" className="mt-4 border-l-2 border-rust bg-rust/5 py-1.5 pl-3 text-[12px] text-rust">
            {healthError}
          </p>
        )}
      </section>

      <div className="grid gap-10 lg:grid-cols-[1fr_320px]">
        <section aria-labelledby="workflows-heading">
          <div className="flex items-center justify-between">
            <h2 id="workflows-heading" className="label-micro">
              Recent workflows
            </h2>
            <button type="button" disabled className="btn-quiet">
              New workflow
            </button>
          </div>

          <table className="mt-2 w-full border-collapse text-left">
            <thead>
              <tr className="border-y border-ink-800">
                {['Title', 'Created', 'Status', 'Duration'].map((heading) => (
                  <th
                    key={heading}
                    scope="col"
                    className="py-2 pr-4 font-mono text-[10px] font-normal uppercase tracking-[0.12em] text-ink-600 last:pr-0"
                  >
                    {heading}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              <tr>
                <td colSpan={4} className="py-8 text-[13px] text-ink-500">
                  No workflows yet. Task creation arrives with the orchestration engine.
                </td>
              </tr>
            </tbody>
          </table>
        </section>

        <section aria-labelledby="providers-heading">
          <h2 id="providers-heading" className="label-micro">
            Providers
          </h2>
          <div className="mt-2 border-t border-ink-800 pt-4">
            <p className="text-[13px] leading-relaxed text-ink-400">
              No provider is configured yet. Auron needs an OpenAI-compatible endpoint or a
              local Ollama runtime before a workflow can run.
            </p>
            <button type="button" onClick={onManageProviders} className="btn mt-4">
              Add provider
            </button>
          </div>
        </section>
      </div>
    </div>
  )
}
