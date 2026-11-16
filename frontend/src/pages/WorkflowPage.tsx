import { useCallback, useEffect, useRef, useState } from 'react'

import { Markdown } from '../components/Markdown'
import { describeError } from '../features/auth/AuthContext'
import { api } from '../lib/api'
import type { RunDetail, RunStatus, WorkflowDetail, WorkflowStep } from '../lib/api'

const ACTIVE: RunStatus[] = [
  'queued',
  'planning',
  'researching',
  'analyzing',
  'writing',
  'fact_checking',
  'reviewing',
  'awaiting_approval',
]

function statusTone(status: RunStatus): { glyph: string; tone: string; label: string } {
  if (status === 'completed') return { glyph: 'glyph-ok', tone: 'text-moss', label: 'completed' }
  if (status === 'completed_with_findings')
    return { glyph: 'glyph-warn', tone: 'text-ochre', label: 'completed with findings' }
  if (status === 'failed') return { glyph: 'glyph-bad', tone: 'text-rust', label: 'failed' }
  if (status === 'cancelled')
    return { glyph: 'glyph-idle', tone: 'text-ink-400', label: 'cancelled' }
  if (status === 'draft') return { glyph: 'glyph-idle', tone: 'text-ink-400', label: 'not run yet' }
  return { glyph: 'glyph-warn', tone: 'text-ochre', label: status.replace(/_/g, ' ') }
}

function isActive(status: RunStatus): boolean {
  return ACTIVE.includes(status)
}

