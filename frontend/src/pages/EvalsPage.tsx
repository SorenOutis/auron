import { useCallback, useEffect, useState } from 'react'

import { describeError } from '../features/auth/AuthContext'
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
    <div className="border-t border-ink-800 py-4 sm:border-l sm:border-ink-800 sm:px-5 sm:first:border-l-0 sm:first:pl-0">
      <p className="label-micro">{label}</p>
      <p className="mt-2 font-mono text-[15px] text-bone">{value}</p>
      {detail !== undefined && (
        <p className="mt-1 font-mono text-[11px] text-ink-600">{detail}</p>
      )}
    </div>
  )
}

function TaskRow({ result }: { result: EvalTaskResult }) {
  const tone = taskTone(result)
  const [open, setOpen] = useState(false)
  const failed = result.items.filter((item) => !item.passed)

  return (
    <li className="border-t border-ink-800 py-3">
      <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <span className={`glyph ${tone.glyph}`} aria-hidden="true" />
        <span className="font-mono text-[12px] text-ink-200">{result.task_id}</span>
        <span className={`font-mono text-[11px] ${tone.tone}`}>{tone.label}</span>
        <span className="ml-auto font-mono text-[12px] text-bone">
          {result.score.toFixed(0)}
          <span className="text-ink-600">/100</span>
        </span>
      </div>

      <p className="mt-1 pl-5 font-mono text-[11px] text-ink-500">
        {result.status} · {result.duration_s.toFixed(0)}s · {result.tokens_out} tokens out ·{' '}
        {result.sources} sources · findings {result.findings.high ?? 0}h/{result.findings.medium ?? 0}m
      </p>

      {failed.length > 0 && (
        <div className="mt-2 pl-5">
          <button
            type="button"
            onClick={() => setOpen((value) => !value)}
            className="cursor-pointer font-mono text-[11px] text-ink-400 underline decoration-ink-700 underline-offset-2 hover:text-bone"
            aria-expanded={open}
          >
            {failed.length} failed rubric {failed.length === 1 ? 'item' : 'items'}
          </button>
          {open && (
            <ul className="mt-2 space-y-2">
              {failed.map((item) => (
                <li key={item.id} className="border-l border-ink-800 pl-3">
                  <p className="font-mono text-[11px] text-ink-300">
                    {item.id} <span className="text-ink-600">({item.kind})</span>
                  </p>
                  <p className="mt-0.5 text-[12px] leading-relaxed text-ink-500">{item.detail}</p>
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
    setLoading(true)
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
      <header className="flex flex-wrap items-baseline justify-between gap-4">
        <div>
          <h1 className="font-serif text-[26px] leading-tight tracking-tight text-bone">
            Evaluations
          </h1>
          <p className="mt-1 max-w-[62ch] text-[13px] leading-relaxed text-ink-500">
            Five fixed tasks, scored mechanically first and by the model second. The suite
            is run from the command line; this page shows what it stored.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="cursor-pointer border border-ink-700 px-3 py-1.5 font-mono text-[11px] text-ink-300 transition-colors hover:border-ink-500 hover:text-bone"
        >
          Refresh
        </button>
      </header>

      {error !== null && (
        <p role="alert" className="mt-6 border-l-2 border-rust bg-ink-900 px-3 py-2 text-[13px] text-rust">
          {error}
        </p>
      )}

      {loading && <p className="mt-8 text-[13px] text-ink-500">Loading…</p>}

      {!loading && reports.length === 0 && (
        <section className="mt-8 border-t border-ink-800 pt-5">
          <p className="text-[13px] text-ink-400">No evaluation has been run yet.</p>
          <p className="mt-2 font-mono text-[12px] text-ink-500">
            cd backend &amp;&amp; uv run python -m app.eval.cli --label baseline
          </p>
        </section>
      )}

      {reports.length > 0 && (
        <>
          <nav aria-label="Stored reports" className="mt-6 flex flex-wrap gap-2">
            {reports.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => void openReport(item.id)}
                aria-current={report?.id === item.id ? 'true' : undefined}
                className={`cursor-pointer border px-2.5 py-1 font-mono text-[11px] transition-colors ${
                  report?.id === item.id
                    ? 'border-ember text-bone'
                    : 'border-ink-700 text-ink-400 hover:border-ink-500 hover:text-bone'
                }`}
              >
                {item.label}
              </button>
            ))}
          </nav>

          {report !== null && (
            <>
              <section className="mt-6 sm:flex sm:gap-0" aria-label="Suite totals">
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

              <p className="mt-4 font-mono text-[11px] text-ink-600">
                {report.model_name ?? 'unknown model'} · {report.suite} ·{' '}
                {new Date(report.created_at).toISOString().replace('T', ' ').slice(0, 16)} UTC
              </p>

              {report.notes.length > 0 && (
                <ul className="mt-3 space-y-1">
                  {report.notes.map((note) => (
                    <li key={note} className="text-[12px] leading-relaxed text-ochre">
                      {note}
                    </li>
                  ))}
                </ul>
              )}

              <section className="mt-8" aria-labelledby="tasks-heading">
                <h2 id="tasks-heading" className="label-micro">
                  Tasks
                </h2>
                <ul className="mt-2">
                  {report.results.map((result) => (
                    <TaskRow key={result.task_id} result={result} />
                  ))}
                </ul>
              </section>

              <p className="mt-6 border-t border-ink-800 pt-3 text-[11px] leading-relaxed text-ink-600">
                {aggregate.judge ?? 'Judged items are scored by a model.'}
              </p>
            </>
          )}
        </>
      )}
    </div>
  )
}
