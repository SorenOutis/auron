import type { WorkflowSource } from '../../lib/api'
import {
  safeExternalUrl,
  sourceCharacters,
  sourceHost,
  sourcePreview,
  sourceTruncated,
} from '../../lib/sources'
import { formatWhen } from '../../lib/status'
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

function ExternalIcon() {
  return (
    <svg
      viewBox="0 0 16 16"
      className="size-3"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M6 3.5H3.5a1 1 0 0 0-1 1v8a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1V10" />
      <path d="M9 2.5h4.5V7M13.5 2.5 7 9" />
    </svg>
  )
}

/**
 * The reading end of a citation: what was retrieved, when, and where it came from. It is
 * a panel rather than a popover so the answer stays visible while a claim is checked.
 */
export function SourcePreview({
  source,
  onClose,
}: {
  source: WorkflowSource
  onClose: () => void
}) {
  const preview = sourcePreview(source)
  const characters = sourceCharacters(source)
  const truncated = sourceTruncated(source)
  const externalUrl = safeExternalUrl(source.url)

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-12 shrink-0 items-center justify-between border-b border-hairline px-4">
        <span className="text-[11px] font-medium text-ink-500">Source preview</span>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close source preview"
          className="flex size-9 items-center justify-center rounded-full text-ink-500 transition-colors hover:bg-white/[0.07] hover:text-bone sm:size-8"
        >
          <CloseIcon />
        </button>
      </div>

      <div className="chat-scroll min-h-0 flex-1 overflow-y-auto overscroll-contain px-5 py-5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="flex size-5 items-center justify-center rounded-[6px] bg-ember/10 font-mono text-[9.5px] text-ember-soft">
                {source.source_id}
              </span>
              <span className="truncate text-[10.5px] text-ink-600">{sourceHost(source)}</span>
            </div>

            <h2 className="mt-3 text-[17px] font-semibold leading-snug tracking-[-0.015em] text-bone">
              {source.title}
            </h2>
            <p className="mt-2 text-[10.5px] leading-relaxed text-ink-600">
              Retrieved {formatWhen(source.retrieved_at)}
              {characters !== null && ` · ${characters.toLocaleString()} characters read`}
              {truncated && ' · page truncated for context'}
            </p>

            <div className="mt-5 border-t border-hairline pt-4">
              <p className="text-[10.5px] font-medium text-ink-500">Retrieved excerpt</p>
              {preview !== null ? (
                <>
                  <blockquote className="mt-2 border-l-2 border-ember/35 pl-3 text-[12.5px] leading-[1.75] text-ink-300">
                    {preview}
                  </blockquote>
                  {characters !== null && characters > preview.length && (
                    <p className="mt-2 text-[10px] text-ink-600">
                      Excerpt shortened to the first {preview.length} characters.
                    </p>
                  )}
                </>
              ) : (
                <p className="mt-2 text-[12px] leading-relaxed text-ink-500">
                  This run stored the source reference but not an excerpt. Open the original
                  to read it.
                </p>
              )}
            </div>

            <dl className="mt-5 grid grid-cols-2 gap-3 border-t border-hairline pt-4">
              <div>
                <dt className="text-[9.5px] font-medium uppercase tracking-[0.07em] text-ink-600">
                  Read
                </dt>
                <dd className="mt-1 font-mono text-[11px] text-ink-400">
                  {characters === null ? '—' : `${characters.toLocaleString()} chars`}
                </dd>
              </div>
              <div>
                <dt className="text-[9.5px] font-medium uppercase tracking-[0.07em] text-ink-600">
                  Content hash
                </dt>
                <dd
                  className="mt-1 truncate font-mono text-[11px] text-ink-400"
                  title={source.content_hash}
                >
                  {source.content_hash.slice(0, 12)}…
                </dd>
              </div>
            </dl>
          </div>

          {externalUrl !== null && (
            <div className="shrink-0 border-t border-hairline p-4">
              <a
                href={externalUrl}
                target="_blank"
                rel="noreferrer"
                className="btn btn-primary w-full justify-center"
              >
                Open original
                <ExternalIcon />
              </a>
            </div>
          )}
    </div>
  )
}

/** On narrow screens the same preview arrives as a bottom sheet. */
export function SourcePreviewSheet({
  source,
  onClose,
}: {
  source: WorkflowSource | null
  onClose: () => void
}) {
  if (source === null) return null
  return (
    <PreviewSheet label="Source preview" onClose={onClose}>
      <SourcePreview source={source} onClose={onClose} />
    </PreviewSheet>
  )
}
