/** Shared wording for run state.
 *
 *  The sidebar, the chat turn and the page header all have to agree on what a status is
 *  called, and on which colour stands beside it. Status is always a word first: colour
 *  never carries the meaning on its own.
 */

import type { RunStatus, Workflow } from './api'

export const ACTIVE_STATUSES: RunStatus[] = [
  'queued',
  'planning',
  'researching',
  'analyzing',
  'writing',
  'fact_checking',
  'reviewing',
  'awaiting_approval',
]

export function isActiveStatus(status: RunStatus): boolean {
  return ACTIVE_STATUSES.includes(status)
}

export function statusGlyph(status: RunStatus): string {
  if (status === 'completed') return 'glyph-ok'
  if (status === 'completed_with_findings' || status === 'awaiting_approval') return 'glyph-warn'
  if (status === 'failed') return 'glyph-bad'
  if (isActiveStatus(status)) return 'glyph-live'
  return 'glyph-idle'
}

export function statusTone(status: RunStatus): string {
  if (status === 'completed') return 'text-moss'
  if (status === 'completed_with_findings' || status === 'awaiting_approval') return 'text-ochre'
  if (status === 'failed') return 'text-rust'
  if (isActiveStatus(status)) return 'text-ink-400'
  return 'text-ink-500'
}

/** The reader's word for the state, not the database's. */
export function statusWord(status: RunStatus): string {
  if (status === 'completed') return 'delivered'
  if (status === 'completed_with_findings') return 'delivered with findings'
  if (status === 'awaiting_approval') return 'waiting for you'
  if (status === 'draft') return 'not run'
  if (status === 'failed') return 'failed'
  if (status === 'cancelled') return 'cancelled'
  return 'working'
}

export function formatWhen(value: string | null): string {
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

export function relativeTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  const seconds = Math.max(0, Math.round((Date.now() - date.getTime()) / 1000))
  if (seconds < 60) return 'just now'
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.floor(hours / 24)
  if (days < 7) return `${days}d ago`
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

/** A task typed into one line is the conversation's name. The full text still becomes
 *  the workflow's objective, so nothing is lost by shortening the label. */
export function deriveTitle(text: string, max = 72): string {
  const firstLine =
    text
      .trim()
      .split(/\r?\n/)
      .map((line) => line.trim())
      .find((line) => line.length > 0) ?? 'Untitled task'
  return firstLine.length > max ? `${firstLine.slice(0, max - 1).trimEnd()}…` : firstLine
}

const DAY_MS = 86_400_000

function startOfToday(): number {
  const now = new Date()
  return new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
}

/** Conversations are grouped by the last time they moved, not by when they were made:
 *  a run finishing this morning belongs under Today even if the task was written last
 *  week. */
export function groupConversations(
  workflows: Workflow[],
): { label: string; items: Workflow[] }[] {
  const today = startOfToday()
  const sorted = [...workflows].sort(
    (left, right) => new Date(right.updated_at).getTime() - new Date(left.updated_at).getTime(),
  )
  const groups: { label: string; items: Workflow[] }[] = [
    { label: 'Today', items: [] },
    { label: 'Yesterday', items: [] },
    { label: 'Previous 7 days', items: [] },
    { label: 'Earlier', items: [] },
  ]

  for (const workflow of sorted) {
    const at = new Date(workflow.updated_at).getTime()
    if (Number.isNaN(at)) {
      groups[3].items.push(workflow)
    } else if (at >= today) {
      groups[0].items.push(workflow)
    } else if (at >= today - DAY_MS) {
      groups[1].items.push(workflow)
    } else if (at >= today - 7 * DAY_MS) {
      groups[2].items.push(workflow)
    } else {
      groups[3].items.push(workflow)
    }
  }

  return groups.filter((group) => group.items.length > 0)
}
