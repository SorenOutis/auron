import { Fragment, useCallback, useEffect, useRef, useState } from 'react'

import { ArtifactPreview, ArtifactPreviewSheet } from '../components/artifacts/ArtifactPreview'
import { CanvasPreview, CanvasPreviewSheet } from '../components/artifacts/CanvasPreview'
import { AssistantTurn } from '../components/chat/AssistantTurn'
import { ChatComposer } from '../components/chat/ChatComposer'
import { EarlierAnswer, IdleTurn, ThinkingTurn, UserTurn } from '../components/chat/ChatTurns'
import { ConversationInspector } from '../components/chat/ConversationInspector'
import { Welcome } from '../components/chat/DashboardWelcome'
import { SourcePreview, SourcePreviewSheet } from '../components/sources/SourcePreview'
import { describeError, useAuth } from '../features/auth/auth-context'
import { useRunMonitor } from '../features/runs/useRunMonitor'
import { api } from '../lib/api'
import type { ProviderConfig, RunDetail, RunMode, Skill, Workflow, WorkflowSource } from '../lib/api'
import type { Artifact, ArtifactFormat } from '../lib/artifacts'
import type { ChatArtifact } from '../lib/chatArtifacts'
import {
  deriveTitle,
  isActiveStatus,
  relativeTime,
  statusGlyph,
  statusTone,
  statusWord,
} from '../lib/status'

type PreviewTarget =
  | { kind: 'source'; source: WorkflowSource }
  | { kind: 'artifact'; artifact: Artifact }
  | { kind: 'canvas'; artifact: ChatArtifact }

