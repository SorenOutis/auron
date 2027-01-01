import { useEffect, useState } from 'react'

import type { ChatArtifact } from '../../lib/chatArtifacts'
import { Markdown } from '../Markdown'
import { PreviewSheet } from '../PreviewSheet'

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

function previewMarkdownFor(artifact: ChatArtifact, content: string): string {
  if (artifact.kind === 'code') {
    return `\`\`\`${artifact.language || ''}\n${content}\n\`\`\``
  }
  if (artifact.kind === 'csv') {
    return `\`\`\`csv\n${content}\n\`\`\``
  }
  return content
}

/**
 * Right-hand Canvas preview pane (inspired by Claude Artifacts & LSI Chats canvas).
 * Supports rendered Preview, editable Raw source, 1-click Copy, and Download.
 */
export function CanvasPreview({
  artifact,
  onClose,
}: {
  artifact: ChatArtifact
  onClose: () => void
}) {
  const [tab, setTab] = useState<'preview' | 'raw'>('preview')
  const [draft, setDraft] = useState(artifact.content)
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    setDraft(artifact.content)
    setTab('preview')
  }, [artifact.id, artifact.title, artifact.content])

  const copy = async () => {
    try {
      await navigator.clipboard?.writeText(draft)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1600)
    } catch {
      // Clipboard may be unavailable in restricted contexts.
    }
  }

  const download = () => {
    const mime =
      artifact.extension === 'csv'
        ? 'text/csv;charset=utf-8;'
        : artifact.extension === 'md'
          ? 'text/markdown;charset=utf-8;'
          : 'text/plain;charset=utf-8;'
    const blob = new Blob([draft], { type: mime })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    const slug =
      artifact.title
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/^-|-$/g, '') || 'artifact'
    link.download = `${slug}.${artifact.extension}`
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
  }

  return (
    <div data-testid="canvas-preview" className="flex h-full min-h-0 flex-col">
      <div className="flex h-12 shrink-0 items-center justify-between gap-2 border-b border-hairline px-4">
        <div className="min-w-0">
          <h2 className="truncate text-[12px] font-semibold text-bone">{artifact.title}</h2>
          <p className="font-mono text-[9.5px] uppercase tracking-[0.06em] text-ink-500">
            {artifact.kind}
            {artifact.language && artifact.language !== artifact.kind
              ? ` · ${artifact.language}`
              : ''}
          </p>
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          <div role="tablist" aria-label="Canvas view" className="segmented">
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'preview'}
              onClick={() => setTab('preview')}
              className={`segmented-item px-2 py-0.5 text-[11px] ${
                tab === 'preview' ? 'segmented-item-active' : ''
              }`}
            >
              Preview
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'raw'}
              onClick={() => setTab('raw')}
              className={`segmented-item px-2 py-0.5 text-[11px] ${
                tab === 'raw' ? 'segmented-item-active' : ''
              }`}
            >
              Raw
            </button>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close preview"
            className="flex size-8 cursor-pointer items-center justify-center rounded-lg text-ink-500 transition-colors hover:bg-surface-hover hover:text-bone"
          >
            <CloseIcon />
          </button>
        </div>
      </div>

      <div className="chat-scroll min-h-0 flex-1 overflow-y-auto overscroll-contain p-4">
        {tab === 'preview' ? (
          <div className="text-[13.5px] leading-[1.68]">
            <Markdown source={previewMarkdownFor(artifact, draft)} />
          </div>
        ) : (
          <div className="flex h-full min-h-[260px] flex-col">
            <label htmlFor="canvas-raw-editor" className="sr-only">
              Edit raw artifact content
            </label>
            <textarea
              id="canvas-raw-editor"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              spellCheck={false}
              className="field chat-scroll min-h-[320px] flex-1 resize-none font-mono text-[12px] leading-[1.6]"
            />
          </div>
        )}
      </div>

      <div className="flex shrink-0 items-center justify-between gap-2 border-t border-hairline px-4 py-2.5">
        <span className="font-mono text-[10.5px] tabular-nums text-ink-600">
          .{artifact.extension} · {draft.length.toLocaleString()} chars
        </span>
        <div className="flex items-center gap-1.5">
          <button type="button" onClick={() => void copy()} className="btn h-8 px-3 text-[11.5px]">
            {copied ? 'Copied' : 'Copy'}
          </button>
          <button
            type="button"
            onClick={download}
            className="btn btn-primary h-8 px-3 text-[11.5px]"
          >
            <DownloadIcon />
            Download
          </button>
        </div>
      </div>
    </div>
  )
}

export function CanvasPreviewSheet({
  artifact,
  onClose,
}: {
  artifact: ChatArtifact
  onClose: () => void
}) {
  return (
    <PreviewSheet label={`Preview ${artifact.title}`} onClose={onClose}>
      <CanvasPreview artifact={artifact} onClose={onClose} />
    </PreviewSheet>
  )
}