function formatWhen(value: string | null): string {
  if (value === null) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function duration(run: RunDetail): string {
  if (run.started_at === null || run.completed_at === null) return '—'
  const ms = new Date(run.completed_at).getTime() - new Date(run.started_at).getTime()
  if (!Number.isFinite(ms) || ms < 0) return '—'
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`
}

function StepRow({ step }: { step: WorkflowStep }) {
  const failed = step.status === 'failed'
  return (
    <tr className="border-b border-ink-800 align-top">
      <td className="py-2.5 pr-4">
        <span className="font-mono text-[12px] text-bone">{step.step_key}</span>
        <span className="ml-2 font-mono text-[10px] uppercase tracking-[0.1em] text-ink-600">
          {step.agent_version}
        </span>
        {step.attempt > 1 && (
          <span className="ml-2 font-mono text-[10px] text-ochre">attempt {step.attempt}</span>
        )}
      </td>
      <td className="py-2.5 pr-4 font-mono text-[12px] text-ink-400">
        {step.model_name ?? '—'}
        {step.provider_type !== null && (
          <span className="ml-2 text-[10px] text-ink-600">{step.provider_type}</span>
        )}
      </td>
      <td className="py-2.5 pr-4">
        <span className={`font-mono text-[11px] ${failed ? 'text-rust' : 'text-ink-300'}`}>
          {failed ? step.error_code : step.status}
        </span>
      </td>
      <td className="py-2.5 pr-4 text-right font-mono text-[11px] text-ink-500">
        {step.tokens_out}
      </td>
      <td className="py-2.5 pr-0 text-right font-mono text-[11px] text-ink-500">
        {step.latency_ms} ms
      </td>
    </tr>
  )
}

export function WorkflowPage({ workflowId }: { workflowId: string }) {
  const [workflow, setWorkflow] = useState<WorkflowDetail | null>(null)
  const [run, setRun] = useState<RunDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const pollTimer = useRef<number | null>(null)

  const loadRun = useCallback(async (runId: string) => {
    const detail = await api.getRun(runId)
    setRun(detail)
    return detail
  }, [])

  const refresh = useCallback(async () => {
    try {
      const detail = await api.getWorkflow(workflowId)
      setWorkflow(detail)
      const latest = detail.runs[0]
      if (latest !== undefined) {
        await loadRun(latest.id)
      } else {
        setRun(null)
      }
      setError(null)
      return detail
    } catch (caught) {
      setError(describeError(caught))
      return null
    }
  }, [workflowId, loadRun])

  useEffect(() => {
    void refresh()
  }, [refresh])

  // Poll only while a run is in flight. Everything else is a manual action, so the page
  // is quiet when the system is.
  useEffect(() => {
    if (run === null || !isActive(run.status)) return

    pollTimer.current = window.setTimeout(() => {
      void loadRun(run.id).catch((caught: unknown) => setError(describeError(caught)))
    }, 700)

    return () => {
      if (pollTimer.current !== null) window.clearTimeout(pollTimer.current)
    }
  }, [run, loadRun])

  const startRun = async () => {
    setBusy(true)
    setError(null)
    try {
      const { run: started } = await api.startRun(workflowId, crypto.randomUUID())
      await loadRun(started.id)
      await refresh()
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      setBusy(false)
    }
  }

  const cancelRun = async () => {
    if (run === null) return
    setBusy(true)
    try {
      await api.cancelRun(run.id)
      await loadRun(run.id)
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      setBusy(false)
    }
  }

  if (workflow === null) {
    return (
      <div className="text-[13px] text-ink-500">
        {error ?? 'Loading workflow…'}
        {error !== null && (
          <p role="alert" className="mt-2 text-rust">
            {error}
          </p>
        )}
      </div>
    )
  }

  const status = statusTone(run?.status ?? workflow.status)
  const active = run !== null && isActive(run.status)
  const warnings = run?.steps.flatMap((step) => {
    const output = step.output_json as { warnings?: unknown } | null
    const list = output?.warnings
    return Array.isArray(list) ? list.filter((item): item is string => typeof item === 'string') : []
  })

  return (
    <div className="space-y-10">
      <header className="border-b border-ink-800 pb-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-2xl">
            <h1 className="font-serif text-[26px] leading-tight tracking-tight text-bone">
              {workflow.title}
            </h1>
            <p className="mt-2 text-[13px] leading-relaxed text-ink-400">{workflow.objective}</p>
          </div>
          <div className="flex items-center gap-3">
            {active && (
              <button type="button" onClick={() => void cancelRun()} disabled={busy} className="btn">
                Cancel run
              </button>
            )}
            <button
              type="button"
              onClick={() => void startRun()}
              disabled={busy || active}
              className="btn btn-primary"
            >
              {busy ? 'Working…' : active ? 'Running…' : run === null ? 'Start run' : 'Run again'}
            </button>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-2 font-mono text-[11px] text-ink-500">
          <span className="flex items-center gap-2">
            <span className={`glyph ${status.glyph}`} aria-hidden="true" />
            <span className={status.tone}>{status.label}</span>
          </span>
          {run !== null && <span>run {run.run_number}</span>}
          {run !== null && <span>{duration(run)}</span>}
          {run !== null && <span>{run.tokens_in + run.tokens_out} tokens</span>}
          {run?.fallback_used === true && <span className="text-ochre">fallback used</span>}
        </div>

        {error !== null && (
          <p
            role="alert"
            className="mt-4 border-l-2 border-rust bg-rust/5 py-1.5 pl-3 text-[12px] text-rust"
          >
            {error}
          </p>
        )}

        {run !== null && run.error_code !== null && (
          <div className="mt-4 border-l-2 border-rust pl-3">
            <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-rust">
              Run failed · {run.error_code}
            </p>
            <p className="mt-1 text-[12px] leading-relaxed text-ink-300">{run.error_message}</p>
          </div>
        )}
      </header>

      {run === null ? (
        <p className="text-[13px] text-ink-500">
          This workflow has not run yet. Starting it plans the task, retrieves sources, and
          writes the draft.
        </p>
      ) : (
        <>
          <section aria-labelledby="steps-heading">
            <h2 id="steps-heading" className="label-micro">
              Steps
            </h2>
            <table className="mt-2 w-full border-collapse text-left">
              <thead>
                <tr className="border-y border-ink-800">
                  {['Step', 'Model', 'Status', 'Tokens out', 'Latency'].map((heading, index) => (
                    <th
                      key={heading}
                      scope="col"
                      className={`py-2 font-mono text-[10px] font-normal uppercase tracking-[0.12em] text-ink-600 ${
                        index >= 3 ? 'pr-4 text-right last:pr-0' : 'pr-4'
                      }`}
                    >
                      {heading}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {run.steps.map((step) => (
                  <StepRow key={step.id} step={step} />
                ))}
                {run.steps.length === 0 && (
                  <tr>
                    <td colSpan={5} className="py-6 text-[13px] text-ink-500">
                      No steps recorded yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
            {run.steps.some((step) => step.fallback_triggered) && (
              <p className="mt-2 border-l-2 border-ochre pl-3 text-[11px] leading-relaxed text-ochre">
                {run.steps.find((step) => step.fallback_triggered)?.fallback_reason}
              </p>
            )}
          </section>

          {warnings !== undefined && warnings.length > 0 && (
            <section aria-labelledby="warnings-heading">
              <h2 id="warnings-heading" className="label-micro">
                Warnings
              </h2>
              <ul className="mt-2 space-y-1.5 border-t border-ink-800 pt-3">
                {warnings.map((warning) => (
                  <li key={warning} className="text-[12px] leading-relaxed text-ochre">
                    {warning}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {run.sources.length > 0 && (
            <section aria-labelledby="sources-heading">
              <h2 id="sources-heading" className="label-micro">
                Sources · {run.sources.length} retrieved
              </h2>
              <ol className="mt-2 divide-y divide-ink-800 border-t border-ink-800">
                {run.sources.map((source) => (
                  <li key={source.source_id} className="flex gap-4 py-2.5">
                    <span className="w-8 shrink-0 font-mono text-[11px] text-ember">
                      {source.source_id}
                    </span>
                    <div className="min-w-0">
                      <a
                        href={source.url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-[13px] text-ink-300 underline-offset-4 hover:text-bone hover:underline"
                      >
                        {source.title}
                      </a>
                      <p className="mt-0.5 truncate font-mono text-[10px] text-ink-600">
                        {source.url}
                      </p>
                    </div>
                  </li>
                ))}
              </ol>
            </section>
          )}

          {run.final_output !== null && (
            <section aria-labelledby="output-heading">
              <div className="flex items-baseline justify-between">
                <h2 id="output-heading" className="label-micro">
                  Deliverable
                </h2>
                <span className="font-mono text-[10px] text-ink-600">
                  {run.final_output.split(/\s+/).filter(Boolean).length} words
                </span>
              </div>
              <article className="mt-3 max-w-[68ch] border-t border-ink-800 pt-5 text-[14px] leading-[1.75]">
                <Markdown source={run.final_output} />
              </article>
            </section>
          )}
        </>
      )}

      <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-ink-600">
        Last updated {formatWhen(workflow.updated_at)}
      </p>
    </div>
  )
}
