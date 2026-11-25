import { useEffect, useState } from 'react'

import type { RunStatus, WorkflowStep } from '../lib/api'
import { formatElapsed, labelForNode, nodeBase } from '../lib/timeline'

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

/** Seconds since a timestamp, ticking while the run is live. A clock that never moves
 *  reads as a frozen page, which is the thing a progress bar exists to prevent. */
function useElapsed(startedAt: string | null, stoppedAt: string | null, live: boolean): number | null {
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (!live) return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [live])

  if (startedAt === null) return null
  const start = new Date(startedAt).getTime()
  if (Number.isNaN(start)) return null
  const end = stoppedAt !== null ? new Date(stoppedAt).getTime() : now
  if (Number.isNaN(end)) return null
  return Math.max(0, Math.round((end - start) / 1000))
}

export function RunProgress({
  planned,
  steps,
  status,
  startedAt,
  completedAt,
}: {
  /** The nodes the engine said this run would execute, from `plan.created`. Empty until
   *  the planner answers, which is exactly why the bar starts indeterminate. */
  planned: string[]
  steps: WorkflowStep[]
  status: RunStatus
  startedAt: string | null
  completedAt: string | null
}) {
  const live = ACTIVE.includes(status)
  const elapsed = useElapsed(startedAt, live ? null : completedAt, live)

  const done = new Set(
    steps.filter((step) => step.status === 'completed').map((step) => nodeBase(step.step_key)),
  )
  const running = steps.find((step) => step.status === 'running')
  const failed = steps.some((step) => step.status === 'failed')

  // Progress is counted against the plan, not the step rows: a revision round runs the
  // same node twice, and "4 of 5" while four nodes are done is the number that is true.
  const total = planned.length
  const finished = planned.filter((node) => done.has(node)).length
  const percent = total > 0 ? Math.round((finished / total) * 100) : 0

  const current = running !== undefined ? labelForNode(nodeBase(running.step_key)) : null
  const waiting = status === 'awaiting_approval'

  return (
    <div className="mt-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <p className="text-[11px] text-ink-500">
          {total > 0 ? (
            <>
              <span className="font-medium text-ink-200">
                {finished} of {total}
              </span>{' '}
              steps
            </>
          ) : (
            <span className="text-ink-400">{waiting ? 'Parked' : 'Starting'}</span>
          )}
          {current !== null && !waiting && <span className="text-ink-600"> · {current}</span>}
          {waiting && <span className="text-ink-600"> · waiting for your decision</span>}
        </p>
        {elapsed !== null && (
          <p className="text-[10.5px] tabular-nums text-ink-600" aria-label="elapsed">
            {formatElapsed(elapsed)}
          </p>
        )}
      </div>

      <div
        role="progressbar"
        aria-label="Run progress"
        aria-valuemin={0}
        aria-valuemax={total > 0 ? total : undefined}
        aria-valuenow={total > 0 ? finished : undefined}
        aria-valuetext={
          total > 0 ? `${finished} of ${total} planned steps finished` : 'planning has not finished'
        }
        className="mt-2 h-1 w-full overflow-hidden rounded-full bg-white/[0.06]"
      >
        {total > 0 ? (
          <div
            className={`h-full rounded-full transition-[width] duration-500 ease-out ${
              failed ? 'bg-rust' : waiting ? 'bg-ochre' : 'bg-ember'
            }`}
            style={{ width: `${percent}%` }}
          />
        ) : (
          // Nothing to measure yet: a bar that sat still would say the run is stuck.
          <div className="bar-sweep h-full w-1/4 rounded-full bg-ember/70" />
        )}
      </div>
    </div>
  )
}
