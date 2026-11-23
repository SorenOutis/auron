/** The run, as a story: nodes in order, with the evidence each one produced.
 *
 *  This lives outside the components because the viewer, the progress bar and the tests
 *  all have to agree on what a node is called, and because the grouping is easier to test
 *  as data than through the DOM.
 */

import type { RunEvent, WorkflowSource } from './api'

/** What each planned node is doing, in the reader's words. The plan names nodes after the
 *  agent (`fact_check`); a person watching a run wants to know what that step is *for*. */
export const NODE_LABELS: Record<string, string> = {
  orchestrator: 'planning the task',
  research: 'retrieving sources',
  analysis: 'analysing the sources',
  writer: 'writing the draft',
  fact_check: 'checking the claims',
  review: 'reviewing the draft',
}

export function nodeBase(stepKey: string): string {
  return stepKey.split('.')[0]
}

export function labelForNode(node: string): string {
  return NODE_LABELS[node] ?? node.replace(/_/g, ' ')
}

export function formatElapsed(seconds: number): string {
  if (seconds < 60) return `${seconds}s`
  const minutes = Math.floor(seconds / 60)
  const rest = seconds % 60
  if (minutes < 60) return `${minutes}m ${String(rest).padStart(2, '0')}s`
  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, '0')}m`
}

/** The record's wording for a decision, not the button's verb. Someone reading the
 *  timeline is reading what happened; "Approve" is an instruction, "approved" is a fact. */
const DECISION_WORDS: Record<string, string> = {
  approve: 'approved',
  revise: 'revision requested',
  reject: 'rejected',
}

export type Status = 'done' | 'running' | 'failed' | 'waiting' | 'idle'

export type TimelineChild =
  | { kind: 'plan'; nodes: string[] }
  | { kind: 'search'; query: string; results: number }
  | { kind: 'sources'; sources: WorkflowSource[] }
  | { kind: 'count'; label: string; meta: string | null }
  | { kind: 'verdict'; verdict: string; notes: number }
  | { kind: 'note'; text: string; tone: 'warn' | 'error' | 'muted' }

export interface TimelineItem {
  key: string
  node: string | null
  title: string
  /** The machine's own name for what ran, kept visible so the timeline can be matched
   *  against the step table and the event log. */
  subject: string
  status: Status
  detail: string | null
  at: string | null
  children: TimelineChild[]
}

const STEP_TITLES: Record<string, string> = {
  orchestrator: 'Planned the task',
  research: 'Retrieved sources',
  analysis: 'Analysed the sources',
  writer: 'Wrote the draft',
  fact_check: 'Checked the claims',
  review: 'Reviewed the draft',
}

function titleFor(stepKey: string): string {
  const base = nodeBase(stepKey)
  const round = stepKey.split('.')[1]
  const baseTitle = STEP_TITLES[base] ?? base.replace(/_/g, ' ')
  if (round === undefined) return baseTitle
  // Round 0 is the first pass, so nothing has been redone yet: "wrote the draft again,
  // round 0" is the kind of small falsehood this page exists to avoid.
  const number = Number(round.replace(/^r/, ''))
  if (!Number.isFinite(number) || number === 0) return baseTitle
  if (base === 'writer') return `Wrote the draft again, round ${number}`
  if (base === 'fact_check') return `Re-checked the claims, round ${number}`
  if (base === 'review') return `Reviewed the draft again, round ${number}`
  return `${baseTitle}, round ${number}`
}

function clockOf(iso: string): string | null {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return null
  return date.toLocaleTimeString([], { hour12: false })
}

function detailFor(data: Record<string, unknown>): string | null {
  const parts: string[] = []
  const model = data.model
  const latency = data.latency_ms
  const tokens = data.tokens_out
  if (typeof model === 'string' && model !== '') parts.push(model)
  if (typeof latency === 'number') parts.push(`${latency.toLocaleString()} ms`)
  if (typeof tokens === 'number') parts.push(`${tokens.toLocaleString()} tokens out`)
  return parts.length > 0 ? parts.join(' · ') : null
}

/**
 * Turn the event stream into the narrative a person actually watches.
 *
 * The events are the truth and the step table is the audit; neither reads like progress.
 * This groups them by the node that produced them, so a run looks like: planned, searched
 * for X (N results), read N sources, wrote, checked (N findings), reviewed, delivered.
 *
 * Steps that have not started yet are included as idle items, because a plan you cannot
 * see is indistinguishable from a system thinking about something else.
 */
export function buildTimeline(
  events: RunEvent[],
  options: { planned: string[]; sources: WorkflowSource[] },
): TimelineItem[] {
  const ordered = [...events].sort((left, right) => left.id - right.id)
  const items: TimelineItem[] = []
  const byNode = new Map<string, TimelineItem>()
  let lastNode: string | null = null
  // A terminal event ends the narrative. Nothing may be appended after "Delivered", or a
  // finished run reads as though work is still outstanding.
  let terminated = false

  const ensure = (node: string, at: string | null): TimelineItem => {
    const existing = byNode.get(node)
    if (existing !== undefined) return existing
    const item: TimelineItem = {
      key: `node:${node}`,
      node,
      title: titleFor(node),
      subject: node,
      status: 'idle',
      detail: null,
      at,
      children: [],
    }
    byNode.set(node, item)
    items.push(item)
    return item
  }

  for (const event of ordered) {
    const data = event.data ?? {}
    const stepKey = typeof data.step_key === 'string' ? data.step_key : null

    switch (event.type) {
      case 'run.started': {
        break
      }
      case 'plan.created': {
        const node = 'orchestrator'
        const item = ensure(node, clockOf(event.created_at))
        const nodes = Array.isArray(data.steps)
          ? data.steps.filter((value): value is string => typeof value === 'string')
          : []
        item.children.push({ kind: 'plan', nodes })
        lastNode = node
        break
      }
      case 'step.started': {
        if (stepKey === null) break
        const item = ensure(stepKey, clockOf(event.created_at))
        item.status = 'running'
        item.at = clockOf(event.created_at)
        item.title = titleFor(stepKey)
        item.subject = stepKey
        if (typeof data.attempt === 'number' && data.attempt > 1) {
          item.children.push({ kind: 'note', text: `attempt ${data.attempt}`, tone: 'muted' })
        }
        lastNode = stepKey
        break
      }
      case 'step.completed': {
        if (stepKey === null) break
        const item = ensure(stepKey, clockOf(event.created_at))
        item.status = 'done'
        item.at = clockOf(event.created_at)
        item.detail = detailFor(data)
        if (item.node === 'research' && options.sources.length > 0) {
          item.children.push({ kind: 'sources', sources: options.sources })
        }
        lastNode = stepKey
        break
      }
      case 'step.failed': {
        if (stepKey === null) break
        const item = ensure(stepKey, clockOf(event.created_at))
        item.status = 'failed'
        item.at = clockOf(event.created_at)
        item.detail = detailFor(data)
        const error = typeof data.message === 'string' ? data.message : event.message
        if (error !== null) item.children.push({ kind: 'note', text: error, tone: 'error' })
        lastNode = stepKey
        break
      }
      case 'step.retrying': {
        const node = stepKey ?? lastNode
        if (node === null) break
        ensure(node, clockOf(event.created_at)).children.push({
          kind: 'note',
          text: event.message ?? 'retrying',
          tone: 'warn',
        })
        break
      }
      case 'tool.called': {
        const node = lastNode ?? 'research'
        const item = ensure(node, clockOf(event.created_at))
        item.subject = node
        item.children.push({
          kind: 'search',
          query: typeof data.query === 'string' ? data.query : (event.message ?? 'search'),
          results: typeof data.results === 'number' ? data.results : 0,
        })
        break
      }
      case 'provider.switched': {
        const node = stepKey ?? lastNode
        if (node === null) break
        ensure(node, clockOf(event.created_at)).children.push({
          kind: 'note',
          text: event.message ?? 'the fallback provider answered this step',
          tone: 'warn',
        })
        break
      }
      case 'findings.recorded': {
        const node = lastNode ?? 'fact_check'
        const item = ensure(node, clockOf(event.created_at))
        const count = typeof data.count === 'number' ? data.count : 0
        const high = typeof data.high === 'number' ? data.high : 0
        item.children.push({
          kind: 'count',
          label: `${count} finding${count === 1 ? '' : 's'}`,
          meta: high > 0 ? `${high} high severity` : 'none high severity',
        })
        break
      }
      case 'review.completed': {
        const node = lastNode ?? 'review'
        ensure(node, clockOf(event.created_at)).children.push({
          kind: 'verdict',
          verdict: typeof data.verdict === 'string' ? data.verdict : 'unknown',
          notes: typeof data.notes === 'number' ? data.notes : 0,
        })
        break
      }
      case 'revision.requested': {
        items.push({
          key: `event:${event.id}`,
          node: null,
          title: 'Revision requested',
          subject: 'revision.requested',
          status: 'waiting',
          detail: null,
          at: clockOf(event.created_at),
          children:
            typeof data.note === 'string' && data.note !== ''
              ? [{ kind: 'note', text: data.note, tone: 'muted' }]
              : [],
        })
        break
      }
      case 'approval.requested': {
        items.push({
          key: `event:${event.id}`,
          node: null,
          title: 'Waiting for a human decision',
          subject: 'approval.requested',
          status: 'waiting',
          detail: null,
          at: clockOf(event.created_at),
          children: [
            {
              kind: 'count',
              label: 'nothing is delivered until someone decides',
              meta:
                typeof data.findings === 'number'
                  ? `${data.findings} finding${data.findings === 1 ? '' : 's'} open`
                  : null,
            },
          ],
        })
        break
      }
      case 'approval.decided': {
        const decision = typeof data.decision === 'string' ? data.decision : 'unknown'
        const note = typeof data.note === 'string' ? data.note : ''
        items.push({
          key: `event:${event.id}`,
          node: null,
          title: `A person ${DECISION_WORDS[decision] ?? decision}`,
          subject: 'approval.decided',
          status: 'done',
          detail: null,
          at: clockOf(event.created_at),
          children: note === '' ? [] : [{ kind: 'note', text: note, tone: 'muted' }],
        })
        break
      }
      case 'budget.exceeded': {
        items.push({
          key: `event:${event.id}`,
          node: null,
          title: 'Budget reached',
          subject: 'budget.exceeded',
          status: 'failed',
          detail: null,
          at: clockOf(event.created_at),
          children:
            event.message !== null ? [{ kind: 'note', text: event.message, tone: 'error' }] : [],
        })
        break
      }
      case 'run.completed':
      case 'run.completed_with_findings':
      case 'run.failed':
      case 'run.cancelled': {
        terminated = true
        const failed = event.type === 'run.failed'
        const cancelled = event.type === 'run.cancelled'
        items.push({
          key: `event:${event.id}`,
          node: null,
          title: failed
            ? 'Run failed'
            : cancelled
              ? 'Run cancelled'
              : event.type === 'run.completed_with_findings'
                ? 'Delivered with findings'
                : 'Delivered',
          subject: event.type,
          status: failed ? 'failed' : cancelled ? 'idle' : 'done',
          detail: null,
          at: clockOf(event.created_at),
          children: [],
        })
        break
      }
      default:
        break
    }
  }

  if (!terminated) {
    for (const node of options.planned) {
      if (!byNode.has(node)) ensure(node, null)
    }
  }

  // Sources are run data, not events: the monitor keeps only the last few dozen events, so
  // a long run can forget the step that retrieved them. The list must still appear.
  if (
    options.sources.length > 0 &&
    !items.some((item) => item.children.some((child) => child.kind === 'sources'))
  ) {
    items.push({
      key: 'sources',
      node: 'research',
      title: STEP_TITLES.research,
      subject: 'sources',
      status: 'done',
      detail: null,
      at: null,
      children: [{ kind: 'sources', sources: options.sources }],
    })
  }

  return items
}
