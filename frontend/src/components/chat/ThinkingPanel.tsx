import { useId, useState } from 'react'

import type { RunStatus, WorkflowStep } from '../../lib/api'
import { progressOf } from '../../lib/progress'
import { safeExternalUrl } from '../../lib/sources'
import { isActiveStatus } from '../../lib/status'
import type { Status, TimelineChild, TimelineItem } from '../../lib/timeline'
import { formatElapsed } from '../../lib/timeline'
import { useElapsed } from '../../lib/useElapsed'

function Chevron({ open }: { open: boolean }) {
  return (
    <svg
      viewBox="0 0 14 14"
      className={`size-3 shrink-0 text-ink-500 transition-transform duration-150 ${
        open ? 'rotate-0' : '-rotate-90'
      }`}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="m3.5 5.25 3.5 3.5 3.5-3.5" />
    </svg>
  )
}

function StepIcon({ node, status }: { node: string; status: Status }) {
  const tone =
    status === 'running'
      ? 'text-ember'
      : status === 'failed'
        ? 'text-rust'
        : 'text-ink-500'
  const common = {
    className: `size-[15px] shrink-0 ${tone}`,
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.45,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
    'aria-hidden': true,
  }

  if (node === 'research') {
    return (
      <svg viewBox="0 0 16 16" {...common}>
        <circle cx="7" cy="7" r="4.25" />
        <path d="m10.25 10.25 3.25 3.25" />
      </svg>
    )
  }
  if (node === 'analysis') {
    return (
      <svg viewBox="0 0 16 16" {...common}>
        <path d="M8 2.25 13.75 5.5 8 8.75 2.25 5.5 8 2.25Z" />
        <path d="m2.25 8.5 5.75 3.25 5.75-3.25" />
      </svg>
    )
  }
  if (node === 'fact_check') {
    return (
      <svg viewBox="0 0 16 16" {...common}>
        <path d="M8 2 13 3.9v3.7c0 3.1-2 5.2-5 6.4-3-1.2-5-3.3-5-6.4V3.9L8 2Z" />
        <path d="m5.8 8 1.5 1.5 2.9-3" />
      </svg>
    )
  }
  if (node === 'review') {
    return (
      <svg viewBox="0 0 16 16" {...common}>
        <path d="M3 8.2 6.2 11.4 13 4.6" />
      </svg>
    )
  }
  if (node === 'writer' || node === 'run') {
    return (
      <svg viewBox="0 0 16 16" {...common}>
        <path d="M8 2.2 9.45 6.55 13.8 8 9.45 9.45 8 13.8 6.55 9.45 2.2 8l4.35-1.45L8 2.2Z" />
      </svg>
    )
  }
  // orchestrator / plan / default
  return (
    <svg viewBox="0 0 16 16" {...common}>
      <circle cx="4.5" cy="4.5" r="1.5" />
      <circle cx="11.5" cy="8" r="1.5" />
      <circle cx="4.5" cy="11.5" r="1.5" />
      <path d="M6 4.5h2.25A1.75 1.75 0 0 1 10 6.25V8M6 11.5h2.25A1.75 1.75 0 0 0 10 9.75V8" />
    </svg>
  )
}

function domainOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}

function InlinePill({
  dot,
  label,
  meta,
}: {
  dot: string
  label: string
  meta?: string | null
}) {
  return (
    <span className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-hairline bg-surface px-2.5 py-0.5 text-[11.5px] leading-5 shadow-[0_1px_1px_rgba(0,0,0,0.03)]">
      <span className={`size-1.5 shrink-0 rounded-full ${dot}`} aria-hidden="true" />
      <span className="truncate font-medium text-ink-200">{label}</span>
      {meta !== undefined && meta !== null && meta !== '' && (
        <span className="shrink-0 truncate text-ink-500">{meta}</span>
      )}
    </span>
  )
}

