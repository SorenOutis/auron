import { Fragment, useCallback, useEffect, useRef, useState } from 'react'

import { ArtifactPreview, ArtifactPreviewSheet } from '../components/artifacts/ArtifactPreview'
import { AuronMark } from '../components/AuronMark'
import { AssistantTurn } from '../components/chat/AssistantTurn'
import { ChatComposer } from '../components/chat/ChatComposer'
import { ConversationInspector } from '../components/chat/ConversationInspector'
import { SourcePreview, SourcePreviewSheet } from '../components/sources/SourcePreview'
import { describeError } from '../features/auth/auth-context'
import { useRunMonitor } from '../features/runs/useRunMonitor'
import { api } from '../lib/api'
import type { ProviderConfig, RunDetail, Workflow, WorkflowSource } from '../lib/api'
import type { Artifact, ArtifactFormat } from '../lib/artifacts'
import {
  deriveTitle,
  formatWhen,
  isActiveStatus,
  relativeTime,
  statusGlyph,
  statusTone,
  statusWord,
} from '../lib/status'

type SuggestionKind = 'research' | 'draft' | 'verify' | 'compare'

type PreviewTarget =
  | { kind: 'source'; source: WorkflowSource }
  | { kind: 'artifact'; artifact: Artifact }

const SUGGESTIONS: {
  label: string
  kind: SuggestionKind
  title: string
  prompt: string
}[] = [
  {
    label: 'Research',
    kind: 'research',
    title: 'Explain a question',
    prompt:
      "Explain nitrate levels in Riverdale's water supply and what drives them. Cite the sources you use.",
  },
  {
    label: 'Draft',
    kind: 'draft',
    title: 'Write a briefing',
    prompt:
      'Draft a one-page briefing on how small teams should evaluate an AI model before adopting it.',
  },
  {
    label: 'Verify',
    kind: 'verify',
    title: 'Check a claim',
    prompt:
      'Find sources that support or contradict the claim that remote work raises productivity for software teams.',
  },
  {
    label: 'Compare',
    kind: 'compare',
    title: 'Compare options',
    prompt:
      'Compare Postgres and SQLite for a small multi-tenant SaaS, and recommend one with evidence.',
  },
]

function SuggestionIcon({ kind }: { kind: SuggestionKind }) {
  const common = {
    className: 'size-[15px]',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.6,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
    'aria-hidden': true,
  }

  if (kind === 'research') {
    return (
      <svg viewBox="0 0 18 18" {...common}>
        <circle cx="8" cy="8" r="4.75" />
        <path d="m11.5 11.5 3.2 3.2" />
      </svg>
    )
  }
  if (kind === 'draft') {
    return (
      <svg viewBox="0 0 18 18" {...common}>
        <path d="M11.5 2.8 15.2 6.5 6.6 15.1l-4.2.9.9-4.2 8.2-9Z" />
        <path d="m10.2 4.1 3.7 3.7" />
      </svg>
    )
  }
  if (kind === 'verify') {
    return (
      <svg viewBox="0 0 18 18" {...common}>
        <path d="M9 2.3 14.5 4.4v4.1c0 3.5-2.2 5.9-5.5 7.2-3.3-1.3-5.5-3.7-5.5-7.2V4.4L9 2.3Z" />
        <path d="m6.6 8.8 1.7 1.7 3.2-3.2" />
      </svg>
    )
  }
  return (
    <svg viewBox="0 0 18 18" {...common}>
      <path d="M9 3v12M4.2 5.5h7.1a2.5 2.5 0 0 1 0 5H6.7a2.5 2.5 0 0 0 0 5H14" />
    </svg>
  )
}

function UserTurn({ text, at }: { text: string; at?: string | null }) {
  return (
    <article className="turn-in flex justify-end" aria-label="Your message">
      <div className="max-w-[86%] sm:max-w-[76%]">
        <div className="rounded-[20px] rounded-br-[7px] bg-[#322b25] px-4 py-2.5 ring-1 ring-inset ring-white/[0.045]">
          <p className="whitespace-pre-wrap text-[14.5px] leading-[1.55] text-bone">{text}</p>
        </div>
        {at !== undefined && at !== null && (
          <p className="mt-1.5 pr-1 text-right text-[10px] text-ink-600">{formatWhen(at)}</p>
        )}
      </div>
    </article>
  )
}

