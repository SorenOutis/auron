import type { RunEvent } from '../lib/api'

/**
 * Thin wrapper around `EventSource` for one run.
 *
 * Two details worth keeping:
 *
 * - The server sends **named** events (`event: step.completed`), and `onmessage` only
 *   fires for unnamed ones. Each type therefore gets its own listener; a single
 *   `onmessage` handler would silently receive nothing.
 * - `EventSource` reconnects on its own and sends `Last-Event-ID`, which the server
 *   answers by replaying from that id. So an error is not surfaced as a failure unless
 *   the browser has given up (`readyState === CLOSED`); a transient drop is normal and
 *   the reconnect is the recovery.
 */

/** Mirrors `EventType` in `app/workflows/states.py`. A missing entry means a listener
 *  that never fires, which looks like "the run is silent" rather than a bug.
 *  `backend/tests/test_event_types.py` fails if the two lists drift apart, because this
 *  one is a copy and copies rot. */
export const RUN_EVENT_TYPES = [
  'run.started',
  'run.completed',
  'run.completed_with_findings',
  'run.failed',
  'run.cancelled',
  'run.cancel_requested',
  'plan.created',
  'step.started',
  'step.completed',
  'step.failed',
  'step.retrying',
  'tool.called',
  'provider.switched',
  'budget.exceeded',
  'findings.recorded',
  'review.completed',
  'revision.requested',
  'approval.requested',
  'approval.decided',
] as const

/** Events after which the server closes the stream. `completed_with_findings` is one of
 *  them: a run that finished with unresolved findings has finished, and leaving it out
 *  left the page saying "live" forever after the most common honest outcome. */
export const TERMINAL_EVENTS = new Set([
  'run.completed',
  'run.completed_with_findings',
  'run.failed',
  'run.cancelled',
])

export interface RunStreamHandlers {
  onEvent: (event: RunEvent) => void
  /** The stream is open and will now deliver events. */
  onOpen?: () => void
  /** The stream told us it fell behind; the caller should refetch and resubscribe. */
  onResync?: () => void
  /** The browser stopped reconnecting. The page stays usable: REST is authoritative. */
  onClosed?: () => void
}

export function isTerminalEvent(type: string): boolean {
  return TERMINAL_EVENTS.has(type)
}

export function subscribeToRun(runId: string, handlers: RunStreamHandlers): () => void {
  if (typeof EventSource === 'undefined') {
    // Server-side rendering and jsdom both land here; the page falls back to polling.
    return () => {}
  }

  const source = new EventSource(`/api/runs/${runId}/events`)

  const listeners: Array<[string, (event: MessageEvent) => void]> = []

  for (const type of RUN_EVENT_TYPES) {
    const listener = (event: MessageEvent) => {
      try {
        handlers.onEvent(JSON.parse(event.data) as RunEvent)
      } catch {
        // A frame we cannot parse is not worth breaking the page over: the next
        // authoritative refetch still lands.
      }
    }
    source.addEventListener(type, listener as EventListener)
    listeners.push([type, listener])
  }

  const resync = () => handlers.onResync?.()
  source.addEventListener('resync', resync as EventListener)
  listeners.push(['resync', resync])

  const open = () => handlers.onOpen?.()
  source.addEventListener('open', open)
  listeners.push(['open', open])

  source.addEventListener('error', () => {
    if (source.readyState === EventSource.CLOSED) {
      handlers.onClosed?.()
    }
  })

  return () => {
    for (const [type, listener] of listeners) {
      source.removeEventListener(type, listener as EventListener)
    }
    source.close()
  }
}
