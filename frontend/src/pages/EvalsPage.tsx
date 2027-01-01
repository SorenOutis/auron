import { useCallback, useEffect, useState } from 'react'

import { describeError } from '../features/auth/auth-context'
import { api } from '../lib/api'
import type { EvalReport, EvalReportSummary, EvalTaskResult } from '../lib/api'

/** A status glyph plus a label, never colour alone — the same rule as the run monitor. */
function taskTone(result: EvalTaskResult): { glyph: string; tone: string; label: string } {
  if (result.passed_expectations) {
    return { glyph: 'glyph-ok', tone: 'text-moss', label: 'met' }
  }
  if (result.status === 'failed') {
    return { glyph: 'glyph-bad', tone: 'text-rust', label: 'run failed' }
  }
  return { glyph: 'glyph-warn', tone: 'text-ochre', label: 'fell short' }
}

function fmt(value: number | null | undefined, suffix = ''): string {
  if (value === null || value === undefined) return '—'
  return `${value}${suffix}`
}

function Metric({ label, value, detail }: { label: string; value: string; detail?: string }) {
  return (
    <div className="px-4 py-4 sm:border-l sm:border-hairline sm:px-5 sm:first:border-l-0">
      <p className="text-[10.5px] font-medium text-ink-500">{label}</p>
      <p className="mt-1.5 text-[19px] font-semibold tracking-[-0.02em] tabular-nums text-bone">
        {value}
      </p>
      {detail !== undefined && (
        <p className="mt-1 text-[10.5px] leading-relaxed text-ink-600">{detail}</p>
      )}
    </div>
  )
}

