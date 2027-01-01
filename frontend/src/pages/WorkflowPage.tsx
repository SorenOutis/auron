import { useState } from 'react'

import { AgentActivity } from '../components/AgentActivity'
import { ExportLinks } from '../components/ExportLinks'
import { Markdown } from '../components/Markdown'
import { RunProgress } from '../components/RunProgress'
import { useRunMonitor } from '../features/runs/useRunMonitor'
import type {
  ApprovalDecision,
  DraftDiff,
  DraftDiffLineKind,
  RunDetail,
  RunEvent,
  RunStatus,
  WorkflowStep,
} from '../lib/api'
import { isActiveStatus } from '../lib/status'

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

/** The newest completed writer round that recorded what changed. The gate opens before
 *  the first review, so a draft delta only exists after a decision or a reviewer revision. */
function latestRevisionDiff(run: RunDetail): DraftDiff | null {
  let latest: DraftDiff | null = null
  for (const step of run.steps) {
    if (step.agent_name !== 'writer' || step.status !== 'completed') continue
    const output = step.output_json as { revision_diff?: DraftDiff } | null
    const diff = output?.revision_diff
    if (diff && Array.isArray(diff.lines) && (latest === null || diff.to_round > latest.to_round)) {
      latest = diff
    }
  }
  return latest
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

function diffLineTone(kind: DraftDiffLineKind): string {
  if (kind === 'added') return 'bg-moss/[0.07] text-moss'
  if (kind === 'removed') return 'bg-rust/[0.07] text-rust'
  return 'text-ink-500'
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
    <tr className="border-b border-hairline align-top">
      <td className="py-2.5 pr-4">
        <span className="font-mono text-[12px] text-bone">{step.step_key}</span>
        {/* The agent version is the first thing to drop on a narrow screen: at 390px it
            pushed "attempt 3" to wrap mid-token. */}
        <span className="ml-2 hidden text-[9.5px] text-ink-600 sm:inline">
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
    <li className="flex gap-4 border-b border-hairline py-2 last:border-b-0">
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

export function WorkflowPage({
  workflowId,
  onBack,
}: {
  workflowId: string
  /** Present when the page is opened from the chat: the conversation is still there. */
  onBack?: () => void
}) {
  //: The note attached to a revision request or a rejection. Required for both: "make it
  //: better" is not an instruction, and a rejection with no reason is not a review.
  const [approvalNote, setApprovalNote] = useState('')
  const {
    workflow,
    run,
    events,
    streaming,
    error,
    busy,
    deciding,
    planned,
    timeline,
    startRun,
    cancelRun,
    decide: decideRun,
    openRun,
  } = useRunMonitor(workflowId)

  //: The hash is sent back with the decision: it is the server's proof that the person
  //: decided on the draft that is still parked there.
  const draftHash = run?.draft_hash ?? null
  const draftPreview = run?.draft_preview ?? null
  const draftExcerpt =
    typeof draftPreview?.excerpt === 'string' ? draftPreview.excerpt : null
  const decide = async (decision: ApprovalDecision) => {
    await decideRun(decision, approvalNote.trim(), draftHash)
    setApprovalNote('')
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
  const outputLabel = run !== null ? outputLabelFor(run) : 'Deliverable'
  const active = run !== null && isActiveStatus(run.status)
  const cancelRequested = run?.cancel_requested_at != null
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
  const revisionDiff = run ? latestRevisionDiff(run) : null

  return (
    <div className="record space-y-5">
      {onBack !== undefined && (
        <button type="button" onClick={onBack} className="btn-quiet -ml-2">
          ← Back to conversation
        </button>
      )}
      <header>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-2xl">
            <p className="text-[10.5px] font-medium text-ink-500">Full record</p>
            <h1 className="mt-1.5 text-[24px] font-semibold leading-tight tracking-[-0.03em] text-bone">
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
                onClick={() => void startRun(run?.request_text ?? undefined)}
                disabled={busy || active}
                className="btn btn-primary"
              >
                {busy ? 'Working…' : active ? 'Running…' : run === null ? 'Start run' : 'Run again'}
              </button>
            )}
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 text-[11px] text-ink-500">
          <span className="inline-flex items-center gap-2 rounded-md bg-badge px-2.5 py-1">
            <span className={`glyph ${status.glyph}`} aria-hidden="true" />
            <span className={status.tone}>{status.label}</span>
          </span>
          {run !== null && <span className="tabular-nums">run {run.run_number}</span>}
          {run !== null && (
            <span className="tabular-nums">{duration(run.started_at, run.completed_at)}</span>
          )}
          {run !== null && (
            <span className="tabular-nums">{(run.tokens_in + run.tokens_out).toLocaleString()} tokens</span>
          )}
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

        {run !== null && (
          <RunProgress
            planned={planned}
            steps={run.steps}
            status={run.status}
            startedAt={run.started_at}
            completedAt={run.completed_at}
          />
        )}

        {error !== null && (
          <p
            role="alert"
            className="mt-4 rounded-xl border border-rust/20 bg-rust/[0.07] px-3 py-2 text-[12px] text-rust"
          >
            {error}
          </p>
        )}

        {run !== null && run.status === 'completed_with_findings' && (
          <div className="mt-4 rounded-xl border border-rust/20 bg-rust/[0.06] p-3.5">
            <p className="flex items-center gap-2 text-[11px] font-semibold text-rust">
              <span className="glyph glyph-bad" aria-hidden="true" />
              Delivered with {run.findings.length} unresolved finding
              {run.findings.length === 1 ? '' : 's'}
            </p>
            <p className="mt-1.5 text-[12px] leading-relaxed text-ink-300">
              The checks did not clear this result. Read the verification section below before
              relying on it.
            </p>
          </div>
        )}

        {run !== null && run.error_code !== null && (
          <div className="mt-4 rounded-xl border border-rust/20 bg-rust/[0.06] p-3.5">
            <p className="flex items-center gap-2 text-[11px] font-semibold text-rust">
              <span className="glyph glyph-bad" aria-hidden="true" />
              Run failed · {run.error_code}
            </p>
            <p className="mt-1.5 text-[12px] leading-relaxed text-ink-300">{run.error_message}</p>
          </div>
        )}
      </header>

        {run !== null && run.awaiting_approval && (
          <section aria-labelledby="approval-heading" className="!border-ochre/25 !bg-ochre/[0.045]">
            <h2 id="approval-heading" className="label-micro">
              Approval required
            </h2>
            <p className="mt-2 max-w-2xl text-[12px] leading-relaxed text-ink-300">
              The plan asked for a person to sign this off, so the run is parked here with its
              draft, sources, and findings intact. Nothing is delivered until you decide.
            </p>

            {draftHash !== null && (
              <details className="mt-3 rounded-lg border border-hairline bg-surface-subtle px-3 py-2">
                <summary className="cursor-pointer text-[11px] font-medium text-ink-400">
                  The draft this decision covers
                  <span className="ml-2 font-mono text-[10px] font-normal text-ink-600">
                    sha256 {draftHash.slice(0, 12)}…
                  </span>
                </summary>
                {draftPreview !== null && (
                  <p className="mt-2 text-[11px] text-ink-500">
                    {draftPreview.words.toLocaleString()} words ·{' '}
                    {draftPreview.characters.toLocaleString()} characters · round{' '}
                    {draftPreview.round}
                  </p>
                )}
                {draftExcerpt !== null && (
                  <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-evidence p-2.5 text-[11px] leading-relaxed text-ink-400">
                    {draftExcerpt}
                  </pre>
                )}
                <p className="mt-2 text-[10.5px] leading-relaxed text-ink-600">
                  The hash travels with your decision. If the draft changes while this page is
                  open, the decision is refused rather than recorded against a draft you never
                  read.
                </p>
              </details>
            )}

            <label
              htmlFor="approval-note"
              className="mt-4 block text-[11px] font-medium text-ink-400"
            >
              Note
            </label>
            <textarea
              id="approval-note"
              value={approvalNote}
              onChange={(event) => setApprovalNote(event.target.value)}
              rows={2}
              placeholder="Required to request a revision or reject: say what is wrong."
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
          <AgentActivity items={timeline} live={active} />

          {events.length > 0 && (
            <details className="rounded-card border border-hairline bg-surface-subtle px-4 py-3">
              <summary className="cursor-pointer text-[11.5px] font-medium text-ink-500 hover:text-ink-300">
                Event log · {events.length}
              </summary>
              {/* The record underneath the narrative. The timeline can be read; this can be
                  matched against a bug report. */}
              <ol className="mt-2 border-t border-hairline">
                {events.map((event) => (
                  <EventLine key={event.id} event={event} />
                ))}
              </ol>
            </details>
          )}

          <section aria-labelledby="steps-heading">
            <h2 id="steps-heading" className="label-micro">
              Steps
            </h2>
            <div className="overflow-x-auto">
            <table className="mt-3 w-full border-collapse text-left">
              <thead>
                <tr className="border-y border-hairline">
                  {['Step', 'Model', 'Status', 'Tokens out', 'Latency'].map((heading, index) => (
                    <th
                      key={heading}
                      scope="col"
                      className={`py-2.5 text-[10.5px] font-medium text-ink-600 ${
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
              <ul className="mt-3 space-y-1.5 border-t border-hairline pt-3">
                {warnings.map((warning) => (
                  <li key={warning} className="text-[12px] leading-relaxed text-ochre">
                    {warning}
                  </li>
                ))}
              </ul>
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
              <article className="mt-4 max-w-[68ch] text-[14.5px] leading-[1.75]">
                <Markdown source={run.final_output} />
              </article>
            </section>
          )}

          {revisionDiff !== null && revisionDiff.lines.length > 0 && (
            <section aria-labelledby="revision-heading">
              <div className="flex items-baseline justify-between">
                <h2 id="revision-heading" className="label-micro">
                  Revision
                </h2>
                <span className="font-mono text-[10px] text-ink-600">
                  <span className="text-moss">+{revisionDiff.added}</span>{' '}
                  <span className="text-rust">−{revisionDiff.removed}</span>
                </span>
              </div>
              <p className="mt-2 max-w-2xl text-[12px] leading-relaxed text-ink-400">
                What changed in round {revisionDiff.to_round} compared with round{' '}
                {revisionDiff.from_round}.
              </p>
              <ol
                aria-label={`Changes in revision round ${revisionDiff.to_round}`}
                className="mt-2 overflow-hidden rounded-lg border border-hairline bg-evidence"
              >
                {revisionDiff.lines.map((line, index) => (
                  <li
                    key={`${index}-${line.kind}`}
                    className={'flex gap-2 px-2 py-0.5 font-mono text-[10.5px] leading-relaxed ' + diffLineTone(line.kind)}
                  >
                    <span className="sr-only">
                      {line.kind === 'added'
                        ? 'Added: '
                        : line.kind === 'removed'
                          ? 'Removed: '
                          : 'Unchanged: '}
                    </span>
                    <span aria-hidden="true" className="w-2 shrink-0 select-none">
                      {line.kind === 'added' ? '+' : line.kind === 'removed' ? '−' : ' '}
                    </span>
                    <span className="min-w-0 whitespace-pre-wrap break-words">{line.text || ' '}</span>
                  </li>
                ))}
              </ol>
              {revisionDiff.truncated && (
                <p className="mt-1.5 text-[10px] text-ink-600">
                  Only the first changes are shown. Read the deliverable above for the rest.
                </p>
              )}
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

              <ul className="mt-2 divide-y divide-hairline border-t border-hairline">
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
                  className="mt-4 flex flex-wrap items-baseline gap-x-4 border-t border-hairline pt-3"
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
                  <ul className="mt-2 divide-y divide-hairline border-t border-hairline">
                    {run.findings.map((finding, index) => (
                      <li key={`${finding.kind}-${index}`} className="flex gap-4 py-2.5">
                        <span
                          className={`w-16 shrink-0 text-[10px] font-semibold uppercase tracking-[0.06em] ${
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
              <div className="mt-3">
                <ExportLinks runId={run.id} />
              </div>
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
          <table className="mt-3 w-full border-collapse text-left">
            <thead>
              <tr className="border-y border-hairline">
                {['Run', 'Status', 'Duration', 'Tokens', ''].map((heading, index) => (
                  <th
                    key={heading || 'open'}
                    scope="col"
                    className={`py-2.5 text-[10.5px] font-medium text-ink-600 ${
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
                    className={`border-b border-hairline ${current ? 'bg-surface-active' : ''}`}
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
                        <span className="text-[10px] font-medium text-ink-600">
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

      <p className="px-1 text-[10.5px] text-ink-600">
        Last updated {formatWhen(workflow.updated_at)}
      </p>
    </div>
  )
}
