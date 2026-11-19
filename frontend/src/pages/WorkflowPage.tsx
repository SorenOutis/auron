import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { Markdown } from '../components/Markdown'
import { describeError } from '../features/auth/AuthContext'
import { api } from '../lib/api'
import type {
  ApprovalDecision,
  RunDetail,
  RunEvent,
  RunStatus,
  WorkflowDetail,
  WorkflowStep,
} from '../lib/api'
import { isTerminalEvent, subscribeToRun } from '../lib/events'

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

/** How many events the monitor keeps in the DOM. A long run can emit dozens; the run
 *  record, not this list, is the complete history. */
const MAX_EVENTS = 50

// The button says "Approve"; the record says what happened.
const DECISION_LABELS: Record<string, string> = {
  approve: 'approved',
  revise: 'revision requested',
  reject: 'rejected',
}

/** `final_output` holds each draft as soon as the writer produces one, so a run that is
 *  parked at the gate or still verifying has text there. Calling it a deliverable before
 *  anyone approved it tells the reader the work is finished when it is what they are being
 *  asked to judge. */
function outputLabelFor(run: RunDetail): string {
  if (run.awaiting_approval) return 'Draft — awaiting your decision'
  if (run.status === 'completed' || run.status === 'completed_with_findings') return 'Deliverable'
  return 'Draft so far'
}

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

function formatClock(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '--:--:--'
  return date.toLocaleTimeString(undefined, {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  })
}

