import type { RunStatus, WorkflowStep } from '../lib/api'
import { progressOf } from '../lib/progress'
import { isActiveStatus } from '../lib/status'
import { formatElapsed, labelForNode } from '../lib/timeline'
import { useElapsed } from '../lib/useElapsed'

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
  const live = isActiveStatus(status)
  const elapsed = useElapsed(startedAt, live ? null : completedAt, live)
  const { total, finished, failed, percent, waiting, current: currentNode } = progressOf(
    planned,
    steps,
    status,
  )
  const current = currentNode !== null ? labelForNode(currentNode) : null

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
