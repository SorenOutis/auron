import { useState } from 'react'

import type { RunDetail, WorkflowDetail } from '../../lib/api'
import { artifactFormat, deckSlides, formatFileSize } from '../../lib/artifacts'
import type { Artifact } from '../../lib/artifacts'
import { Markdown } from '../Markdown'
import { PreviewSheet } from '../PreviewSheet'
import { ArtifactIcon } from './ArtifactIcon'

function CloseIcon() {
  return (
    <svg
      viewBox="0 0 16 16"
      className="size-3.5"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      aria-hidden="true"
    >
      <path d="m4 4 8 8M12 4l-8 8" />
    </svg>
  )
}

function DownloadIcon() {
  return (
    <svg
      viewBox="0 0 16 16"
      className="size-3.5"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M8 2.5v7M5.25 6.75 8 9.5l2.75-2.75M3 12.5h10" />
    </svg>
  )
}

function DocumentPreview({
  workflow,
  run,
}: {
  workflow: WorkflowDetail
  run: RunDetail
}) {
  return (
    <div className="chat-scroll min-h-0 flex-1 overflow-y-auto overscroll-contain bg-paper-backdrop p-3">
      <article className="document-paper mx-auto bg-[#fbf8f2] px-5 py-6 shadow-float">
        <p className="text-[8.5px] font-semibold uppercase tracking-[0.12em] text-[#a8492f]">
          Auron · run {run.run_number}
        </p>
        <h1 className="mt-3 text-[20px] font-semibold leading-tight tracking-[-0.02em] text-[#1d1b18]">
          {workflow.title}
        </h1>
        <p className="mt-2 border-l-2 border-[#c45738]/40 pl-3 text-[11px] leading-relaxed text-[#6b655c]">
          {workflow.objective}
        </p>
        <p className="mt-4 border-y border-[#e1dbd1] py-2 font-mono text-[8.5px] text-[#8a8277]">
          {run.status.replace(/_/g, ' ')} · {run.steps.length} steps · {run.sources.length} sources
        </p>
        <div className="mt-5 text-[12px] leading-[1.72]">
          <Markdown source={run.final_output ?? ''} />
        </div>
        {run.sources.length > 0 && (
          <>
            <h2 className="mt-6 border-t border-[#e1dbd1] pt-4 text-[14px] font-semibold text-[#1d1b18]">
              Sources
            </h2>
            <ol className="mt-2 space-y-1.5">
              {run.sources.map((source) => (
                <li key={source.source_id} className="text-[9.5px] leading-relaxed text-[#6b655c]">
                  <span className="font-mono text-[#a8492f]">{source.source_id}</span>{' '}
                  {source.title} — {source.url}
                </li>
              ))}
            </ol>
          </>
        )}
      </article>
    </div>
  )
}

const SHEETS = ['Run', 'Deliverable', 'Steps', 'Sources', 'Findings'] as const
type Sheet = (typeof SHEETS)[number]

