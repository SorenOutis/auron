import { useId, useState } from 'react'

import { AgentActivity } from '../AgentActivity'
import type { RunStatus, WorkflowStep } from '../../lib/api'
import { progressOf } from '../../lib/progress'
import { isActiveStatus } from '../../lib/status'
import type { TimelineItem } from '../../lib/timeline'
import { formatElapsed } from '../../lib/timeline'
import { useElapsed } from '../../lib/useElapsed'

function SparkIcon() {
  return (
    <svg
      viewBox="0 0 16 16"
      className="size-3 text-ink-600"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      aria-hidden="true"
    >
      <circle cx="8" cy="8" r="5.4" strokeDasharray="3 2.4" />
      <circle cx="8" cy="8" r="1.5" fill="currentColor" stroke="none" />
    </svg>
  )
}

function Caret({ open }: { open: boolean }) {
  return (
    <svg
      viewBox="0 0 12 12"
      className={`size-2.5 transition-transform duration-150 ${open ? 'rotate-90' : ''}`}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="m4 2.5 4 3.5-4 3.5" />
    </svg>
  )
}

/**
 * The run's thinking, shown as thinking.
 *
 * A chat interface has one convention worth keeping: the work is visible while it happens
 * and folded away once the answer exists. So this sits above the draft, stays open while
 * the engine is working, and closes itself into a receipt ("Thought for 4m 12s") when the
 * run finishes — unless the reader opened it by hand, in which case it stays where they
 * put it.
 *
 * Deliberately not a model's raw chain of thought: the engine does not emit one, and a
 * fabricated interior monologue would be the most confident lie on the page. What is
 * shown is what actually happened — each node, the evidence it produced, the time it took.
 */
export function ThinkingPanel({
  timeline,
  planned,
  steps,
  status,
  startedAt,
  completedAt,
  tokens,
}: {
  timeline: TimelineItem[]
  planned: string[]
  steps: WorkflowStep[]
  status: RunStatus
  startedAt: string | null
  completedAt: string | null
  tokens: number
}) {
  const bodyId = useId()
  // null means "no opinion": the panel follows the run. Opening it by hand pins it open;
  // collapsing it by hand pins it shut. A finished run never closes a panel the reader
  // deliberately opened.
  const [manualOpen, setManualOpen] = useState<boolean | null>(null)

  const progress = progressOf(planned, steps, status)
  // A parked run is not still thinking: the engine has stopped and is waiting on a
  // person, so the clock must stop with it rather than bill the wait to the run.
  const working = isActiveStatus(status) && status !== 'awaiting_approval'
  const waiting = status === 'awaiting_approval'
  const elapsed = useElapsed(startedAt, working ? null : completedAt, working)
  const open = manualOpen ?? working

  if (timeline.length === 0 && !working && !waiting) return null

  const label = working
    ? 'Thinking'
    : waiting
      ? 'Paused for your decision'
      : elapsed !== null
        ? `Thought for ${formatElapsed(elapsed)}`
        : 'Thought for a moment'

  const meta: string[] = []
  if (progress.total > 0 && (working || waiting)) {
    meta.push(`${progress.finished} of ${progress.total} steps`)
  } else if (timeline.length > 0) {
    meta.push(`${timeline.length} step${timeline.length === 1 ? '' : 's'}`)
  }
  if (working && elapsed !== null) meta.push(formatElapsed(elapsed))
  if (tokens > 0) meta.push(`${tokens.toLocaleString()} tokens`)

  return (
    <section className="mt-3 overflow-hidden rounded-card border border-hairline bg-white/[0.018]">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={bodyId}
        onClick={() => setManualOpen(!open)}
        className="group/title flex w-full items-center gap-2.5 px-3.5 py-2.5 text-left transition-colors hover:bg-white/[0.02] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-ember/40"
      >
        <SparkIcon />
        <span
          className={
            working
              ? 'think-shimmer text-[12px] font-medium'
              : 'text-[12px] font-medium text-ink-200'
          }
        >
          {label}
        </span>
        {meta.length > 0 && (
          <span className="truncate font-mono text-[10.5px] text-ink-600">{meta.join(' · ')}</span>
        )}
        <span className="ml-auto text-ink-600">
          <Caret open={open} />
        </span>
      </button>

      {(working || waiting) && (
        <div
          role="progressbar"
          aria-label="Run progress"
          aria-valuemin={0}
          aria-valuemax={progress.total > 0 ? progress.total : undefined}
          aria-valuenow={progress.total > 0 ? progress.finished : undefined}
          aria-valuetext={
            progress.total > 0
              ? `${progress.finished} of ${progress.total} planned steps finished`
              : waiting
                ? 'parked, waiting for your decision'
                : 'planning has not finished'
          }
          className="h-0.5 w-full overflow-hidden bg-white/[0.055]"
        >
          {progress.total > 0 ? (
            <div
              className={`h-full transition-[width] duration-500 ease-out ${
                progress.failed ? 'bg-rust' : waiting ? 'bg-ochre' : 'bg-ember'
              }`}
              style={{ width: `${progress.percent}%` }}
            />
          ) : (
            // Nothing to measure yet: a bar that sat still would say the run is stuck.
            <div className="bar-sweep h-full w-1/4 rounded-full bg-ember/70" />
          )}
        </div>
      )}

      {open && (
        <div id={bodyId} className="border-t border-hairline px-3.5 pb-3.5 pt-2">
          <AgentActivity items={timeline} live={working} heading={false} />
        </div>
      )}
    </section>
  )
}