function TaskRow({ result }: { result: EvalTaskResult }) {
  const tone = taskTone(result)
  const [open, setOpen] = useState(false)
  const failed = result.items.filter((item) => !item.passed)

  const barColor = result.passed_expectations
    ? 'bg-moss'
    : result.status === 'failed'
      ? 'bg-rust'
      : 'bg-ochre'

  return (
    <li className="border-t border-hairline px-4 py-3 transition-colors first:border-t-0 hover:bg-surface-hover/50">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className={`glyph ${tone.glyph}`} aria-hidden="true" />
        <span className="font-mono text-[11.5px] text-ink-200">{result.task_id}</span>
        <span className={`text-[11px] font-medium ${tone.tone}`}>{tone.label}</span>
        <div className="ml-auto flex items-center gap-3">
          <div className="hidden h-1.5 w-20 overflow-hidden rounded-full bg-badge sm:block">
            <div
              className={`h-full rounded-full ${barColor}`}
              style={{ width: `${Math.max(0, Math.min(100, result.score))}%` }}
            />
          </div>
          <span className="text-[13px] font-semibold tabular-nums text-bone">
            {result.score.toFixed(0)}
            <span className="text-[10px] font-normal text-ink-600">/100</span>
          </span>
        </div>
      </div>

      <p className="mt-1 pl-[18px] text-[10.5px] text-ink-600">
        {result.status} · {result.duration_s.toFixed(0)}s · {result.tokens_out} tokens out ·{' '}
        {result.sources} sources · findings {result.findings.high ?? 0}h/{result.findings.medium ?? 0}m
      </p>

      {failed.length > 0 && (
        <div className="mt-2 rounded-lg border border-hairline bg-evidence px-3 py-2">
          <button
            type="button"
            onClick={() => setOpen((value) => !value)}
            className="cursor-pointer text-[11px] font-medium text-ink-400 underline decoration-ink-600/50 underline-offset-4 hover:text-bone"
            aria-expanded={open}
          >
            {failed.length} failed rubric {failed.length === 1 ? 'item' : 'items'}
          </button>
          {open && (
            <ul className="mt-2 space-y-2">
              {failed.map((item) => (
                <li key={item.id} className="border-l border-hairline-strong pl-3">
                  <p className="font-mono text-[10.5px] text-ink-300">
                    {item.id} <span className="text-ink-600">({item.kind})</span>
                  </p>
                  <p className="mt-0.5 text-[11.5px] leading-relaxed text-ink-500">
                    {item.detail}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </li>
  )
}

export function EvalsPage() {
  const [reports, setReports] = useState<EvalReportSummary[]>([])
  const [report, setReport] = useState<EvalReport | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  const load = useCallback(async () => {
    try {
      const listing = await api.listEvals()
      setReports(listing.items)
      if (listing.items.length > 0) {
        setReport(await api.getEval(listing.items[0].id))
      } else {
        setReport(null)
      }
      setError(null)
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  async function openReport(id: string) {
    try {
      setReport(await api.getEval(id))
      setError(null)
    } catch (caught) {
      setError(describeError(caught))
    }
  }

  const aggregate = report?.aggregate ?? {}

  // No `<main>` here: `AppShell` already provides the page's only main landmark, and a
  // second one gives a screen reader two "main" regions on one screen.
  return (
    <div>
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-[28px] font-semibold leading-tight tracking-[-0.03em] text-bone">
            Evaluations
          </h1>
          <p className="mt-2 max-w-[62ch] text-[13px] leading-[1.65] text-ink-400">
            Five fixed tasks, scored mechanically first and by the model second. The suite
            is run from the command line; this page shows what it stored.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            setLoading(true)
            void load()
          }}
          className="btn"
        >
          Refresh
        </button>
      </header>

      {error !== null && (
        <p
          role="alert"
          className="mt-6 rounded-xl border border-rust/20 bg-rust/[0.07] px-3 py-2 text-[12px] leading-relaxed text-rust"
        >
          {error}
        </p>
      )}

      {loading && (
        <div className="panel mt-7 flex items-center gap-2.5 px-4 py-3 text-[12px] text-ink-500">
          <span className="glyph glyph-live marker-live" aria-hidden="true" />
          Loading reports…
        </div>
      )}

      {!loading && reports.length === 0 && (
        <section className="panel mt-7 p-5">
          <p className="text-[13px] text-ink-400">No evaluation has been run yet.</p>
          <p className="mt-3 rounded-lg border border-hairline bg-evidence px-3 py-2 font-mono text-[11px] text-ink-500">
            cd backend &amp;&amp; uv run python -m app.eval.cli --label baseline
          </p>
        </section>
      )}

      {reports.length > 0 && (
        <>
          <nav
            aria-label="Stored reports"
            className="mt-7 inline-flex max-w-full flex-wrap gap-1 rounded-lg border border-hairline bg-surface-subtle p-1"
          >
            {reports.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => void openReport(item.id)}
                aria-current={report?.id === item.id ? 'true' : undefined}
                className={`cursor-pointer rounded-md px-3 py-1.5 text-[11.5px] font-medium transition-colors duration-150 ${
                  report?.id === item.id
                    ? 'bg-surface-active text-bone shadow-sm'
                    : 'text-ink-500 hover:bg-surface-hover hover:text-ink-200'
                }`}
              >
                {item.label}
              </button>
            ))}
          </nav>

          {report !== null && (
            <>
              <section
                className="panel mt-5 grid grid-cols-2 gap-y-1 p-1 sm:grid-cols-4"
                aria-label="Suite totals"
              >
                <Metric
                  label="Mean score"
                  value={fmt(aggregate.mean_score)}
                  detail={`worst ${fmt(aggregate.min_score)} · best ${fmt(aggregate.max_score)}`}
                />
                <Metric
                  label="Tasks met"
                  value={`${fmt(aggregate.tasks_meeting_expectations)}/${fmt(aggregate.tasks)}`}
                  detail={
                    aggregate.failed_tasks !== undefined && aggregate.failed_tasks.length > 0
                      ? aggregate.failed_tasks.join(', ')
                      : 'every task met its expectations'
                  }
                />
                <Metric
                  label="Mechanical"
                  value={fmt(aggregate.mechanical_pass_rate, '%')}
                  detail={`${aggregate.judged_items ?? 0} judged items`}
                />
                <Metric
                  label="Tokens"
                  value={`${fmt(aggregate.total_tokens_in)}/${fmt(aggregate.total_tokens_out)}`}
                  detail={`median ${fmt(aggregate.median_duration_s, 's')} per task`}
                />
              </section>

              <p className="mt-3 px-1 text-[10.5px] text-ink-600">
                {report.model_name ?? 'unknown model'} · {report.suite} ·{' '}
                {new Date(report.created_at).toISOString().replace('T', ' ').slice(0, 16)} UTC
              </p>

              {report.notes.length > 0 && (
                <ul className="mt-3 space-y-1 rounded-card border border-ochre/15 bg-ochre/[0.035] p-3">
                  {report.notes.map((note) => (
                    <li key={note} className="text-[11.5px] leading-relaxed text-ochre/90">
                      {note}
                    </li>
                  ))}
                </ul>
              )}

              <section className="mt-7" aria-labelledby="tasks-heading">
                <h2 id="tasks-heading" className="px-1 text-[11px] font-medium text-ink-500">
                  Tasks
                </h2>
                <ul className="mt-2 overflow-hidden rounded-card border border-hairline bg-surface">
                  {report.results.map((result) => (
                    <TaskRow key={result.task_id} result={result} />
                  ))}
                </ul>
              </section>

              <p className="mt-6 border-t border-hairline pt-3 text-[10.5px] leading-relaxed text-ink-600">
                {aggregate.judge ?? 'Judged items are scored by a model.'}
              </p>
            </>
          )}
        </>
      )}
    </div>
  )
}