function SpreadsheetPreview({ workflow, run }: { workflow: WorkflowDetail; run: RunDetail }) {
  const [sheet, setSheet] = useState<Sheet>('Run')
  const deliverable = (run.final_output ?? '')
    .split(/\n\n+/)
    .map((block) => block.trim())
    .filter(Boolean)

  const tables: Record<Sheet, { headers: string[]; rows: string[][] }> = {
    Run: {
      headers: ['Field', 'Value'],
      rows: [
        ['Workflow', workflow.title],
        ['Objective', workflow.objective],
        ['Status', run.status],
        ['Run number', String(run.run_number)],
        ['Tokens in', String(run.tokens_in)],
        ['Tokens out', String(run.tokens_out)],
        ['Steps recorded', String(run.steps.length)],
        ['Sources retrieved', String(run.sources.length)],
        ['Findings', String(run.findings.length)],
      ],
    },
    Deliverable: {
      headers: ['Block', 'Text'],
      rows: deliverable.slice(0, 14).map((block, index) => [String(index + 1), block]),
    },
    Steps: {
      headers: ['Step', 'Status', 'Tokens out', 'Latency'],
      rows: run.steps.map((step) => [
        step.step_key,
        step.status,
        String(step.tokens_out),
        `${step.latency_ms} ms`,
      ]),
    },
    Sources: {
      headers: ['Label', 'Title', 'URL'],
      rows: run.sources.map((source) => [source.source_id, source.title, source.url]),
    },
    Findings: {
      headers: ['Severity', 'Kind', 'Finding'],
      rows: run.findings.map((finding) => [finding.severity, finding.kind, finding.detail]),
    },
  }
  const table = tables[sheet]

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-paper-backdrop p-3">
      <div className="flex shrink-0 items-end gap-0.5 overflow-x-auto rounded-t-md bg-[#e9e3d9] px-1.5 pt-1">
        {SHEETS.map((item) => (
          <button
            key={item}
            type="button"
            onClick={() => setSheet(item)}
            className={`shrink-0 rounded-t-[5px] px-2.5 py-1.5 text-[8.5px] font-medium transition-colors ${
              sheet === item
                ? 'bg-[#fbf8f2] text-[#1d1b18]'
                : 'text-[#6b655c] hover:bg-white/40'
            }`}
          >
            {item}
          </button>
        ))}
      </div>
      <div className="chat-scroll min-h-0 flex-1 overflow-auto overscroll-contain bg-[#fbf8f2] shadow-float">
        <table className="w-full border-collapse text-left text-[8.5px]">
          <thead>
            <tr>
              {table.headers.map((header) => (
                <th
                  key={header}
                  className="sticky top-0 border-b border-r border-[#ddd6ca] bg-[#f3eee5] px-2 py-1.5 font-mono font-medium text-[#6b655c] last:border-r-0"
                >
                  {header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row, index) => (
              <tr key={index} className="odd:bg-[#f8f4ed]">
                {row.map((cell, cellIndex) => (
                  <td
                    key={cellIndex}
                    className="border-b border-r border-[#e8e2d8] px-2 py-1.5 align-top text-[#3a352f] last:border-r-0"
                  >
                    <span className="line-clamp-3 break-words">{cell}</span>
                  </td>
                ))}
              </tr>
            ))}
            {table.rows.length === 0 && (
              <tr>
                <td
                  colSpan={table.headers.length}
                  className="px-2 py-6 text-center text-[9px] text-[#8a8277]"
                >
                  This sheet is empty.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <p className="mt-2 shrink-0 text-[9px] text-ink-600">
        Previewing the {sheet.toLowerCase()} sheet.
      </p>
    </div>
  )
}

function DeckPreview({ workflow, run }: { workflow: WorkflowDetail; run: RunDetail }) {
  const slides = deckSlides(workflow.title, workflow.objective, run.final_output ?? '', {
    warnings: run.warnings,
    sources: run.sources,
    findings: run.findings,
  })

  return (
    <div className="chat-scroll min-h-0 flex-1 space-y-3 overflow-y-auto overscroll-contain bg-[#2a2825] p-3">
      {slides.map((slide, index) => (
        <div key={`${slide.title}-${index}`} className="overflow-hidden rounded-md shadow-float">
          <div
            className={`flex aspect-[16/9] flex-col overflow-hidden p-3 ${
              slide.cover ? 'bg-[#1d1b18]' : 'bg-[#fbf8f2]'
            }`}
          >
            <div className="flex items-center justify-between">
              <span
                className={`text-[6.5px] font-semibold uppercase tracking-[0.12em] ${
                  slide.cover ? 'text-[#e8724c]' : 'text-[#a8492f]'
                }`}
              >
                Auron · {index + 1}
              </span>
              <span
                className={`text-[6.5px] ${slide.cover ? 'text-[#8f877c]' : 'text-[#a39a8d]'}`}
              >
                {slide.cover ? 'Title' : 'Slide'}
              </span>
            </div>
            <h3
              className={`mt-2 line-clamp-3 text-[12px] font-semibold leading-tight tracking-[-0.01em] ${
                slide.cover ? 'text-[#f7f4ef]' : 'text-[#1d1b18]'
              }`}
            >
              {slide.title}
            </h3>
            <ul
              className={`mt-2 space-y-1 text-[8.5px] leading-snug ${
                slide.cover ? 'text-[#b9b1a5]' : 'text-[#4b453d]'
              }`}
            >
              {slide.lines.slice(0, 4).map((line, lineIndex) => (
                <li key={lineIndex} className="line-clamp-2 flex gap-1.5">
                  <span className={slide.cover ? 'text-[#e8724c]' : 'text-[#a8492f]'}>·</span>
                  <span>{line}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      ))}
    </div>
  )
}

export function ArtifactPreview({
  artifact,
  workflow,
  run,
  onClose,
}: {
  artifact: Artifact
  workflow: WorkflowDetail
  run: RunDetail
  onClose: () => void
}) {
  const info = artifactFormat(artifact.format)

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-12 shrink-0 items-center justify-between border-b border-hairline px-4">
        <span className="text-[11px] font-medium text-ink-500">Document preview</span>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close document preview"
          className="flex size-9 items-center justify-center rounded-full text-ink-500 transition-colors hover:bg-white/[0.07] hover:text-bone sm:size-8"
        >
          <CloseIcon />
        </button>
      </div>

      <div className="flex shrink-0 items-center gap-2 border-b border-hairline px-4 py-2.5">
        <span className="flex size-5 items-center justify-center rounded-[6px] bg-ember/10 text-ember-soft">
          <ArtifactIcon format={artifact.format} className="size-3" />
        </span>
        <span className="truncate text-[10.5px] font-medium text-ink-300">{artifact.filename}</span>
        <span className="ml-auto shrink-0 text-[9.5px] text-ink-600">
          {formatFileSize(artifact.size)}
        </span>
      </div>

      {artifact.format === 'pdf' ? (
        <div className="min-h-0 flex-1 bg-paper-backdrop p-2.5">
          <iframe
            src={artifact.url}
            title={artifact.filename}
            className="h-full w-full rounded-lg border border-hairline bg-white shadow-card"
          />
        </div>
      ) : artifact.format === 'xlsx' ? (
        <SpreadsheetPreview workflow={workflow} run={run} />
      ) : artifact.format === 'pptx' ? (
        <DeckPreview workflow={workflow} run={run} />
      ) : (
        <DocumentPreview workflow={workflow} run={run} />
      )}

      <div className="shrink-0 border-t border-hairline p-4">
        <div className="flex items-center gap-2">
          <a
            href={artifact.url}
            download={artifact.filename}
            className="btn btn-primary flex-1 justify-center"
          >
            Download {info.label}
            <DownloadIcon />
          </a>
          {artifact.format === 'pdf' && (
            <a
              href={artifact.url}
              target="_blank"
              rel="noopener noreferrer"
              className="btn shrink-0"
            >
              Open
            </a>
          )}
        </div>
        <p className="mt-2 text-center text-[9.5px] text-ink-600">
          {info.noun} · {info.extension} · generated from this run
        </p>
      </div>
    </div>
  )
}

export function ArtifactPreviewSheet({
  artifact,
  workflow,
  run,
  onClose,
}: {
  artifact: Artifact | null
  workflow: WorkflowDetail
  run: RunDetail
  onClose: () => void
}) {
  if (artifact === null) return null
  return (
    <PreviewSheet label="Document preview" onClose={onClose}>
      <ArtifactPreview artifact={artifact} workflow={workflow} run={run} onClose={onClose} />
    </PreviewSheet>
  )
}