function TypingDots({ label }: { label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5" aria-hidden="true">
      <span className="flex items-center gap-[3px]">
        {[0, 1, 2].map((index) => (
          <span
            key={index}
            className="typing-dot size-1 rounded-full bg-ember-soft"
            style={{ animationDelay: `${index * 140}ms` }}
          />
        ))}
      </span>
      <span className="text-[10.5px] font-medium text-ink-500">{label}</span>
    </span>
  )
}

function ThinkingTurn({ label = 'Starting' }: { label?: string }) {
  return (
    <article className="turn-in flex gap-3 sm:gap-3.5" aria-label="Auron is working">
      <AuronMark />
      <div className="min-w-0 flex-1 pt-0.5">
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
          <span className="text-[13.5px] font-semibold leading-none text-bone">Auron</span>
          <span className="inline-flex items-center rounded-full bg-white/[0.055] px-2 py-0.5 text-[10.5px] font-medium text-ink-400">
            {label}
          </span>
          <TypingDots label="Working" />
        </div>
        <p className="mt-2 max-w-[58ch] text-[13px] leading-relaxed text-ink-500">
          Planning the task, then retrieving sources, writing a draft, and checking the
          claims.
        </p>
        <div className="mt-3 h-1 w-full max-w-sm overflow-hidden rounded-full bg-white/[0.055]">
          <div className="bar-sweep h-full w-1/4 rounded-full bg-ember/70" />
        </div>
      </div>
    </article>
  )
}

/** A turn whose record is still arriving, or could not be read. */
function EarlierAnswer({ failed, onOpenRecord }: { failed: boolean; onOpenRecord: () => void }) {
  return (
    <article className="turn-in flex gap-3 sm:gap-3.5" aria-label="Auron response">
      <AuronMark />
      <div className="min-w-0 flex-1 pt-0.5">
        <span className="text-[13.5px] font-semibold leading-none text-bone">Auron</span>
        <p className="mt-2 text-[12.5px] leading-relaxed text-ink-500">
          {failed
            ? 'This earlier answer could not be loaded here.'
            : 'Loading this earlier answer…'}
        </p>
        {failed && (
          <button type="button" onClick={onOpenRecord} className="btn-quiet -ml-2 mt-1">
            Open the full record
          </button>
        )}
      </div>
    </article>
  )
}

function IdleTurn({ busy, onStart }: { busy: boolean; onStart: () => void }) {
  return (
    <article className="turn-in flex gap-3 sm:gap-3.5">
      <AuronMark />
      <div className="panel min-w-0 flex-1 p-4">
        <span className="text-[13.5px] font-semibold leading-none text-bone">Auron</span>
        <p className="mt-2 max-w-[58ch] text-[13px] leading-relaxed text-ink-400">
          This conversation has not run yet. Starting it plans the task, retrieves sources,
          writes a draft, and checks the claims.
        </p>
        <button type="button" onClick={onStart} disabled={busy} className="btn btn-primary mt-3">
          {busy ? 'Starting…' : 'Start run'}
        </button>
      </div>
    </article>
  )
}