function ThinkingChild({ child }: { child: TimelineChild }) {
  if (child.kind === 'plan') {
    return (
      <div className="flex flex-wrap gap-1.5">
        {child.nodes.map((node) => (
          <InlinePill key={node} dot="bg-ember" label={node.replace(/_/g, ' ')} />
        ))}
      </div>
    )
  }

  if (child.kind === 'search') {
    return (
      <InlinePill
        dot="bg-ember"
        label={child.query}
        meta={`${child.results} result${child.results === 1 ? '' : 's'}`}
      />
    )
  }

  if (child.kind === 'sources') {
    return (
      <div className="flex flex-wrap gap-1.5">
        {child.sources.map((source) => {
          const href = safeExternalUrl(source.url)
          const content = (
            <>
              <span className="size-1.5 shrink-0 rounded-full bg-moss" aria-hidden="true" />
              <span className="font-mono text-[10.5px] text-ink-500">{source.source_id}</span>
              <span className="max-w-[200px] truncate font-medium text-ink-200">
                {domainOf(source.url)}
              </span>
            </>
          )
          return href !== null ? (
            <a
              key={source.source_id}
              href={href}
              target="_blank"
              rel="noreferrer"
              title={source.title}
              className="inline-flex items-center gap-1.5 rounded-full border border-hairline bg-surface px-2.5 py-0.5 text-[11.5px] leading-5 transition-colors hover:border-hairline-strong hover:bg-surface-hover"
            >
              {content}
            </a>
          ) : (
            <span
              key={source.source_id}
              title={source.title}
              className="inline-flex items-center gap-1.5 rounded-full border border-hairline bg-surface px-2.5 py-0.5 text-[11.5px] leading-5"
            >
              {content}
            </span>
          )
        })}
      </div>
    )
  }

  if (child.kind === 'count') {
    return <InlinePill dot="bg-ink-500" label={child.label} meta={child.meta} />
  }

  if (child.kind === 'verdict') {
    return (
      <InlinePill
        dot={child.verdict === 'approve' ? 'bg-moss' : child.verdict === 'reject' ? 'bg-rust' : 'bg-ochre'}
        label={child.verdict}
        meta={child.notes > 0 ? `${child.notes} note${child.notes === 1 ? '' : 's'}` : null}
      />
    )
  }

  return (
    <span className="text-[11.5px] text-ink-500">
      {child.text}
    </span>
  )
}

/**
 * Minimal borderless thinking disclosure matching the quiet icon-rail + inline-pill pattern.
 *
 * Stays open while the engine is working and folds into a calm receipt ("Thought for 6s")
 * once the run finishes — unless the reader toggled it by hand.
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
  if (open || working || waiting) {
    if (progress.total > 0 && (working || waiting)) {
      meta.push(`${progress.finished} of ${progress.total} steps`)
    } else if (timeline.length > 0) {
      meta.push(`${timeline.length} step${timeline.length === 1 ? '' : 's'}`)
    }
    if (working && elapsed !== null) meta.push(formatElapsed(elapsed))
    if (tokens > 0) meta.push(`${tokens.toLocaleString()} tokens`)
  }

  return (
    <section className="mt-2.5">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={bodyId}
        onClick={() => setManualOpen(!open)}
        className="group inline-flex max-w-full cursor-pointer items-center gap-2 rounded-md py-1 text-left transition-colors hover:text-bone focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ember/40"
      >
        <Chevron open={open} />
        <span
          className={
            working
              ? 'think-shimmer text-[13px] font-medium'
              : 'text-[13px] font-medium text-ink-500 group-hover:text-ink-300'
          }
        >
          {label}
        </span>
        {meta.length > 0 && (
          <span className="truncate font-mono text-[10.5px] tabular-nums text-ink-600">
            {meta.join(' · ')}
          </span>
        )}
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
          className="mt-1.5 h-[2px] w-full max-w-[240px] overflow-hidden rounded-full bg-badge"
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
        <ol id={bodyId} className="mt-2.5 space-y-2.5">
          {timeline.map((item, idx) => {
            const isLast = idx === timeline.length - 1
            const hasDetails =
              item.children.length > 0 || (item.detail !== null && item.detail !== '')
            const titleTone =
              item.status === 'failed'
                ? 'text-rust'
                : item.status === 'running'
                  ? 'text-bone'
                  : 'text-ink-400'

            return (
              <li key={item.key} className="relative">
                <div className="flex items-center gap-2.5">
                  <StepIcon node={item.node ?? ''} status={item.status} />
                  <span className={`text-[13px] leading-snug ${titleTone}`}>{item.title}</span>
                  {item.status === 'running' && (
                    <span
                      className="size-1.5 rounded-full bg-ember marker-live"
                      aria-hidden="true"
                    />
                  )}
                </div>

                {(hasDetails || !isLast) && (
                  <div
                    className={`ml-[7px] border-l border-hairline pl-5 ${
                      hasDetails ? 'mt-1.5 space-y-1.5 pb-1' : 'h-2.5'
                    }`}
                  >
                    {item.detail !== null && item.detail !== '' && (
                      <p
                        className={`text-[11.5px] leading-relaxed ${
                          item.status === 'failed' ? 'text-rust' : 'text-ink-500'
                        }`}
                      >
                        {item.detail}
                      </p>
                    )}
                    {item.children.map((child, childIndex) => (
                      <ThinkingChild key={childIndex} child={child} />
                    ))}
                  </div>
                )}
              </li>
            )
          })}
        </ol>
      )}
    </section>
  )
}
