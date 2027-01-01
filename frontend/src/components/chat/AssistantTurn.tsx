import { useState } from 'react'

import { DocumentSuggestion } from '../artifacts/DocumentSuggestion'
import { AuronMark } from '../AuronMark'
import { Markdown } from '../Markdown'
import { SourceList } from '../sources/SourceList'
import { ThinkingPanel } from './ThinkingPanel'
import { extractChatArtifact } from '../../lib/chatArtifacts'
import type { ChatArtifact } from '../../lib/chatArtifacts'
import { suggestFollowUps } from '../../lib/followUps'
import type {
  ApprovalDecision,
  RunDetail,
  RunMode,
  WorkflowDetail,
  WorkflowSource,
} from '../../lib/api'
import type { Artifact, ArtifactFormat } from '../../lib/artifacts'
import {
  formatWhen,
  isActiveStatus,
  statusGlyph,
  statusTone,
  statusWord,
} from '../../lib/status'
import type { TimelineItem } from '../../lib/timeline'
import { labelForNode, nodeBase } from '../../lib/timeline'

function wordCount(source: string): number {
  return source.split(/\s+/).filter(Boolean).length
}

/**
 * Only offer Word/PDF/PPTX/Excel export for substantive deliverables (researched
 * answers, long responses, or structured headings/tables), never for casual greetings.
 */
function isExportWorthy(run: RunDetail): boolean {
  const text = (run.final_output ?? '').trim()
  if (text === '') return false
  if (run.sources.length > 0) return true
  const words = wordCount(text)
  if (words >= 100) return true
  const structured = /^#{1,3}\s+/m.test(text) || /^\|.+\|$/m.test(text)
  return structured && words >= 50
}

/** What to call the text in `final_output` before anyone approved it. */
function outputLabel(run: RunDetail): string {
  if (run.awaiting_approval) return 'Draft · awaiting your decision'
  if (run.status === 'completed' || run.status === 'completed_with_findings') return 'Answer'
  return 'Draft so far'
}

/**
 * One assistant turn: the run, answered.
 *
 * A chat window puts the answer first and the work behind it. So the turn leads with the
 * draft, folds the run's thinking into one panel above it (open while the engine works,
 * collapsed to a receipt afterwards), and puts the one human decision the engine can ask
 * for inline — where the reader already is.
 */
