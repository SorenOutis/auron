/** One run, monitored.
 *
 *  The chat dashboard and the full record page watch the same run in exactly the same
 *  way: load the workflow, select its newest run, replay the event log, then tail the
 *  stream and keep the record authoritative. Keeping that in one hook means the two
 *  views cannot drift into disagreeing about what "live" or "finished" means.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { describeError } from '../auth/auth-context'
import { api } from '../../lib/api'
import type { ApprovalDecision, RunDetail, RunEvent, RunMode, WorkflowDetail } from '../../lib/api'
import { isTerminalEvent, subscribeToRun } from '../../lib/events'
import { buildTimeline } from '../../lib/timeline'
import { isActiveStatus } from '../../lib/status'

/** How many events the monitor keeps in the DOM. A long run can emit dozens; the run
 *  record, not this list, is the complete history. */
const MAX_EVENTS = 50
const NO_EVENTS: RunEvent[] = []

export function useRunMonitor(workflowId: string | null) {
  const [workflow, setWorkflow] = useState<WorkflowDetail | null>(null)
  const [run, setRun] = useState<RunDetail | null>(null)
  const [events, setEvents] = useState<RunEvent[]>([])
  const [streaming, setStreaming] = useState(false)
  const [streamNonce, setStreamNonce] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [deciding, setDeciding] = useState(false)
  const pollTimer = useRef<number | null>(null)
  //: Guards against a late event from a previous run appending to the current list.
  const eventsRunId = useRef<string | null>(null)
  const selectedRunId = useRef<string | null>(null)
  //: Guards against a response for the previous conversation landing on this one.
  const currentWorkflowId = useRef<string | null>(workflowId)

  useEffect(() => {
    currentWorkflowId.current = workflowId
    selectedRunId.current = null
    setWorkflow(null)
    setRun(null)
    setEvents([])
    setStreaming(false)
    setStreamNonce(0)
    setError(null)
  }, [workflowId])

  const loadRun = useCallback(
    async (runId: string) => {
      const expected = workflowId
      const detail = await api.getRun(runId)
      if (currentWorkflowId.current !== expected) return detail
      selectedRunId.current = runId
      setRun(detail)
      return detail
    },
    [workflowId],
  )

  const refresh = useCallback(
    async (preferredRunId?: string) => {
      if (workflowId === null) return null
      const expected = workflowId
      try {
        const detail = await api.getWorkflow(workflowId)
        if (currentWorkflowId.current !== expected) return null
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
        if (currentWorkflowId.current === expected) setError(describeError(caught))
        return null
      }
    },
    [workflowId, loadRun],
  )

  useEffect(() => {
    if (workflowId === null) return
    void refresh()
  }, [workflowId, refresh])

  const runId = run?.id
  const runIsActive = run !== null && isActiveStatus(run.status)

  const loadEvents = useCallback(async (targetRunId: string) => {
    try {
      const history = await api.getRunEvents(targetRunId)
      if (eventsRunId.current === targetRunId) {
        setEvents(history.slice(-MAX_EVENTS).reverse())
      }
    } catch {
      // The log is advisory; the run record above it is authoritative.
    }
  }, [])

  // Load the recorded event log for the selected run. Cheap and bounded, and it means a
  // reopened run shows what happened without waiting for a stream to replay.
  useEffect(() => {
    if (runId === undefined) return
    eventsRunId.current = runId
    void loadEvents(runId)
  }, [runId, loadEvents])

  // Live tail while the run is in flight. The stream is a convenience: terminal events
  // and any reconnect both trigger a refetch of the run record, which is the truth.
  useEffect(() => {
    if (runId === undefined || !runIsActive) return

    const unsubscribe = subscribeToRun(runId, {
      onOpen: () => setStreaming(true),
      onEvent: (event) => {
        if (eventsRunId.current !== runId) return
        setEvents((current) => {
          if (current.some((item) => item.id === event.id)) return current
          return [event, ...current].slice(0, MAX_EVENTS)
        })
        if (isTerminalEvent(event.type)) {
          setStreaming(false)
          void refresh(runId)
        }
      },
      onResync: () => {
        // The server told us it fell behind: reload the run record and event history
        // from the database, then bump the nonce so EventSource reconnects cleanly.
        void loadRun(runId).catch((caught: unknown) => setError(describeError(caught)))
        void loadEvents(runId)
        setStreamNonce((n) => n + 1)
      },
      onClosed: () => setStreaming(false),
    })

    return () => {
      unsubscribe()
      setStreaming(false)
    }
  }, [runId, runIsActive, streamNonce, loadRun, loadEvents, refresh])

  // Safety net: repeat poll while active, so a stream that never opened (wrong proxy,
  // older browser) cannot leave the page frozen on "running" forever.
  useEffect(() => {
    if (runId === undefined || !runIsActive) return

    pollTimer.current = window.setInterval(() => {
      // Refreshes the workflow as well as the run: the history list below is built from
      // the workflow's runs, and a row still reading "queued" next to a header reading
      // "planning" is the kind of small lie this project keeps trying not to tell.
      void refresh(runId).catch((caught: unknown) => setError(describeError(caught)))
    }, 3000)

    return () => {
      if (pollTimer.current !== null) window.clearInterval(pollTimer.current)
    }
  }, [runId, runIsActive, refresh])

  const startRun = useCallback(
    async (message?: string, mode?: RunMode, skillSlug?: string): Promise<boolean> => {
      if (workflowId === null) return false
      setBusy(true)
      setError(null)
      try {
        const { run: started } = await api.startRun(
          workflowId,
          crypto.randomUUID(),
          message,
          mode,
          skillSlug,
        )
        selectedRunId.current = started.id
        await refresh(started.id)
        return true
      } catch (caught) {
        setError(describeError(caught))
        return false
      } finally {
        setBusy(false)
      }
    },
    [workflowId, refresh],
  )

  const cancelRun = useCallback(async () => {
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
  }, [run, loadRun])

  const decide = useCallback(
    async (decision: ApprovalDecision, note?: string, draftHash?: string | null) => {
      if (run === null) return
      setDeciding(true)
      setError(null)
      try {
        await api.decideApproval(run.id, decision, note ?? "", draftHash)
        // The run may already be finished (approve, reject) or about to resume (revise),
        // so read it again rather than assuming a status.
        await refresh(run.id)
      } catch (caught) {
        setError(describeError(caught))
      } finally {
        setDeciding(false)
      }
    },
    [run, refresh],
  )

  const openRun = useCallback(
    async (runId: string) => {
      setError(null)
      try {
        await loadRun(runId)
      } catch (caught) {
        setError(describeError(caught))
      }
    },
    [loadRun],
  )

  // A finished run's last events are history, not a live tail; hide them while the
  // monitor has no run so a new conversation never shows the previous run's timeline.
  const visibleEvents = run === null ? NO_EVENTS : events

  //: The planned node sequence is carried by the `plan.created` event, which is the
  //: engine's own statement of what this run intends to do (after masking branches the
  //: build cannot execute). Deriving it in the client would be a second, drifting copy.
  const planned = useMemo(() => {
    const source = visibleEvents.find((event) => event.type === 'plan.created')
    const steps = source?.data?.steps
    return Array.isArray(steps)
      ? steps.filter((item): item is string => typeof item === 'string')
      : []
  }, [visibleEvents])

  // The same events, grouped into what a person watches: a node, and the evidence it
  // produced. Rebuilt only when the stream moves, not on every clock tick.
  const timeline = useMemo(
    () => buildTimeline(visibleEvents, { planned, sources: run?.sources ?? [] }),
    [visibleEvents, planned, run?.sources],
  )

  return {
    workflow,
    run,
    events: visibleEvents,
    streaming,
    error,
    busy,
    deciding,
    planned,
    timeline,
    refresh,
    startRun,
    cancelRun,
    decide,
    openRun,
    clearError: () => setError(null),
  }
}