export function DashboardPage({
  conversationId,
  conversations,
  activeProjectId = null,
  onStartConversation,
  onOpenRecord,
  onManageProviders,
  onConversationsChanged,
  sidebarOpen = true,
  onShowSidebar,
}: {
  conversationId: string | null
  conversations: Workflow[] | null
  activeProjectId?: string | null
  onStartConversation: (workflow: Workflow) => void
  onOpenRecord: (id: string) => void
  onManageProviders: () => void
  onConversationsChanged: () => void
  sidebarOpen?: boolean
  onShowSidebar?: () => void
}) {
  const { user } = useAuth()
  const isStudent = user?.role === 'student'
  const userInitial = (user?.name ?? user?.email ?? 'A').trim().charAt(0).toUpperCase() || 'A'
  const monitor = useRunMonitor(conversationId)
  const workflow = monitor.workflow
  const currentRunId = monitor.run?.id
  const startRun = monitor.startRun
  const [providers, setProviders] = useState<ProviderConfig[] | null>(null)
  const [prompt, setPrompt] = useState('')
  const [mode, setMode] = useState<RunMode>('auto')
  const [skills, setSkills] = useState<Skill[]>([])
  const [selectedSkill, setSelectedSkill] = useState<Skill | null>(null)
  const [sending, setSending] = useState(false)
  const [sendError, setSendError] = useState<string | null>(null)
  const [pendingPrompt, setPendingPrompt] = useState<string | null>(null)
  const [pendingStartId, setPendingStartId] = useState<string | null>(null)
  const pendingStartMode = useRef<RunMode>('auto')
  const pendingStartSkill = useRef<string | undefined>(undefined)
  const [preview, setPreview] = useState<PreviewTarget | null>(null)
  //: The inspector is a rail, not a popover: it stays open while the reader checks one
  //: source after another, and closing a source preview returns to it.
  const [inspectorOpen, setInspectorOpen] = useState(false)
  const [artifacts, setArtifacts] = useState<Artifact[]>([])
  const [generatingArtifact, setGeneratingArtifact] = useState<ArtifactFormat | null>(null)
  const [artifactError, setArtifactError] = useState<string | null>(null)
  //: Earlier runs in the conversation, keyed by id. The monitor owns the current run;
  //: this map is what lets the chat show every turn instead of only the newest one.
  const [runDetails, setRunDetails] = useState<Record<string, RunDetail>>({})
  const [detailsErrorFor, setDetailsErrorFor] = useState<string | null>(null)
  const runDetailsError = workflow !== null && detailsErrorFor === workflow.id
  const artifactsRef = useRef<Artifact[]>([])
  const activeRun = useRef<string | null>(null)
  const lastStatus = useRef<string | null>(null)
  const scrollArea = useRef<HTMLDivElement | null>(null)
  const threadContent = useRef<HTMLDivElement | null>(null)
  const pinnedToBottom = useRef(true)
  const [showJumpToLatest, setShowJumpToLatest] = useState(false)

  const workflowId = workflow?.id ?? null
  const earlierRunIds = (workflow?.runs ?? [])
    .map((run) => run.id)
    .filter((id) => id !== currentRunId)
    .join(',')

  useEffect(() => {
    if (workflowId === null) return
    // Earlier runs are terminal: their records are fetched once and kept. Deriving the
    // ids as a string keeps this effect from rerunning on every poll, when only the live
    // run's counters changed.
    const missing = earlierRunIds
      .split(',')
      .filter((id) => id !== '' && runDetails[id] === undefined)
    if (missing.length === 0) return
    let cancelled = false
    void Promise.all(missing.map((id) => api.getRun(id)))
      .then((runs) => {
        if (cancelled) return
        setRunDetails((known) => {
          const next = { ...known }
          runs.forEach((run) => {
            next[run.id] = run
          })
          return next
        })
        setDetailsErrorFor(null)
      })
      .catch(() => {
        // The current run is still readable; one unreadable earlier turn says so in its
        // own place rather than replacing the whole conversation with an error.
        if (!cancelled) setDetailsErrorFor(workflowId)
      })
    return () => {
      cancelled = true
    }
  }, [workflowId, earlierRunIds, runDetails])

  useEffect(() => {
    if (isStudent) {
      setProviders([])
      return
    }
    void api
      .listProviders()
      .then(setProviders)
      .catch(() => setProviders([]))
  }, [isStudent])

  // A conversation that arrives from the composer has a workflow but no run yet. Start
  // it once the monitor has loaded the workflow, so the run is created against the real
  // workflow rather than against the id the previous conversation was watching.
  useEffect(() => {
    if (conversationId === null || pendingStartId !== conversationId) return
    if (workflow === null) return
    setPendingStartId(null)
    if (workflow.runs.length > 0) return
    void startRun(undefined, pendingStartMode.current, pendingStartSkill.current)
  }, [conversationId, pendingStartId, workflow, startRun])

  useEffect(() => {
    let active = true
    const loadSkills = api.listSkills
    if (typeof loadSkills !== 'function') return
    void loadSkills()
      .then((res) => {
        if (active) setSkills(res.items)
      })
      .catch(() => {
        // Skills are optional enhancement; chat continues cleanly if unavailable.
      })
    return () => {
      active = false
    }
  }, [])

  // Leaving a conversation ends whatever the composer was waiting on. Without this, a
  // send that finished as the reader moved on would reappear under the next new chat.
  useEffect(() => {
    artifactsRef.current = artifacts
  }, [artifacts])

  useEffect(() => {
    activeRun.current = monitor.run?.id ?? null
  }, [monitor.run?.id])

  const releaseArtifacts = useCallback(() => {
    if (typeof URL.revokeObjectURL === 'function') {
      artifactsRef.current.forEach((artifact) => URL.revokeObjectURL(artifact.url))
    }
    artifactsRef.current = []
    setArtifacts([])
    setGeneratingArtifact(null)
    setArtifactError(null)
    setPreview(null)
  }, [])

  // Leaving a conversation ends whatever the composer was waiting on. Without this, a
  // send that finished as the reader moved on would reappear under the next new chat.
  useEffect(() => {
    setPendingPrompt(null)
    setSendError(null)
    releaseArtifacts()
  }, [conversationId, releaseArtifacts])

  // A new run makes the previous run's files stale, even in the same conversation.
  useEffect(() => {
    releaseArtifacts()
  }, [monitor.run?.id, releaseArtifacts])

  useEffect(
    () => () => {
      if (typeof URL.revokeObjectURL === 'function') {
        artifactsRef.current.forEach((artifact) => URL.revokeObjectURL(artifact.url))
      }
    },
    [],
  )

  // Keep the sidebar's status and ordering current while the run moves.
  useEffect(() => {
    if (monitor.workflow === null) return
    const key = `${monitor.workflow.id}:${monitor.workflow.status}`
    if (lastStatus.current === key) return
    lastStatus.current = key
    onConversationsChanged()
  }, [monitor.workflow, onConversationsChanged])

  // A settled run can further change a workflow's status (findings, failure, approval),
  // so the list is refreshed once more when the run stops being active.
  useEffect(() => {
    if (monitor.run === null) return
    if (isActiveStatus(monitor.run.status)) return
    const key = `${monitor.run.id}:${monitor.run.status}`
    if (lastStatus.current === key) return
    lastStatus.current = key
    onConversationsChanged()
  }, [monitor.run, onConversationsChanged])

  const scrollToLatestInstant = useCallback(() => {
    const area = scrollArea.current
    if (area === null) return
    area.scrollTop = area.scrollHeight
  }, [])

  const scrollToBottom = useCallback(() => {
    if (!pinnedToBottom.current) return
    scrollToLatestInstant()
  }, [scrollToLatestInstant])

  const handleThreadScroll = useCallback(() => {
    const area = scrollArea.current
    if (area === null) return
    const distance = area.scrollHeight - area.scrollTop - area.clientHeight
    const nearBottom = distance < 120
    pinnedToBottom.current = nearBottom
    setShowJumpToLatest(conversationId !== null && distance > 160)
  }, [conversationId])

  const jumpToLatest = useCallback(() => {
    const area = scrollArea.current
    if (area === null) return
    pinnedToBottom.current = true
    setShowJumpToLatest(false)
    const prefersReduced =
      window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
    if (typeof area.scrollTo === 'function') {
      area.scrollTo({
        top: area.scrollHeight,
        behavior: prefersReduced ? 'instant' : 'smooth',
      })
    } else {
      area.scrollTop = area.scrollHeight
    }
  }, [])

  useEffect(() => {
    const area = scrollArea.current
    if (area === null) return
    // The welcome screen starts at its beginning; a conversation opens at its end, where
    // the latest message is.
    if (conversationId === null) {
      pinnedToBottom.current = true
      setShowJumpToLatest(false)
      area.scrollTop = 0
      return
    }
    pinnedToBottom.current = true
    setShowJumpToLatest(false)
    scrollToLatestInstant()
    const raf =
      typeof requestAnimationFrame === 'function'
        ? requestAnimationFrame(scrollToLatestInstant)
        : 0
    return () => {
      if (raf && typeof cancelAnimationFrame === 'function') cancelAnimationFrame(raf)
    }
  }, [conversationId, monitor.workflow?.id, monitor.run?.id, scrollToLatestInstant])

  // Sending is a deliberate jump: the reader just wrote the next turn and should see it,
  // even if they had scrolled back through the thread.
  useEffect(() => {
    if (pendingPrompt === null || conversationId === null) return
    pinnedToBottom.current = true
    setShowJumpToLatest(false)
    scrollToLatestInstant()
  }, [pendingPrompt, conversationId, scrollToLatestInstant])

  const runCount = workflow?.runs.length ?? 0
  const loadedDetailCount = Object.keys(runDetails).length

  useEffect(() => {
    if (conversationId === null) return
    scrollToBottom()
  }, [
    conversationId,
    monitor.run,
    monitor.run?.status,
    monitor.run?.final_output,
    monitor.events.length,
    monitor.timeline.length,
    runCount,
    loadedDetailCount,
    pendingPrompt,
    scrollToBottom,
  ])

  // Keep pinned to the latest message whenever the rendered thread grows (e.g. earlier
  // turns finish fetching, ThinkingPanel expands, or markdown/artifacts lay out).
  useEffect(() => {
    if (conversationId === null) return
    const content = threadContent.current
    if (content === null || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(() => {
      if (pinnedToBottom.current) {
        scrollToLatestInstant()
      }
    })
    observer.observe(content)
    return () => observer.disconnect()
  }, [conversationId, scrollToLatestInstant])

  const generateArtifact = async (format: ArtifactFormat) => {
    const run = monitor.run
    if (run === null || generatingArtifact !== null) return
    const runId = run.id
    activeRun.current = runId
    setGeneratingArtifact(format)
    setArtifactError(null)
    try {
      const file = await api.fetchExport(run.id, format)
      if (activeRun.current !== runId) return
      const url = URL.createObjectURL(file.blob)
      const artifact: Artifact = {
        format,
        title: monitor.workflow?.title ?? file.filename,
        filename: file.filename,
        url,
        size: file.blob.size,
      }
      setArtifacts((current) => {
        const previous = current.find((item) => item.format === format)
        if (previous !== undefined && typeof URL.revokeObjectURL === 'function') {
          URL.revokeObjectURL(previous.url)
        }
        return [...current.filter((item) => item.format !== format), artifact]
      })
      setPreview({ kind: 'artifact', artifact })
    } catch (caught) {
      if (activeRun.current === runId) setArtifactError(describeError(caught))
    } finally {
      if (activeRun.current === runId) setGeneratingArtifact(null)
    }
  }

  const sendMessage = async (rawMessage: string, targetMode: RunMode = mode) => {
    const message = rawMessage.trim()
    if (message === '' || sending) return
    setSending(true)
    setSendError(null)
    pinnedToBottom.current = true
    setShowJumpToLatest(false)
    setPendingPrompt(message)
    setPrompt('')
    try {
      if (conversationId !== null) {
        // A conversation is a workflow. A follow-up adds the next run to it, so the
        // earlier answer, sources and record stay in one thread instead of becoming a
        // second conversation in the sidebar.
        const started = await monitor.startRun(message, targetMode, selectedSkill?.slug)
        setPendingPrompt(null)
        if (!started) setPrompt(message)
        return
      }
      const workflow = await api.createWorkflow({
        title: deriveTitle(message),
        ...(message.length >= 10 ? { objective: message } : {}),
        ...(activeProjectId ? { project_id: activeProjectId } : {}),
      })
      pendingStartMode.current = targetMode
      pendingStartSkill.current = selectedSkill?.slug
      setPendingStartId(workflow.id)
      onStartConversation(workflow)
      await onConversationsChanged()
    } catch (caught) {
      setSendError(describeError(caught))
      setPrompt(message)
      setPendingPrompt(null)
    } finally {
      setSending(false)
    }
  }

  const send = () => sendMessage(prompt, mode)

  const provider = providers?.find((item) => item.is_default) ?? providers?.[0]
  const conversationTitle =
    workflow?.title ?? conversations?.find((item) => item.id === conversationId)?.title ?? null
  const autoStarting = pendingStartId === conversationId
  const showWelcome = conversationId === null && pendingPrompt === null
  const orderedRuns =
    workflow === null ? [] : [...workflow.runs].sort((a, b) => a.run_number - b.run_number)
  const recordedRuns = orderedRuns
    .map((turn) =>
      monitor.run !== null && turn.id === monitor.run.id ? monitor.run : runDetails[turn.id],
    )
    .filter((detail): detail is RunDetail => detail !== undefined)

  const totalSources = recordedRuns.reduce((sum, detail) => sum + detail.sources.length, 0)

  const headerStatus =
    monitor.run !== null
      ? {
          label: statusWord(monitor.run.status),
          tone: statusTone(monitor.run.status),
          glyph: statusGlyph(monitor.run.status),
        }
      : workflow !== null
        ? {
            label: statusWord(workflow.status),
            tone: statusTone(workflow.status),
            glyph: statusGlyph(workflow.status),
          }
        : { label: 'Loading', tone: 'text-ink-500', glyph: 'glyph-idle' }

  return (
    <div className="flex h-full min-h-0 flex-col">
      {conversationId !== null && (
        <header className="material sticky top-0 z-20 flex items-center justify-between gap-4 border-b border-hairline px-4 py-2.5 sm:px-6 sm:py-3">
          <div className="flex min-w-0 items-center gap-2.5">
            {!sidebarOpen && onShowSidebar !== undefined && (
              <button
                type="button"
                onClick={onShowSidebar}
                aria-label="Show sidebar"
                title="Show sidebar ([)"
                className="hidden size-8 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-hairline bg-surface text-ink-400 shadow-card transition-colors hover:border-hairline-strong hover:bg-surface-hover hover:text-bone md:flex"
              >
                <svg
                  viewBox="0 0 16 16"
                  className="size-3.5"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <rect x="2" y="2.75" width="12" height="10.5" rx="2" />
                  <path d="M6 2.75v10.5" />
                </svg>
              </button>
            )}
            <div className="min-w-0">
              <h1 className="truncate text-[13.5px] font-semibold leading-snug tracking-[-0.01em] text-bone">
                {conversationTitle ?? 'Conversation'}
              </h1>
              <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[10.5px] text-ink-600">
                {headerStatus.label !== 'delivered' && (
                  <span className="inline-flex items-center gap-1.5 rounded-md bg-badge px-2 py-0.5">
                    <span className={`glyph ${headerStatus.glyph}`} aria-hidden="true" />
                    <span className={headerStatus.tone}>{headerStatus.label}</span>
                  </span>
                )}
                {monitor.run !== null && (
                  <span>
                    {workflow !== null && workflow.runs.length > 1
                      ? `Turn ${monitor.run.run_number} of ${workflow.runs.length}`
                      : `Run ${monitor.run.run_number}`}
                  </span>
                )}
                {workflow !== null && <span>{relativeTime(workflow.updated_at)}</span>}
              </div>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              onClick={() => {
                setPreview(null)
                setInspectorOpen((open) => !open)
              }}
              aria-expanded={inspectorOpen && preview === null}
              aria-controls="conversation-details"
              className="btn-quiet hidden xl:inline-flex"
            >
              Sources &amp; usage
              {totalSources > 0 && (
                <span className="rounded-md bg-badge px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-ink-400">
                  {totalSources}
                </span>
              )}
            </button>
            <button type="button" onClick={() => onOpenRecord(conversationId)} className="btn">
              Full record
            </button>
          </div>
        </header>
      )}

      <div className="flex min-h-0 flex-1">
        <div className="flex min-w-0 flex-1 flex-col">
          <div className="relative min-h-0 flex-1">
        <div
          ref={scrollArea}
          onScroll={handleThreadScroll}
          className={`chat-scroll h-full overflow-y-auto ${showWelcome ? 'hero-glow' : ''}`}
        >
          <div
            ref={threadContent}
            className={`mx-auto flex w-full max-w-[760px] flex-col px-4 pt-6 pb-10 sm:px-6 sm:pt-8 sm:pb-12 ${
              showWelcome ? 'min-h-full' : ''
            }`}
          >
          {showWelcome && (
            <div className="my-auto">
              <Welcome
                provider={provider}
                providersLoaded={!isStudent && providers !== null}
                onPick={(suggestion, suggestedMode, skillSlug) => {
                  setPrompt(suggestion)
                  if (suggestedMode !== undefined) setMode(suggestedMode)
                  if (skillSlug !== undefined) {
                    const found = skills.find((s) => s.slug === skillSlug && s.is_enabled)
                    if (found !== undefined) setSelectedSkill(found)
                  }
                  setSendError(null)
                }}
                onManageProviders={onManageProviders}
              />
            </div>
          )}

          {conversationId === null && pendingPrompt !== null && (
            <div className="space-y-9">
              <UserTurn text={pendingPrompt} initial={userInitial} />
              <ThinkingTurn />
            </div>
          )}

          {conversationId !== null && (
            <div className="space-y-9">
              {monitor.error !== null && workflow === null && (
                <div className="rounded-card border border-rust/20 bg-rust/[0.06] p-4">
                  <p className="text-[11px] font-semibold text-rust">
                    Cannot load this conversation
                  </p>
                  <p className="mt-1 text-[12px] leading-relaxed text-ink-300">{monitor.error}</p>
                  <button
                    type="button"
                    onClick={() => void monitor.refresh()}
                    className="btn mt-3"
                  >
                    Try again
                  </button>
                </div>
              )}

              {workflow === null && monitor.error === null && <ThinkingTurn label="Loading" />}

              {workflow !== null &&
                orderedRuns.map((turn) => {
                  const live = monitor.run !== null && turn.id === monitor.run.id
                  const detail = live ? monitor.run : (runDetails[turn.id] ?? null)
                  const newest = turn.id === orderedRuns[orderedRuns.length - 1]?.id
                  const request =
                    turn.request_text ??
                    (turn.run_number === 1 ? workflow.objective || workflow.title : null)
                  return (
                    <Fragment key={turn.id}>
                      {request !== null && <UserTurn text={request} at={turn.created_at} initial={userInitial} />}
                      {detail !== null ? (
                        <AssistantTurn
                          workflow={workflow}
                          run={detail}
                          planned={live ? monitor.planned : []}
                          timeline={live ? monitor.timeline : []}
                          streaming={live && monitor.streaming}
                          busy={live && monitor.busy}
                          deciding={live && monitor.deciding}
                          isCurrent={live}
                          onOpenRecord={() => onOpenRecord(workflow.id)}
                          onCancel={() => void monitor.cancelRun()}
                          onRunAgain={() => {
                            pinnedToBottom.current = true
                            setShowJumpToLatest(false)
                            void monitor.startRun(turn.request_text ?? undefined, mode)
                          }}
                          onDecision={monitor.decide}
                          onPreviewSource={(source) => setPreview({ kind: 'source', source })}
                          artifacts={live ? artifacts : []}
                          generatingArtifact={live ? generatingArtifact : null}
                          artifactError={live ? artifactError : null}
                          onGenerateArtifact={(format) => void generateArtifact(format)}
                          onPreviewArtifact={(artifact) => setPreview({ kind: 'artifact', artifact })}
                          onOpenCanvas={(artifact) => setPreview({ kind: 'canvas', artifact })}
                          onFollowUp={(nextPrompt, nextMode) => {
                            if (nextMode !== undefined) setMode(nextMode)
                            void sendMessage(nextPrompt, nextMode ?? mode)
                          }}
                        />
                      ) : monitor.run === null && newest ? (
                        <ThinkingTurn />
                      ) : (
                        <EarlierAnswer
                          failed={runDetailsError}
                          onOpenRecord={() => onOpenRecord(workflow.id)}
                        />
                      )}
                    </Fragment>
                  )
                })}

              {conversationId !== null &&
                pendingPrompt !== null &&
                !orderedRuns.some((turn) => turn.request_text === pendingPrompt) && (
                  <Fragment>
                    <UserTurn text={pendingPrompt} initial={userInitial} />
                    <ThinkingTurn label="Starting" />
                  </Fragment>
                )}

              {workflow !== null &&
                monitor.run === null &&
                workflow.runs.length === 0 &&
                autoStarting && <ThinkingTurn />}

              {workflow !== null &&
                monitor.run === null &&
                workflow.runs.length === 0 &&
                !autoStarting && (
                  <IdleTurn busy={monitor.busy} onStart={() => void monitor.startRun()} />
                )}
            </div>
          )}

          </div>
        </div>
        <div
          className="pointer-events-none absolute inset-x-0 bottom-0 h-8 bg-gradient-to-t from-canvas via-canvas/75 to-transparent"
          aria-hidden="true"
        />
        {showJumpToLatest && !showWelcome && (
          <div className="pointer-events-none absolute inset-x-0 bottom-3 z-10 flex justify-center">
            <button
              type="button"
              onClick={jumpToLatest}
              aria-label="Scroll to latest message"
              className="material pointer-events-auto inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-hairline-strong px-3 py-1.5 text-[11.5px] font-medium text-ink-200 shadow-float transition-[border-color,color,transform] duration-150 hover:border-ember/40 hover:text-bone active:scale-95"
            >
              <svg
                viewBox="0 0 16 16"
                className="size-3.5 text-ember-soft"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d="M8 3.25v9.5M4 8.75 8 12.75l4-4" />
              </svg>
              <span>Latest</span>
            </button>
          </div>
        )}
      </div>

      <ChatComposer
        value={prompt}
        onChange={(value) => {
          setPrompt(value)
          if (sendError !== null) setSendError(null)
        }}
        onSubmit={() => void send()}
        mode={mode}
        onModeChange={setMode}
        skills={skills}
        selectedSkill={selectedSkill}
        onSkillChange={setSelectedSkill}
        disabled={sending}
        autoFocus={conversationId === null}
        note={
          conversationId === null
            ? undefined
            : 'Enter adds a turn to this conversation · Shift+Enter for a new line'
        }
        error={sendError ?? (monitor.workflow !== null ? monitor.error : null)}
        placeholder={
          conversationId === null
            ? 'Ask Auron to research, verify, and write…'
            : 'Ask a new question…'
        }
      />
        </div>

        {preview === null && inspectorOpen && conversationId !== null && (
          <aside
            id="conversation-details"
            aria-label="Sources and usage"
            className="hidden w-[360px] shrink-0 border-l border-hairline bg-canvas-subtle xl:flex xl:min-h-0 xl:flex-col"
          >
            <ConversationInspector
              runs={orderedRuns}
              details={recordedRuns}
              provider={provider}
              providersLoaded={providers !== null}
              onPreviewSource={(source) => setPreview({ kind: 'source', source })}
              onClose={() => setInspectorOpen(false)}
            />
          </aside>
        )}

        {preview !== null &&
          (preview.kind === 'source' ||
            preview.kind === 'canvas' ||
            (workflow !== null && monitor.run !== null)) && (
            <aside
              aria-label={
                preview.kind === 'source'
                  ? 'Source preview'
                  : preview.kind === 'canvas'
                    ? 'Canvas preview'
                    : 'Document preview'
              }
              className="hidden shrink-0 border-l border-hairline bg-canvas-subtle lg:flex lg:min-h-0 lg:w-[440px] lg:flex-col xl:w-[480px]"
            >
              {preview.kind === 'source' ? (
                <SourcePreview source={preview.source} onClose={() => setPreview(null)} />
              ) : preview.kind === 'canvas' ? (
                <CanvasPreview artifact={preview.artifact} onClose={() => setPreview(null)} />
              ) : (
                workflow !== null &&
                monitor.run !== null && (
                  <ArtifactPreview
                    artifact={preview.artifact}
                    workflow={workflow}
                    run={monitor.run}
                    onClose={() => setPreview(null)}
                  />
                )
              )}
            </aside>
          )}
      </div>

      {preview !== null && preview.kind === 'source' && (
        <SourcePreviewSheet source={preview.source} onClose={() => setPreview(null)} />
      )}
      {preview !== null && preview.kind === 'canvas' && (
        <CanvasPreviewSheet artifact={preview.artifact} onClose={() => setPreview(null)} />
      )}
      {preview !== null &&
        preview.kind === 'artifact' &&
        workflow !== null &&
        monitor.run !== null && (
          <ArtifactPreviewSheet
            artifact={preview.artifact}
            workflow={workflow}
            run={monitor.run}
            onClose={() => setPreview(null)}
          />
        )}
    </div>
  )
}
