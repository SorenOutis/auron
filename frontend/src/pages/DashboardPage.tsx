import { useCallback, useEffect, useState } from 'react'

import { describeError, useAuth } from '../features/auth/AuthContext'
import { api } from '../lib/api'
import type { Health, ProviderConfig, RunHistoryItem, Workflow } from '../lib/api'

function statusOf(health: Health | null): { label: string; glyph: string; tone: string } {
  if (health === null) {
    return { label: 'unknown', glyph: 'glyph-idle', tone: 'text-ink-500' }
  }
  if (health.status === 'ok') {
    return { label: 'healthy', glyph: 'glyph-ok', tone: 'text-moss' }
  }
  return { label: 'degraded', glyph: 'glyph-warn', tone: 'text-ochre' }
}

function glyphFor(status: string): { glyph: string; tone: string } {
  if (status === 'completed') return { glyph: 'glyph-ok', tone: 'text-moss' }
  if (status === 'completed_with_findings') return { glyph: 'glyph-warn', tone: 'text-ochre' }
  if (status === 'failed') return { glyph: 'glyph-bad', tone: 'text-rust' }
  if (status === 'cancelled' || status === 'draft') return { glyph: 'glyph-idle', tone: 'text-ink-500' }
  return { glyph: 'glyph-warn', tone: 'text-ochre' }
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

function NewWorkflowForm({
  onCreated,
  onCancel,
}: {
  onCreated: (workflow: Workflow) => void
  onCancel: () => void
}) {
  const [title, setTitle] = useState('')
  const [objective, setObjective] = useState('')
  const [instructions, setInstructions] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    setSubmitting(true)
    setError(null)
    try {
      const workflow = await api.createWorkflow({
        title: title.trim(),
        // Sent only when written: a blank objective lets the title be the assignment.
        ...(objective.trim() === '' ? {} : { objective: objective.trim() }),
        instructions: instructions.trim() === '' ? null : instructions.trim(),
      })
      onCreated(workflow)
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <form onSubmit={(event) => void submit(event)} className="border border-ink-800 p-5">
      <div className="grid gap-5 sm:grid-cols-2">
        <div>
          <label htmlFor="workflow-title" className="label-micro">
            Title
          </label>
          <input
            id="workflow-title"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            required
            maxLength={200}
            placeholder="Nitrate in Riverdale's water"
            className="field"
          />
        </div>
        <div>
          <label htmlFor="workflow-instructions" className="label-micro">
            Instructions (optional)
          </label>
          <input
            id="workflow-instructions"
            value={instructions}
            onChange={(event) => setInstructions(event.target.value)}
            placeholder="Audience, length, tone, format"
            className="field"
          />
        </div>
      </div>

      <div className="mt-5">
        <label htmlFor="workflow-objective" className="label-micro">
          Objective (optional)
        </label>
        <textarea
          id="workflow-objective"
          value={objective}
          onChange={(event) => setObjective(event.target.value)}
          rows={3}
          placeholder="Explain nitrate levels in Riverdale's water supply and what drives them."
          className="field resize-y"
          aria-describedby="workflow-objective-hint"
        />
        <p id="workflow-objective-hint" className="mt-1 text-[11px] text-ink-600">
          State what should exist when the run finishes. The orchestrator plans from this.
          Left blank, the title and instructions are used instead.
        </p>
      </div>

      {error !== null && (
        <p
          role="alert"
          className="mt-4 border-l-2 border-rust bg-rust/5 py-1.5 pl-3 text-[12px] text-rust"
        >
          {error}
        </p>
      )}

      <div className="mt-5 flex flex-col gap-3 border-t border-ink-800 pt-4 sm:flex-row sm:items-center">
        <button type="submit" disabled={submitting} className="btn btn-primary">
          {submitting ? 'Creating…' : 'Create workflow'}
        </button>
        <button type="button" onClick={onCancel} className="btn">
          Cancel
        </button>
      </div>
    </form>
  )
}

export function DashboardPage({
  onManageProviders,
  onOpenWorkflow,
}: {
  onManageProviders: () => void
  onOpenWorkflow: (id: string) => void
}) {
  const { user } = useAuth()
  const [health, setHealth] = useState<Health | null>(null)
  const [healthError, setHealthError] = useState<string | null>(null)
  const [workflows, setWorkflows] = useState<Workflow[] | null>(null)
  const [providers, setProviders] = useState<ProviderConfig[] | null>(null)
  const [recentRuns, setRecentRuns] = useState<RunHistoryItem[]>([])
  const [formOpen, setFormOpen] = useState(false)

  const refreshHealth = useCallback(async () => {
    setHealthError(null)
    try {
      setHealth(await api.health())
    } catch (caught) {
      setHealth(null)
      setHealthError(describeError(caught))
    }
  }, [])

  const refreshWorkflows = useCallback(async () => {
    try {
      const page = await api.listWorkflows()
      setWorkflows(page.items)
    } catch {
      setWorkflows([])
    }
  }, [])

  useEffect(() => {
    void refreshHealth()
    void refreshWorkflows()
    void api
      .listProviders()
      .then(setProviders)
      .catch(() => setProviders([]))
    // Run history is a convenience panel: if it fails, the workflow list above it is
    // still true, so the failure is swallowed rather than shown as a page error.
    void api
      .listRuns(5)
      .then((page) => setRecentRuns(page.items))
      .catch(() => setRecentRuns([]))
  }, [refreshHealth, refreshWorkflows])

  const status = statusOf(health)
  const database = health?.checks.database
  const defaultProvider = providers?.find((provider) => provider.is_default) ?? providers?.[0]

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
            <button
              type="button"
              onClick={() => setFormOpen((open) => !open)}
              disabled={formOpen}
              className="btn-quiet"
            >
              New workflow
            </button>
          </div>

          {formOpen && (
            <div className="mt-2">
              <NewWorkflowForm
                onCreated={(workflow) => {
                  setFormOpen(false)
                  onOpenWorkflow(workflow.id)
                }}
                onCancel={() => setFormOpen(false)}
              />
            </div>
          )}

          <table className="mt-2 w-full border-collapse text-left">
            <thead>
              <tr className="border-y border-ink-800">
                {['Title', 'Created', 'Status'].map((heading) => (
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
              {(workflows ?? []).map((workflow) => {
                const tone = glyphFor(workflow.status)
                return (
                  <tr key={workflow.id} className="border-b border-ink-800">
                    <td className="py-2.5 pr-4">
                      <button
                        type="button"
                        onClick={() => onOpenWorkflow(workflow.id)}
                        className="cursor-pointer text-left text-[13px] text-ink-200 underline-offset-4 hover:text-bone hover:underline"
                      >
                        {workflow.title}
                      </button>
                    </td>
                    <td className="py-2.5 pr-4 font-mono text-[11px] text-ink-500">
                      {new Date(workflow.created_at).toLocaleDateString(undefined, {
                        month: 'short',
                        day: 'numeric',
                      })}
                    </td>
                    <td className="py-2.5 pr-0">
                      <span className="flex items-center gap-2">
                        <span className={`glyph ${tone.glyph}`} aria-hidden="true" />
                        <span className={`font-mono text-[11px] ${tone.tone}`}>
                          {workflow.status.replace(/_/g, ' ')}
                        </span>
                      </span>
                    </td>
                  </tr>
                )
              })}
              {workflows !== null && workflows.length === 0 && !formOpen && (
                <tr>
                  <td colSpan={3} className="py-8 text-[13px] text-ink-500">
                    No workflows yet. Create one to plan a task, retrieve sources, and write a
                    draft.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </section>

        <section aria-labelledby="history-heading">
          <div className="flex items-baseline justify-between">
            <h2 id="history-heading" className="label-micro">
              Recent runs
            </h2>
            <span className="font-mono text-[10px] text-ink-600">last 5</span>
          </div>
          <table className="mt-2 w-full border-collapse text-left">
            <thead>
              <tr className="border-y border-ink-800">
                {['Task', 'Run', 'Status', 'Model', 'Tokens', ''].map((heading, index) => (
                  <th
                    key={heading || 'fallback'}
                    scope="col"
                    className={`py-2 font-mono text-[10px] font-normal uppercase tracking-[0.12em] text-ink-600 ${
                      index === 4 ? 'pr-4 text-right' : 'pr-4'
                    }`}
                  >
                    {heading}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {recentRuns.map((entry) => {
                const tone = glyphFor(entry.status)
                return (
                  <tr key={entry.id} className="border-b border-ink-800">
                    <td className="py-2.5 pr-4">
                      <button
                        type="button"
                        onClick={() => onOpenWorkflow(entry.workflow_id)}
                        className="cursor-pointer text-left text-[13px] text-ink-200 underline-offset-4 hover:text-bone hover:underline"
                      >
                        {entry.workflow_title}
                      </button>
                    </td>
                    <td className="py-2.5 pr-4 font-mono text-[11px] text-ink-500">
                      {entry.run_number}
                    </td>
                    <td className="py-2.5 pr-4">
                      <span className="flex items-center gap-2">
                        <span className={`glyph ${tone.glyph}`} aria-hidden="true" />
                        <span className={`font-mono text-[11px] ${tone.tone}`}>
                          {entry.status.replace(/_/g, ' ')}
                        </span>
                      </span>
                    </td>
                    <td className="py-2.5 pr-4 font-mono text-[11px] text-ink-400">
                      {entry.model_name ?? '—'}
                    </td>
                    <td className="py-2.5 pr-4 text-right font-mono text-[11px] text-ink-500">
                      {entry.tokens_in + entry.tokens_out}
                    </td>
                    <td className="py-2.5 pr-0 text-right">
                      {entry.fallback_used && (
                        <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-ochre">
                          fallback
                        </span>
                      )}
                    </td>
                  </tr>
                )
              })}
              {recentRuns.length === 0 && (
                <tr>
                  <td colSpan={6} className="py-6 text-[13px] text-ink-500">
                    No runs yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </section>

        <section aria-labelledby="providers-heading">
          <h2 id="providers-heading" className="label-micro">
            Providers
          </h2>
          <div className="mt-2 border-t border-ink-800 pt-4">
            {defaultProvider === undefined ? (
              <>
                <p className="text-[13px] leading-relaxed text-ink-400">
                  No provider is configured yet. Auron needs an OpenAI-compatible endpoint or a
                  local Ollama runtime before a workflow can run.
                </p>
                <button type="button" onClick={onManageProviders} className="btn mt-4">
                  Add provider
                </button>
              </>
            ) : (
              <>
                <p className="font-mono text-[13px] text-bone">{defaultProvider.display_name}</p>
                <p className="mt-1 font-mono text-[11px] text-ink-500">
                  {defaultProvider.provider_type} · {defaultProvider.model_name}
                </p>
                <p className="mt-2 text-[12px] leading-relaxed text-ink-500">
                  {defaultProvider.fallback_eligible
                    ? 'Verified for structured output, so it can serve as a fallback.'
                    : 'Not verified as fallback eligible.'}
                </p>
                <button type="button" onClick={onManageProviders} className="btn mt-4">
                  Manage providers
                </button>
              </>
            )}
          </div>
        </section>
      </div>
    </div>
  )
}
