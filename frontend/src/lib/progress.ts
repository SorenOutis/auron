import type { RunStatus, WorkflowStep } from './api'
import { nodeBase } from './timeline'

/** How far the run has actually got, shared by the progress bar and the chat turn.
 *
 *  Progress is counted against the plan, not the step rows: a revision round runs the
 *  same node twice, and "4 of 5" while four nodes are done is the number that is true.
 */
export interface RunProgressView {
  total: number
  finished: number
  /** The node currently executing, if any. */
  current: string | null
  failed: boolean
  waiting: boolean
  percent: number
}

export function progressOf(
  planned: string[],
  steps: WorkflowStep[],
  status: RunStatus,
): RunProgressView {
  const done = new Set(
    steps.filter((step) => step.status === 'completed').map((step) => nodeBase(step.step_key)),
  )
  const running = steps.find((step) => step.status === 'running')
  const total = planned.length
  const finished = planned.filter((node) => done.has(node)).length

  return {
    total,
    finished,
    current: running !== undefined ? nodeBase(running.step_key) : null,
    failed: steps.some((step) => step.status === 'failed'),
    waiting: status === 'awaiting_approval',
    percent: total > 0 ? Math.round((finished / total) * 100) : 0,
  }
}