function duration(from: string | null, to: string | null): string {
  if (from === null || to === null) return '—'
  const ms = new Date(to).getTime() - new Date(from).getTime()
  if (!Number.isFinite(ms) || ms < 0) return '—'
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`
}

/** Tone per event type. Colour never carries the meaning on its own: the type is
 *  always printed, so this only groups the eye. */
function eventTone(type: string): string {
  if (type.endsWith('failed') || type === 'budget.exceeded' || type === 'run.failed') {
    return 'text-rust'
  }
  if (type === 'provider.switched' || type.endsWith('retrying') || type === 'run.cancel_requested') {
    return 'text-ochre'
  }
  if (type === 'run.completed') return 'text-moss'
  if (type === 'run.cancelled') return 'text-ink-400'
  return 'text-ink-300'
}

function eventDetail(event: RunEvent): string | null {
  // `data` is always an object on the wire; the fallback exists so a shape change is a
  // blank detail line rather than a crashed page.
  const data = event.data ?? {}
  const parts: string[] = []

  if (typeof data.step_key === 'string') parts.push(data.step_key)
  if (typeof data.model === 'string') {
    parts.push(
      typeof data.provider === 'string' ? `${data.model} · ${data.provider}` : data.model,
    )
  }
  if (typeof data.query === 'string') parts.push(`"${data.query}"`)
  if (typeof data.results === 'number') parts.push(`${data.results} results`)
  if (typeof data.source_count === 'number') parts.push(`${data.source_count} sources`)
  if (typeof data.tokens_out === 'number') parts.push(`${data.tokens_out} tokens out`)
  if (typeof data.error_code === 'string') parts.push(data.error_code)
  if (typeof data.reason === 'string') parts.push(data.reason)

  return parts.length > 0 ? parts.join(' · ') : null
}

function StepRow({ step }: { step: WorkflowStep }) {
  const failed = step.status === 'failed'
  return (
    <tr className="border-b border-ink-800 align-top">
      <td className="py-2.5 pr-4">
        <span className="font-mono text-[12px] text-bone">{step.step_key}</span>
        {/* The agent version is the first thing to drop on a narrow screen: at 390px it
            pushed "attempt 3" to wrap mid-token. */}
        <span className="ml-2 hidden font-mono text-[10px] uppercase tracking-[0.1em] text-ink-600 sm:inline">
          {step.agent_version}
        </span>
        {step.attempt > 1 && (
          <span className="ml-2 whitespace-nowrap font-mono text-[10px] text-ochre">
            attempt {step.attempt}
          </span>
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
      <td className="hidden py-2.5 pr-4 text-right font-mono text-[11px] text-ink-500 sm:table-cell">
        {step.tokens_out}
      </td>
      <td className="hidden py-2.5 pr-0 text-right font-mono text-[11px] text-ink-500 sm:table-cell">
        {step.latency_ms} ms
      </td>
    </tr>
  )
}

function EventLine({ event }: { event: RunEvent }) {
  const detail = eventDetail(event)
  return (
    <li className="flex gap-4 border-b border-ink-800 py-2 last:border-b-0">
      <span className="w-16 shrink-0 font-mono text-[10px] text-ink-600">
        {formatClock(event.created_at)}
      </span>
      <div className="min-w-0">
        <span className={`font-mono text-[11px] ${eventTone(event.type)}`}>{event.type}</span>
        {event.message !== null && (
          <p className="mt-0.5 text-[12px] leading-relaxed text-ink-300">{event.message}</p>
        )}
        {detail !== null && (
          <p className="mt-0.5 font-mono text-[10px] text-ink-600">{detail}</p>
        )}
      </div>
    </li>
  )
}

export function WorkflowPage({ workflowId }: { workflowId: string }) {
  const [workflow, setWorkflow] = useState<WorkflowDetail | null>(null)
  const [run, setRun] = useState<RunDetail | null>(null)
  const [events, setEvents] = useState<RunEvent[]>([])
  const [streaming, setStreaming] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  //: The note attached to a revision request or a rejection. Required for both: "make it
  //: better" is not an instruction, and a rejection with no reason is not a review.
  const [approvalNote, setApprovalNote] = useState('')
  const [deciding, setDeciding] = useState(false)
  const pollTimer = useRef<number | null>(null)
  //: Guards against a late event from a previous run appending to the current list.
  const eventsRunId = useRef<string | null>(null)
  const selectedRunId = useRef<string | null>(null)

  const loadRun = useCallback(async (runId: string) => {
    const detail = await api.getRun(runId)
    selectedRunId.current = runId
    setRun(detail)
    return detail
  }, [])

  const refresh = useCallback(
    async (preferredRunId?: string) => {
      try {
        const detail = await api.getWorkflow(workflowId)
        setWorkflow(detail)
        const target = preferredRunId ?? selectedRunId.current ?? detail.runs[0]?.id
        const exists = target !== null && detail.runs.some((item) => item.id === target)
        const runId = exists ? target : detail.runs[0]?.id
        if (runId !== undefined) {
          await loadRun(runId)
        } else {
          setRun(null)
        }
        setError(null)
        return detail
      } catch (caught) {
        setError(describeError(caught))
        return null
      }
    },
    [workflowId, loadRun],
  )

  useEffect(() => {
    void refresh()
  }, [refresh])

  // Load the recorded event log for the selected run. Cheap and bounded, and it means a
  // reopened run shows what happened without waiting for a stream to replay.
  useEffect(() => {
    if (run === null) {
      setEvents([])
      return
    }
    eventsRunId.current = run.id
    let cancelled = false
    void api
      .getRunEvents(run.id)
      .then((history) => {
        if (!cancelled && eventsRunId.current === run.id) {
          setEvents(history.slice(-MAX_EVENTS).reverse())
        }
      })
      .catch(() => {
        // The log is advisory; the run record above it is authoritative.
      })
    return () => {
      cancelled = true
    }
  }, [run?.id])

  // Live tail while the run is in flight. The stream is a convenience: terminal events
  // and any reconnect both trigger a refetch of the run record, which is the truth.
  useEffect(() => {
    if (run === null || !isActive(run.status)) return

    setStreaming(true)
    const runId = run.id
    const unsubscribe = subscribeToRun(runId, {
      onEvent: (event) => {
        if (eventsRunId.current !== runId) return
        setEvents((current) => {
          if (current.some((item) => item.id === event.id)) return current
          return [event, ...current].slice(0, MAX_EVENTS)
        })
        if (isTerminalEvent(event.type)) {
          setStreaming(false)
          void loadRun(runId).catch((caught: unknown) => setError(describeError(caught)))
          void refresh(runId)
        }
      },
      onResync: () => {
        // The server told us it fell behind: resubscribe from scratch by refetching, and
        // the next mount replays everything from the database.
        void loadRun(runId).catch((caught: unknown) => setError(describeError(caught)))
      },
      onClosed: () => setStreaming(false),
    })

    return () => {
      unsubscribe()
      setStreaming(false)
    }
  }, [run?.id, run?.status, loadRun, refresh])

  // Safety net: a slow poll while active, so a stream that never opened (wrong proxy,
  // older browser) cannot leave the page frozen on "running" forever.
  useEffect(() => {
    if (run === null || !isActive(run.status)) return

    pollTimer.current = window.setTimeout(() => {
      // Refreshes the workflow as well as the run: the history list below is built from
      // the workflow's runs, and a row still reading "queued" next to a header reading
      // "planning" is the kind of small lie this project keeps trying not to tell.
      void refresh(run.id).catch((caught: unknown) => setError(describeError(caught)))
    }, 3000)

    return () => {
      if (pollTimer.current !== null) window.clearTimeout(pollTimer.current)
    }
  }, [run, refresh])

  const startRun = async () => {
    setBusy(true)
    setError(null)
    try {
      const { run: started } = await api.startRun(workflowId, crypto.randomUUID())
      selectedRunId.current = started.id
      await loadRun(started.id)
      await refresh(started.id)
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

  const decide = async (decision: ApprovalDecision) => {
    if (run === null) return
    setDeciding(true)
    setError(null)
    try {
      await api.decideApproval(run.id, decision, approvalNote.trim())
      setApprovalNote('')
      // The run may already be finished (approve, reject) or about to resume (revise), so
      // read it again rather than assuming a status.
      await loadRun(run.id)
      await refresh(run.id)
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      setDeciding(false)
    }
  }

  const openRun = async (runId: string) => {
    setError(null)
    try {
      await loadRun(runId)
    } catch (caught) {
      setError(describeError(caught))
    }
  }

  //: The planned node sequence is carried by the `plan.created` event, which is the
  //: engine's own statement of what this run intends to do (after masking branches the
  //: build cannot execute). Deriving it in the client would be a second, drifting copy.
  const planned = useMemo(() => {
    const source = events.find((event) => event.type === 'plan.created')
    const steps = source?.data?.steps
    return Array.isArray(steps) ? steps.filter((item): item is string => typeof item === 'string') : []
  }, [events])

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
  const outputLabel = run !== null ? outputLabelFor(run) : 'Deliverable'
  const active = run !== null && isActive(run.status)
  const cancelRequested = run?.cancel_requested_at != null
  const finishedSteps = run?.steps.filter((step) => step.status === 'completed').length ?? 0
  // Deduplicated, order preserved: a revision round repeats the same warning, and the
  // list is meant to be read, not counted.
  const warnings = run
    ? [
        ...new Set(
          run.steps.flatMap((step) => {
            const output = step.output_json as { warnings?: unknown } | null
            const list = output?.warnings
            return Array.isArray(list)
              ? list.filter((item): item is string => typeof item === 'string')
              : []
          }),
        ),
      ]
    : undefined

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
              <button
                type="button"
                onClick={() => void cancelRun()}
                disabled={busy || cancelRequested}
                className="btn"
              >
                {cancelRequested ? 'Cancelling…' : 'Cancel run'}
              </button>
            )}
            {run?.awaiting_approval !== true && (
              <button
                type="button"
                onClick={() => void startRun()}
                disabled={busy || active}
                className="btn btn-primary"
              >
                {busy ? 'Working…' : active ? 'Running…' : run === null ? 'Start run' : 'Run again'}
              </button>
            )}
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-2 font-mono text-[11px] text-ink-500">
          <span className="flex items-center gap-2">
            <span className={`glyph ${status.glyph}`} aria-hidden="true" />
            <span className={status.tone}>{status.label}</span>
          </span>
          {run !== null && <span>run {run.run_number}</span>}
          {run !== null && <span>{duration(run.started_at, run.completed_at)}</span>}
          {run !== null && <span>{run.tokens_in + run.tokens_out} tokens</span>}
          {run?.fallback_used === true && <span className="text-ochre">fallback used</span>}
          {active && (
            <span className="flex items-center gap-2">
              <span className={`glyph ${streaming ? 'glyph-ok' : 'glyph-idle'}`} aria-hidden="true" />
              <span>{streaming ? 'live' : 'reconnecting'}</span>
            </span>
          )}
          {cancelRequested && active && (
            <span className="text-ochre">cancellation requested</span>
          )}
        </div>

        {error !== null && (
          <p
            role="alert"
            className="mt-4 border-l-2 border-rust bg-rust/5 py-1.5 pl-3 text-[12px] text-rust"
          >
            {error}
          </p>
        )}

        {run !== null && run.status === 'completed_with_findings' && (
          <div className="mt-4 border-l-2 border-rust pl-3">
            <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-rust">
              Delivered with {run.findings.length} unresolved finding
              {run.findings.length === 1 ? '' : 's'}
            </p>
            <p className="mt-1 text-[12px] leading-relaxed text-ink-300">
              The checks did not clear this result. Read the verification section below before
              relying on it.
            </p>
          </div>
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

        {run !== null && run.awaiting_approval && (
          <section
            aria-labelledby="approval-heading"
            className="border border-ink-700 p-4"
          >
            <h2 id="approval-heading" className="label-micro">
              Approval required
            </h2>
            <p className="mt-2 max-w-2xl text-[12px] leading-relaxed text-ink-300">
              The plan asked for a person to sign this off, so the run is parked here with its
              draft, sources, and findings intact. Nothing is delivered until you decide.
            </p>

            <label
              htmlFor="approval-note"
              className="mt-4 block font-mono text-[10px] uppercase tracking-[0.12em] text-ink-500"
            >
              Note
            </label>
            <textarea
              id="approval-note"
              value={approvalNote}
              onChange={(event) => setApprovalNote(event.target.value)}
              rows={2}
              placeholder="Required to request a revision or reject: say what is wrong."
              // The shared `.field` affordance: an underline, not a box. A bordered box
              // inside a bordered panel reads as two frames, and every other input in
              // Auron is a rule.
              className="field mt-1.5 resize-y"
            />

            <div className="mt-3 flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void decide('approve')}
                disabled={deciding}
                className="btn btn-primary"
              >
                {deciding ? 'Working…' : 'Approve and deliver'}
              </button>
              <button
                type="button"
                onClick={() => void decide('revise')}
                disabled={deciding || approvalNote.trim() === ''}
                title={
                  approvalNote.trim() === ''
                    ? 'Add a note saying what to change'
                    : undefined
                }
                className="btn"
              >
                Request revision
              </button>
              <button
                type="button"
                onClick={() => void decide('reject')}
                disabled={deciding || approvalNote.trim() === ''}
                className="btn btn-danger"
              >
                Reject
              </button>
            </div>
            <p className="mt-2 text-[11px] leading-relaxed text-ink-500">
              A revision sends this draft back to the writer with your note, inside the
              round budget the plan set. Rejecting ends the run and keeps it on the record.
            </p>
          </section>
        )}

      {run === null ? (
        <p className="text-[13px] text-ink-500">
          This workflow has not run yet. Starting it plans the task, retrieves sources, and
          writes the draft.
        </p>
      ) : (
        <>
          {planned.length > 0 && (
            <section aria-labelledby="progress-heading">
              <h2 id="progress-heading" className="label-micro">
                {active ? 'Progress' : 'Plan'}
              </h2>
              <p className="mt-2 text-[12px] text-ink-400">
                <span className="font-mono text-bone">
                  {finishedSteps} of {planned.length}
                </span>{' '}
                planned steps finished
                {planned.length !== run.steps.length && (
                  <span className="text-ink-600">
                    {' '}
                    · the plan covers {planned.length}, the run recorded {run.steps.length}
                  </span>
                )}
              </p>
              <ul className="mt-2 flex flex-wrap gap-x-5 gap-y-1 font-mono text-[11px]">
                {planned.map((node) => {
                  const done = run.steps.some(
                    (step) =>
                      step.step_key.split('.')[0] === node && step.status === 'completed',
                  )
                  const failed = run.steps.some(
                    (step) => step.step_key.split('.')[0] === node && step.status === 'failed',
                  )
                  return (
                    <li
                      key={node}
                      className={`flex items-center gap-2 ${failed ? 'text-rust' : done ? 'text-moss' : 'text-ink-500'}`}
                    >
                      <span
                        className={`glyph ${failed ? 'glyph-bad' : done ? 'glyph-ok' : 'glyph-idle'}`}
                        aria-hidden="true"
                      />
                      {node}
                    </li>
                  )
                })}
              </ul>
            </section>
          )}

          {events.length > 0 && (
            <section aria-labelledby="activity-heading">
              <div className="flex items-baseline justify-between">
                <h2 id="activity-heading" className="label-micro">
                  {active ? 'Activity' : 'Recorded activity'}
                </h2>
                <span className="font-mono text-[10px] text-ink-600">
                  {events.length} event{events.length === 1 ? '' : 's'}
                </span>
              </div>
              <ol className="mt-2 border-t border-ink-800">
                {events.map((event) => (
                  <EventLine key={event.id} event={event} />
                ))}
              </ol>
            </section>
          )}

          <section aria-labelledby="steps-heading">
            <h2 id="steps-heading" className="label-micro">
              Steps
            </h2>
            <div className="overflow-x-auto">
            <table className="mt-2 w-full border-collapse text-left">
              <thead>
                <tr className="border-y border-ink-800">
                  {['Step', 'Model', 'Status', 'Tokens out', 'Latency'].map((heading, index) => (
                    <th
                      key={heading}
                      scope="col"
                      className={`py-2 font-mono text-[10px] font-normal uppercase tracking-[0.12em] text-ink-600 ${
                        index >= 3 ? 'pr-4 text-right last:pr-0' : 'pr-4'
                      } ${index >= 3 ? 'hidden sm:table-cell' : ''}`}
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
            </div>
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
                  {outputLabel}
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

          {(run.findings.length > 0 || run.reviews.length > 0) && (
            <section aria-labelledby="verification-heading">
              <div className="flex items-baseline justify-between">
                <h2 id="verification-heading" className="label-micro">
                  Verification
                </h2>
                <span className="font-mono text-[10px] text-ink-600">
                  {run.reviews.length} review{run.reviews.length === 1 ? '' : 's'}
                </span>
              </div>

              <ul className="mt-2 divide-y divide-ink-800 border-t border-ink-800">
                {run.reviews.map((review) => (
                  <li key={review.round} className="flex flex-wrap items-baseline gap-x-4 py-2.5">
                    <span className="font-mono text-[11px] text-ink-500">round {review.round}</span>
                    {/* A verdict is a status, so it carries a glyph and a word: the tone
                        alone would not survive a monochrome screen or a reader who cannot
                        distinguish moss from rust. */}
                    <span className="flex items-center gap-2">
                      <span
                        className={`glyph ${
                          review.verdict === 'approve'
                            ? 'glyph-ok'
                            : review.verdict === 'reject'
                              ? 'glyph-bad'
                              : 'glyph-warn'
                        }`}
                        aria-hidden="true"
                      />
                      <span
                        className={`font-mono text-[11px] ${
                          review.verdict === 'approve'
                            ? 'text-moss'
                            : review.verdict === 'reject'
                              ? 'text-rust'
                              : 'text-ochre'
                        }`}
                      >
                        {review.verdict}
                      </span>
                    </span>
                    <span className="min-w-0 flex-1 text-[12px] leading-relaxed text-ink-400">
                      {review.feedback.length > 0
                        ? review.feedback.join(' · ')
                        : review.verdict === 'approve'
                          ? 'no changes requested'
                          : 'no notes recorded'}
                    </span>
                  </li>
                ))}
                {run.reviews.length === 0 && (
                  <li className="py-3 text-[12px] text-ink-500">
                    This run did not reach the review step.
                  </li>
                )}
              </ul>

              {run.approvals.map((approval) => (
                <div
                  key={`${approval.actor}-${approval.created_at}`}
                  className="mt-4 flex flex-wrap items-baseline gap-x-4 border-t border-ink-800 pt-3"
                >
                  <span className="font-mono text-[11px] text-ink-500">a person</span>
                  <span className="flex items-center gap-2">
                    <span
                      className={`glyph ${
                        approval.decision === 'approve'
                          ? 'glyph-ok'
                          : approval.decision === 'reject'
                            ? 'glyph-bad'
                            : 'glyph-warn'
                      }`}
                      aria-hidden="true"
                    />
                    <span
                      className={`font-mono text-[11px] ${
                        approval.decision === 'approve'
                          ? 'text-moss'
                          : approval.decision === 'reject'
                            ? 'text-rust'
                            : 'text-ochre'
                      }`}
                    >
                      {DECISION_LABELS[approval.decision] ?? approval.decision}
                    </span>
                  </span>
                  <span className="min-w-0 flex-1 text-[12px] leading-relaxed text-ink-400">
                    {approval.note || 'no note recorded'}
                  </span>
                </div>
              ))}

              {run.findings.length > 0 && (
                <>
                  <p className="mt-5 text-[11px] leading-relaxed text-ink-500">
                    Citation findings are mechanical: the label does not exist in this run's
                    sources. Support findings are a model's judgement about whether a source backs
                    a claim.
                  </p>
                  <ul className="mt-2 divide-y divide-ink-800 border-t border-ink-800">
                    {run.findings.map((finding, index) => (
                      <li key={`${finding.kind}-${index}`} className="flex gap-4 py-2.5">
                        <span
                          className={`w-16 shrink-0 font-mono text-[10px] uppercase tracking-[0.1em] ${
                            finding.severity === 'high'
                              ? 'text-rust'
                              : finding.severity === 'medium'
                                ? 'text-ochre'
                                : 'text-ink-500'
                          }`}
                        >
                          {finding.severity}
                        </span>
                        <div className="min-w-0">
                          <p className="text-[12px] leading-relaxed text-ink-300">
                            {finding.detail}
                          </p>
                          <p className="mt-0.5 font-mono text-[10px] text-ink-600">
                            {finding.kind}
                            {finding.claim !== '' && ` · ${finding.claim}`}
                          </p>
                        </div>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </section>
          )}

          {!active && (
            <section aria-labelledby="export-heading">
              <h2 id="export-heading" className="label-micro">
                Export
              </h2>
              <p className="mt-2 flex flex-wrap items-center gap-4 text-[12px] text-ink-400">
                <a
                  href={api.exportUrl(run.id, 'md')}
                  className="underline decoration-ink-600 underline-offset-4 hover:text-bone"
                >
                  Markdown
                </a>
                <span className="text-ink-700" aria-hidden="true">
                  /
                </span>
                <a
                  href={api.exportUrl(run.id, 'json')}
                  className="underline decoration-ink-600 underline-offset-4 hover:text-bone"
                >
                  JSON · full record
                </a>
              </p>
            </section>
          )}
        </>
      )}

      {workflow.runs.length > 1 && (
        <section aria-labelledby="history-heading">
          <h2 id="history-heading" className="label-micro">
            Run history
          </h2>
          <div className="overflow-x-auto">
          <table className="mt-2 w-full border-collapse text-left">
            <thead>
              <tr className="border-y border-ink-800">
                {['Run', 'Status', 'Duration', 'Tokens', ''].map((heading, index) => (
                  <th
                    key={heading || 'open'}
                    scope="col"
                    className={`py-2 font-mono text-[10px] font-normal uppercase tracking-[0.12em] text-ink-600 ${
                      index === 3 ? 'pr-4 text-right' : 'pr-4'
                    } ${index === 2 ? 'hidden sm:table-cell' : ''}`}
                  >
                    {heading}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {workflow.runs.map((entry) => {
                const tone = statusTone(entry.status)
                const current = run?.id === entry.id
                return (
                  <tr
                    key={entry.id}
                    className={`border-b border-ink-800 ${current ? 'bg-ink-900/40' : ''}`}
                  >
                    <td className="py-2.5 pr-4 font-mono text-[12px] text-bone">
                      {entry.run_number}
                      <span className="ml-2 text-[10px] text-ink-600">{formatWhen(entry.created_at)}</span>
                    </td>
                    <td className="py-2.5 pr-4">
                      <span className="flex items-center gap-2 font-mono text-[11px]">
                        <span className={`glyph ${tone.glyph}`} aria-hidden="true" />
                        <span className={tone.tone}>{tone.label}</span>
                      </span>
                    </td>
                    <td className="hidden py-2.5 pr-4 font-mono text-[11px] text-ink-500 sm:table-cell">
                      {duration(entry.started_at, entry.completed_at)}
                    </td>
                    <td className="py-2.5 pr-4 text-right font-mono text-[11px] text-ink-500">
                      {entry.tokens_in + entry.tokens_out}
                    </td>
                    <td className="py-2.5 pr-0 text-right">
                      {current ? (
                        <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-ink-600">
                          open
                        </span>
                      ) : (
                        <button
                          type="button"
                          onClick={() => void openRun(entry.id)}
                          className="font-mono text-[11px] underline decoration-ink-600 underline-offset-4 hover:text-bone"
                        >
                          open run {entry.run_number}
                        </button>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          </div>
        </section>
      )}

      <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-ink-600">
        Last updated {formatWhen(workflow.updated_at)}
      </p>
    </div>
  )
}