export function AssistantTurn({
  workflow,
  run,
  planned,
  timeline,
  streaming,
  busy,
  deciding,
  onOpenRecord,
  onCancel,
  onRunAgain,
  onDecision,
  onPreviewSource,
  artifacts,
  generatingArtifact,
  artifactError,
  onGenerateArtifact,
  onPreviewArtifact,
  onOpenCanvas,
  onFollowUp,
  isCurrent = true,
}: {
  workflow: WorkflowDetail
  run: RunDetail
  planned: string[]
  timeline: TimelineItem[]
  streaming: boolean
  busy: boolean
  deciding: boolean
  onOpenRecord: () => void
  onCancel: () => void
  onRunAgain: () => void
  onDecision: (
    decision: ApprovalDecision,
    note: string,
    revisionDraftHash?: string | null,
  ) => Promise<void>
  onPreviewSource: (source: WorkflowSource) => void
  artifacts: Artifact[]
  generatingArtifact: ArtifactFormat | null
  artifactError: string | null
  onGenerateArtifact: (format: ArtifactFormat) => void
  onPreviewArtifact: (artifact: Artifact) => void
  onOpenCanvas?: (artifact: ChatArtifact) => void
  onFollowUp?: (prompt: string, mode?: RunMode) => void
  /** False for an earlier turn in the conversation: it can be read, not operated on. */
  isCurrent?: boolean
}) {
  const [note, setNote] = useState('')
  const [copied, setCopied] = useState(false)
  const active = isActiveStatus(run.status)
  const runningStep = run.steps.find((step) => step.status === 'running')
  const current = runningStep !== undefined ? labelForNode(nodeBase(runningStep.step_key)) : null
  const label = statusWord(run.status)
  const lastReview = run.reviews[run.reviews.length - 1]
  const tokens = run.tokens_in + run.tokens_out
  const cancelRequested = run.cancel_requested_at !== null
  const highFindings = run.findings.filter((finding) => finding.severity === 'high').length
  const mediumFindings = run.findings.filter((finding) => finding.severity === 'medium').length
  const canvasArtifact =
    run.final_output !== null && onOpenCanvas !== undefined
      ? extractChatArtifact(run.final_output, workflow.title)
      : null
  const followUps =
    isCurrent && !active && !run.awaiting_approval && onFollowUp !== undefined
      ? suggestFollowUps(run, workflow.title)
      : []

  const decide = async (decision: ApprovalDecision) => {
    await onDecision(decision, note.trim(), run.draft_hash ?? null)
    setNote('')
  }

  const copyAnswer = async () => {
    if (run.final_output === null) return
    try {
      await navigator.clipboard?.writeText(run.final_output)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      // Clipboard may be unavailable in restricted contexts.
    }
  }

  return (
    <article className="turn-in flex gap-3 sm:gap-3.5" aria-label="Auron response">
      <AuronMark />

      <div className="min-w-0 flex-1 pt-0.5">
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
          <span className="text-[13.5px] font-semibold leading-none text-bone">Auron</span>
          {run.status !== 'completed' && (
            <span
              className={`inline-flex items-center gap-1.5 rounded-md bg-badge px-2 py-0.5 text-[10.5px] font-medium ${statusTone(run.status)}`}
            >
              <span className={`glyph ${statusGlyph(run.status)}`} aria-hidden="true" />
              {label}
              {current !== null && active && (
                <span className="font-normal text-ink-500">· {current}</span>
              )}
            </span>
          )}
          {active && (
            <span className="flex items-center gap-1.5 text-[10.5px] text-ink-600">
              <span
                className={`glyph ${streaming ? 'glyph-ok marker-live' : 'glyph-idle'}`}
                aria-hidden="true"
              />
              {streaming ? 'Live' : 'Reconnecting'}
            </span>
          )}
          <span className="text-[10.5px] text-ink-600">
            {formatWhen(run.completed_at ?? run.started_at ?? run.created_at)}
          </span>
        </div>

        <ThinkingPanel
          timeline={timeline}
          planned={planned}
          steps={run.steps}
          status={run.status}
          startedAt={run.started_at}
          completedAt={run.completed_at}
          tokens={tokens}
        />

        {run.final_output !== null ? (
          <div className="mt-3">
            {(run.awaiting_approval || active) && (
              <p className="mb-1.5 text-[11px] font-medium text-ink-500">{outputLabel(run)}</p>
            )}
            <div className="max-w-[68ch] text-[14.5px] leading-[1.72]">
              <Markdown source={run.final_output} />
            </div>
            {canvasArtifact !== null && onOpenCanvas !== undefined && (
              <button
                type="button"
                onClick={() => onOpenCanvas(canvasArtifact)}
                className="group mt-4 flex w-full max-w-[440px] cursor-pointer items-center gap-3 rounded-card border border-hairline bg-surface px-3.5 py-2.5 text-left shadow-card transition-[border-color,background-color] duration-150 hover:border-hairline-strong hover:bg-surface-hover"
              >
                <span
                  aria-hidden="true"
                  className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-badge font-mono text-[10px] font-semibold uppercase text-ember-soft"
                >
                  {canvasArtifact.extension}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[12.5px] font-medium text-ink-200 group-hover:text-bone">
                    {canvasArtifact.title}
                  </span>
                  <span className="block text-[10.5px] text-ink-500">
                    Open {canvasArtifact.kind} in preview sidebar
                  </span>
                </span>
                <span
                  aria-hidden="true"
                  className="shrink-0 text-[12px] text-ink-600 transition-transform duration-150 group-hover:translate-x-0.5 group-hover:text-bone"
                >
                  →
                </span>
              </button>
            )}
          </div>
        ) : (
          active && (
            <p className="mt-3 text-[13px] leading-relaxed text-ink-500">
              Working through the plan. The draft will appear here as soon as the writer
              produces one.
            </p>
          )
        )}

        {isCurrent &&
          run.final_output !== null &&
          (run.status === 'completed' || run.status === 'completed_with_findings') &&
          isExportWorthy(run) && (
            <DocumentSuggestion
              artifacts={artifacts}
              generating={generatingArtifact}
              error={artifactError}
              onGenerate={onGenerateArtifact}
              onPreview={onPreviewArtifact}
            />
          )}

        {run.status === 'completed_with_findings' && run.findings.length > 0 && (
          <details className="group mt-5 rounded-card border border-ochre/20 bg-ochre/[0.045] open:bg-ochre/[0.06]">
            <summary className="cursor-pointer list-none px-4 py-3 [&::-webkit-details-marker]:hidden">
              <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] font-semibold text-ochre">
                <svg
                  viewBox="0 0 12 12"
                  className="size-2.5 text-ochre/60 transition-transform group-open:rotate-90"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.7"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <path d="m4 2.5 4 3.5-4 3.5" />
                </svg>
                <span className="glyph glyph-warn" aria-hidden="true" />
                Delivered with {run.findings.length} unresolved finding
                {run.findings.length === 1 ? '' : 's'}
                {highFindings > 0 && (
                  <span className="font-normal text-ochre/70">· {highFindings} high</span>
                )}
                {mediumFindings > 0 && (
                  <span className="font-normal text-ochre/70">· {mediumFindings} medium</span>
                )}
              </span>
            </summary>
            <div className="border-t border-ochre/15 px-4 pb-4 pt-3">
              <ul className="space-y-1.5 text-[12px] leading-relaxed text-ink-300">
                {run.findings.slice(0, 2).map((finding, index) => (
                  <li key={`${finding.kind}-${index}`} className="flex gap-2">
                    <span className="shrink-0 text-[10px] font-semibold uppercase tracking-[0.06em] text-ochre">
                      {finding.severity}
                    </span>
                    <span>{finding.detail}</span>
                  </li>
                ))}
              </ul>
              <button type="button" onClick={onOpenRecord} className="btn-quiet mt-2">
                Read the findings in the full record
              </button>
            </div>
          </details>
        )}

        {run.error_code !== null && (
          <div className="mt-5 rounded-card border border-rust/20 bg-rust/[0.06] p-4">
            <p className="flex items-center gap-2 text-[11px] font-semibold text-rust">
              <span className="glyph glyph-bad" aria-hidden="true" />
              Run failed · {run.error_code}
            </p>
            <p className="mt-1.5 text-[12px] leading-relaxed text-ink-300">{run.error_message}</p>
          </div>
        )}

        {isCurrent && run.awaiting_approval && (
          <div className="mt-5 rounded-card border border-ochre/25 bg-ochre/[0.06] p-4 sm:p-5">
            <div className="flex items-center gap-2">
              <span className="glyph glyph-warn" aria-hidden="true" />
              <p className="text-[11px] font-semibold text-ochre">Your decision is required</p>
            </div>
            <p className="mt-2 max-w-[62ch] text-[12.5px] leading-relaxed text-ink-300">
              The plan parked this run with its draft, sources and findings intact. Nothing is
              delivered until you decide.
            </p>

            <label
              htmlFor={`approval-note-${run.id}`}
              className="mt-4 block text-[11px] font-medium text-ink-400"
            >
              Note
            </label>
            <textarea
              id={`approval-note-${run.id}`}
              value={note}
              onChange={(event) => setNote(event.target.value)}
              rows={2}
              placeholder="Required to request a revision or reject: say what is wrong."
              className="field mt-1.5 resize-y"
            />

            <div className="mt-3 flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void decide('approve')}
                disabled={deciding}
                className="btn btn-primary"
              >
                {deciding ? 'Working…' : 'Approve and deliver'}
              </button>
              <button
                type="button"
                onClick={() => void decide('revise')}
                disabled={deciding || note.trim() === ''}
                title={note.trim() === '' ? 'Add a note saying what to change' : undefined}
                className="btn"
              >
                Request revision
              </button>
              <button
                type="button"
                onClick={() => void decide('reject')}
                disabled={deciding || note.trim() === ''}
                className="btn btn-danger"
              >
                Reject
              </button>
            </div>
          </div>
        )}

        {run.sources.length > 0 && (
          <details
            open
            className="group mt-6 rounded-card border border-hairline bg-surface-subtle open:bg-surface"
          >
            <summary className="cursor-pointer list-none px-4 py-3 text-[11.5px] font-medium text-ink-400 transition-colors hover:text-bone [&::-webkit-details-marker]:hidden">
              <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <svg
                  viewBox="0 0 12 12"
                  className="size-2.5 text-ink-600 transition-transform group-open:rotate-90"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.7"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <path d="m4 2.5 4 3.5-4 3.5" />
                </svg>
                Sources
                <span className="font-normal text-ink-600">{run.sources.length}</span>
                <span className="ml-auto hidden text-[10px] font-normal text-ink-600 sm:inline">
                  Select to preview
                </span>
              </span>
            </summary>
            <div className="border-t border-hairline px-2.5 py-2.5">
              <SourceList sources={run.sources} onPreview={onPreviewSource} />
            </div>
          </details>
        )}

        {run.warnings.length > 0 && (
          <details className="mt-3 rounded-card border border-ochre/15 bg-ochre/[0.035] px-4 py-2.5">
            <summary className="cursor-pointer text-[11.5px] font-medium text-ochre">
              {run.warnings.length} warning{run.warnings.length === 1 ? '' : 's'}
            </summary>
            <ul className="mt-2 space-y-1">
              {run.warnings.map((warning) => (
                <li key={warning} className="text-[12px] leading-relaxed text-ochre/90">
                  {warning}
                </li>
              ))}
            </ul>
          </details>
        )}

        <div className="mt-3 flex flex-wrap items-center gap-x-1 gap-y-1">
          {run.final_output !== null && (
            <button
              type="button"
              onClick={() => void copyAnswer()}
              aria-label="Copy answer"
              className="btn-quiet -ml-2 text-[11.5px]"
            >
              {copied ? 'Copied' : 'Copy'}
            </button>
          )}
          {active ? (
            <button
              type="button"
              onClick={onCancel}
              disabled={busy || cancelRequested}
              className="btn-quiet text-[11.5px]"
            >
              {cancelRequested ? 'Cancelling…' : 'Cancel run'}
            </button>
          ) : (
            isCurrent &&
            run.awaiting_approval !== true && (
              <button
                type="button"
                onClick={onRunAgain}
                disabled={busy}
                className="btn-quiet text-[11.5px]"
              >
                {busy ? 'Starting…' : 'Run again'}
              </button>
            )
          )}
          <button type="button" onClick={onOpenRecord} className="btn-quiet text-[11.5px]">
            Full record
          </button>
          {(lastReview !== undefined || run.fallback_used) && (
            <span className="ml-auto text-[10.5px] text-ink-600">
              {lastReview !== undefined && `review · ${lastReview.verdict}`}
              {run.fallback_used && <span className="text-ochre"> · fallback</span>}
            </span>
          )}
        </div>

        {followUps.length > 0 && onFollowUp !== undefined && (
          <div className="mt-4" aria-label="Follow-up suggestions">
            <p className="mb-2 text-[11px] font-medium text-ink-500">Follow up</p>
            <div className="flex flex-wrap gap-2">
              {followUps.map((suggestion) => (
                <button
                  key={suggestion.label}
                  type="button"
                  disabled={busy}
                  onClick={() => onFollowUp(suggestion.prompt, suggestion.mode)}
                  title={suggestion.prompt}
                  className="group inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-hairline bg-surface-subtle px-3 py-1.5 text-left text-[12px] text-ink-300 transition-[border-color,background-color,color] duration-150 hover:border-hairline-strong hover:bg-surface-hover hover:text-bone disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <span>{suggestion.label}</span>
                  <span
                    aria-hidden="true"
                    className="text-[11px] text-ink-600 transition-transform duration-150 group-hover:translate-x-0.5 group-hover:text-bone"
                  >
                    →
                  </span>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </article>
  )
}
