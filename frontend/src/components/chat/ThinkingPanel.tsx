import { useId, useState } from 'react'

import { AgentActivity } from '../AgentActivity'
import type { RunStatus, WorkflowStep } from '../../lib/api'
import { progressOf } from '../../lib/progress'
import { isActiveStatus } from '../../lib/status'
import type { TimelineItem } from '../../lib/timeline'
import { formatElapsed } from '../../lib/timeline'
import { useElapsed } from '../../lib/useElapsed'

const NODE_LABELS: Record<string, string> = {
  orchestrator: 'Plan',
  research: 'Research',
  analysis: 'Analysis',
  writer: 'Write',
  fact_check: 'Fact check',
  review: 'Review',
}

function StatusBadge({
  working,
  waiting,
  failed,
}: {
  working: boolean
  waiting: boolean
  failed: boolean
}) {
  if (working) {
    return (
      <span
        aria-hidden="true"
        className="flex size-5 shrink-0 items-center justify-center rounded-md bg-ember-tint text-ember"
      >
        <span className="size-1.5 rounded-full bg-ember marker-live" />
      </span>
    )
  }
  if (waiting) {
    return (
      <span
        aria-hidden="true"
        className="flex size-5 shrink-0 items-center justify-center rounded-md bg-ochre/12 text-ochre"
      >
        <svg viewBox="0 0 12 12" className="size-2.5" fill="currentColor">
          <rect x="2.75" y="2.25" width="2.2" height="7.5" rx="0.8" />
          <rect x="7.05" y="2.25" width="2.2" height="7.5" rx="0.8" />
        </svg>
      </span>
    )
  }
  if (failed) {
    return (
      <span
        aria-hidden="true"
        className="flex size-5 shrink-0 items-center justify-center rounded-md bg-rust/12 text-rust"
      >
        <svg
          viewBox="0 0 12 12"
          className="size-2.5"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.7"
          strokeLinecap="round"
        >
          <path d="M3 3l6 6M9 3 3 9" />
        </svg>
      </span>
    )
  }
  return (
    <span
      aria-hidden="true"
      className="flex size-5 shrink-0 items-center justify-center rounded-md bg-moss/12 text-moss"
    >
      <svg
        viewBox="0 0 12 12"
        className="size-2.5"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M2.5 6.2 4.8 8.5 9.5 3.5" />
      </svg>
    </span>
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

function stageState(node: string, steps: WorkflowStep[]): 'done' | 'running' | 'failed' | 'pending' {
  const matches = steps.filter(
    (s) => s.step_key === node || s.step_key.startsWith(`${node}.`),
  )
  if (matches.length === 0) return 'pending'
  const latest = matches[matches.length - 1]
  if (latest.status === 'running' || latest.status === 'queued') return 'running'
  if (latest.status === 'failed' || latest.status === 'cancelled') return 'failed'
  if (latest.status === 'completed' || latest.status === 'completed_with_findings') return 'done'
  return 'pending'
}

/**
 * The run's thinking, shown as a calm Apple HIG × Linear disclosure card.
 *
 * Stays open while the engine is working and folds into a receipt ("Thought for 4m 12s")
 * once the run finishes — unless the reader opened it by hand, in which case it stays
 * where they put it.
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
  const [manualOpen, setManualOpen] = useState<boolean | null>(null)

  const progress = progressOf(planned, steps, status)
  const working = isActiveStatus(status) && status !== 'awaiting_approval'
  const waiting = status === 'awaiting_approval'
  const failed = status === 'failed' || status === 'cancelled' || progress.failed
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

  const containerTone = working
    ? 'border-ember/25 bg-surface shadow-card'
    : waiting
      ? 'border-ochre/30 bg-surface shadow-card'
      : 'border-hairline bg-surface-subtle'

  return (
    <section
      className={`mt-3 overflow-hidden rounded-card border transition-colors duration-200 ${containerTone}`}
    >
      <button
        type="button"
        aria-expanded={open}
        aria-controls={bodyId}
        onClick={() => setManualOpen(!open)}
        className="group/title flex w-full cursor-pointer items-center gap-2.5 px-3 py-2.5 text-left transition-colors hover:bg-surface-hover/70 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-ember/40"
      >
        <StatusBadge working={working} waiting={waiting} failed={failed} />
        <span
          className={
            working
              ? 'think-shimmer text-[12.5px] font-medium'
              : 'text-[12.5px] font-medium text-ink-200'
          }
        >
          {label}
        </span>
        {meta.length > 0 && (
          <span className="ml-auto truncate font-mono text-[10.5px] tabular-nums text-ink-500">
            {meta.join(' · ')}
          </span>
        )}
        <span className={`shrink-0 text-ink-600 ${meta.length === 0 ? 'ml-auto' : ''}`}>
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
          className="h-0.5 w-full overflow-hidden bg-badge"
        >
          {progress.total > 0 ? (
            <div
              className={`h-full transition-[width] duration-500 ease-out ${
                progress.failed ? 'bg-rust' : waiting ? 'bg-ochre' : 'bg-ember'
              }`}
              style={{ width: `${progress.percent}%` }}
            />
          ) : (
            <div className="bar-sweep h-full w-1/4 rounded-full bg-ember/75" />
          )}
        </div>
      )}

      {open && (
        <div id={bodyId} className="border-t border-hairline px-3.5 pb-3.5 pt-2.5">
          {planned.length > 0 && (
            <ol
              aria-label="Planned stages"
              className="mb-3 flex flex-wrap items-center gap-1.5 border-b border-hairline pb-2.5"
            >
              {planned.map((node) => {
                const state = stageState(node, steps)
                const chipTone =
                  state === 'done'
                    ? 'border-moss/25 bg-moss/[0.06] text-moss'
                    : state === 'running'
                      ? 'border-ember/35 bg-ember-tint text-ember-soft'
                      : state === 'failed'
                        ? 'border-rust/30 bg-rust/[0.08] text-rust'
                        : 'border-hairline bg-surface-subtle text-ink-500'
                const dotTone =
                  state === 'done'
                    ? 'bg-moss'
                    : state === 'running'
                      ? 'bg-ember marker-live'
                      : state === 'failed'
                        ? 'bg-rust'
                        : 'bg-ink-600'
                return (
                  <li
                    key={node}
                    className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[10.5px] font-medium ${chipTone}`}
                  >
                    <span className={`size-1.5 rounded-full ${dotTone}`} aria-hidden="true" />
                    <span>{NODE_LABELS[node] ?? node}</span>
                  </li>
                )
              })}
            </ol>
          )}
          <AgentActivity items={timeline} live={working} heading={false} />
        </div>
      )}
    </section>
  )
}