function Welcome({
  provider,
  providersLoaded,
  onPick,
  onManageProviders,
}: {
  provider: ProviderConfig | undefined
  providersLoaded: boolean
  onPick: (prompt: string) => void
  onManageProviders: () => void
}) {
  return (
    <div className="py-4 sm:py-6">
      <div className="hidden items-center gap-3 sm:flex">
        <AuronMark size="lg" />
        <div>
          <p className="text-[11px] font-medium text-ember-soft">Auron</p>
          <p className="mt-0.5 text-[11px] text-ink-600">Multi-agent workflow</p>
        </div>
      </div>

      <h1 className="mt-2 max-w-[19ch] text-[34px] font-semibold leading-[1.04] tracking-[-0.04em] text-bone sm:mt-5 sm:text-[44px]">
        What should we work through?
      </h1>
      <p className="mt-3.5 max-w-[54ch] text-[14px] leading-[1.6] text-ink-400">
        Ask a question and Auron plans the work, retrieves sources, writes an answer, and
        checks its own claims. Every claim keeps its source, and every run stays in the
        sidebar.
      </p>

      {provider !== undefined && (
        <p className="mt-5 inline-flex max-w-full flex-wrap items-center gap-x-2 gap-y-1 rounded-full border border-hairline bg-white/[0.03] px-3 py-1.5 text-[11px] text-ink-500">
          <span
            className={`glyph ${provider.last_test_ok === false ? 'glyph-warn' : 'glyph-ok'}`}
            aria-hidden="true"
          />
          <span>Working through</span>
          <span className="font-medium text-ink-200">{provider.display_name}</span>
          <span className="text-ink-600">
            · <span className="hidden sm:inline">{provider.provider_type} · </span>
            <span className="font-mono text-[10.5px]">{provider.model_name}</span>
          </span>
        </p>
      )}

      {provider !== undefined && provider.last_test_ok === false && (
        // A run cannot start through a provider whose last test failed. Saying so here
        // is cheaper than letting the reader write a question and watch it fail.
        <div className="mt-4 flex items-start gap-3 rounded-card border border-ochre/20 bg-ochre/[0.055] p-3.5">
          <span className="mt-1.5 glyph glyph-warn" aria-hidden="true" />
          <div>
            <p className="text-[12px] leading-relaxed text-ink-300">
              The last connection test for {provider.display_name} failed, so a run may not
              start.
            </p>
            <button type="button" onClick={onManageProviders} className="btn mt-2.5">
              Check provider
            </button>
          </div>
        </div>
      )}

      <div className="mt-6 grid gap-2.5 sm:grid-cols-2">
        {SUGGESTIONS.map((suggestion) => (
          <button
            key={suggestion.label}
            type="button"
            onClick={() => onPick(suggestion.prompt)}
            className="group cursor-pointer rounded-[16px] border border-hairline bg-white/[0.028] p-3.5 text-left transition-all duration-200 hover:border-hairline-strong hover:bg-white/[0.055] hover:shadow-card motion-safe:hover:-translate-y-0.5"
          >
            <div className="flex items-center gap-2.5">
              <span className="flex size-7 items-center justify-center rounded-[8px] bg-white/[0.06] text-ember-soft transition-colors group-hover:bg-ember/10">
                <SuggestionIcon kind={suggestion.kind} />
              </span>
              <span className="text-[10.5px] font-medium tracking-[0.01em] text-ink-500">
                {suggestion.label}
              </span>
            </div>
            <span className="mt-2.5 block text-[13px] font-semibold text-ink-200 group-hover:text-bone">
              {suggestion.title}
            </span>
            <span className="mt-1 line-clamp-2 block text-[11px] leading-relaxed text-ink-500">
              {suggestion.prompt}
            </span>
          </button>
        ))}
      </div>

      {providersLoaded && provider === undefined && (
        <div className="mt-8 flex items-start gap-3 rounded-card border border-ochre/20 bg-ochre/[0.055] p-4">
          <span className="mt-1.5 glyph glyph-warn" aria-hidden="true" />
          <div>
            <p className="text-[12.5px] leading-relaxed text-ink-300">
              No provider is configured yet. Auron needs an OpenAI-compatible endpoint or a
              local Ollama runtime before a task can run.
            </p>
            <button type="button" onClick={onManageProviders} className="btn mt-2.5">
              Add provider
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

export function DashboardPage({
  conversationId,
  conversations,
  onStartConversation,
  onOpenRecord,
  onManageProviders,
  onConversationsChanged,
}: {
  conversationId: string | null
  conversations: Workflow[] | null
  onStartConversation: (workflow: Workflow) => void
  onOpenRecord: (id: string) => void
  onManageProviders: () => void
  onConversationsChanged: () => void
}) {
  const monitor = useRunMonitor(conversationId)
  const workflow = monitor.workflow
  const currentRunId = monitor.run?.id
  const startRun = monitor.startRun
  const [providers, setProviders] = useState<ProviderConfig[] | null>(null)
  const [prompt, setPrompt] = useState('')
  const [sending, setSending] = useState(false)
  const [sendError, setSendError] = useState<string | null>(null)
  const [pendingPrompt, setPendingPrompt] = useState<string | null>(null)
  const [pendingStartId, setPendingStartId] = useState<string | null>(null)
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
    void api
      .listProviders()
      .then(setProviders)
      .catch(() => setProviders([]))
  }, [])

  // A conversation that arrives from the composer has a workflow but no run yet. Start
  // it once the monitor has loaded the workflow, so the run is created against the real
  // workflow rather than against the id the previous conversation was watching.
  useEffect(() => {
    if (conversationId === null || pendingStartId !== conversationId) return
    if (workflow === null) return
    setPendingStartId(null)
    if (workflow.runs.length > 0) return
    void startRun()
  }, [conversationId, pendingStartId, workflow, startRun])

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

  const scrollToBottom = useCallback(() => {
    const area = scrollArea.current
    if (area === null) return
    const distance = area.scrollHeight - area.scrollTop - area.clientHeight
    if (distance < 280) {
      area.scrollTop = area.scrollHeight
    }
  }, [])

  useEffect(() => {
    const area = scrollArea.current
    if (area === null) return
    // The welcome screen starts at its beginning; a conversation opens at its end, where
    // the answer is. Scrolling a tall welcome to the bottom hides the question.
    if (conversationId === null) {
      area.scrollTop = 0
      return
    }
    area.scrollTop = area.scrollHeight
  }, [conversationId, monitor.workflow?.id, monitor.run?.id])

  // Sending is a deliberate jump, not the stream following along: the reader just wrote
  // the next turn and should see it, even if they had scrolled back through the thread.
  useEffect(() => {
    // Only inside a conversation: the welcome screen shows the pending question at its
    // own pace, and jumping to the bottom would hide it.
    if (pendingPrompt === null || conversationId === null) return
    const area = scrollArea.current
    if (area === null) return
    area.scrollTop = area.scrollHeight
  }, [pendingPrompt, conversationId])

  useEffect(() => {
    // Follow the stream only while there is a run to follow. The welcome screen has no
    // events, and scrolling it to its bottom would hide the question being asked.
    if (monitor.run === null) return
    scrollToBottom()
  }, [monitor.run, monitor.events.length, monitor.timeline.length, pendingPrompt, scrollToBottom])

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

  const send = async () => {
    const message = prompt.trim()
    if (message === '' || sending) return
    setSending(true)
    setSendError(null)
    setPendingPrompt(message)
    setPrompt('')
    try {
      if (conversationId !== null) {
        // A conversation is a workflow. A follow-up adds the next run to it, so the
        // earlier answer, sources and record stay in one thread instead of becoming a
        // second conversation in the sidebar.
        const started = await monitor.startRun(message)
        setPendingPrompt(null)
        if (!started) setPrompt(message)
        return
      }
      const workflow = await api.createWorkflow({
        title: deriveTitle(message),
        objective: message,
      })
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
          <div className="min-w-0">
            <h1 className="truncate text-[13.5px] font-semibold leading-snug tracking-[-0.01em] text-bone">
              {conversationTitle ?? 'Conversation'}
            </h1>
            <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[10.5px] text-ink-600">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/[0.05] px-2 py-0.5">
                <span className={`glyph ${headerStatus.glyph}`} aria-hidden="true" />
                <span className={headerStatus.tone}>{headerStatus.label}</span>
              </span>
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
        <div ref={scrollArea} className="chat-scroll h-full overflow-y-auto">
          <div
            className={`mx-auto flex w-full max-w-[760px] flex-col px-4 pt-6 pb-10 sm:px-6 sm:pt-8 sm:pb-12 ${
              showWelcome ? 'min-h-full' : ''
            }`}
          >
          {showWelcome && (
            <div className="my-auto">
              <Welcome
                provider={provider}
                providersLoaded={providers !== null}
                onPick={(suggestion) => {
                  setPrompt(suggestion)
                  setSendError(null)
                }}
                onManageProviders={onManageProviders}
              />
            </div>
          )}

          {conversationId === null && pendingPrompt !== null && (
            <div className="space-y-9">
              <UserTurn text={pendingPrompt} />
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
                      {request !== null && <UserTurn text={request} at={turn.created_at} />}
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
                          onRunAgain={() => void monitor.startRun()}
                          onDecision={monitor.decide}
                          onPreviewSource={(source) => setPreview({ kind: 'source', source })}
                          artifacts={live ? artifacts : []}
                          generatingArtifact={live ? generatingArtifact : null}
                          artifactError={live ? artifactError : null}
                          onGenerateArtifact={(format) => void generateArtifact(format)}
                          onPreviewArtifact={(artifact) => setPreview({ kind: 'artifact', artifact })}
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
                    <UserTurn text={pendingPrompt} />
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
      </div>

      <ChatComposer
        value={prompt}
        onChange={(value) => {
          setPrompt(value)
          if (sendError !== null) setSendError(null)
        }}
        onSubmit={() => void send()}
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
            className="hidden w-[360px] shrink-0 border-l border-hairline bg-[#191714]/75 xl:flex xl:min-h-0 xl:flex-col"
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
          (preview.kind === 'source' || (workflow !== null && monitor.run !== null)) && (
            <aside
              aria-label={preview.kind === 'source' ? 'Source preview' : 'Document preview'}
              className="hidden w-[360px] shrink-0 border-l border-hairline bg-[#191714]/75 xl:flex xl:min-h-0 xl:flex-col"
            >
              {preview.kind === 'source' ? (
                <SourcePreview source={preview.source} onClose={() => setPreview(null)} />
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
