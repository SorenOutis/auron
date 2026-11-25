import { ARTIFACT_FORMATS, artifactFormat, formatFileSize } from '../../lib/artifacts'
import type { Artifact, ArtifactFormat } from '../../lib/artifacts'
import { ArtifactIcon } from './ArtifactIcon'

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

function PanelIcon() {
  return (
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
      <path d="M9.5 2.75v10.5" />
    </svg>
  )
}

/**
 * The hand-off between reading and keeping. Auron answers in the conversation; this is
 * where the reader asks for the same work as a file they can send, present, or open in
 * Office. Files are generated on demand from the run record, never pre-rendered.
 */
export function DocumentSuggestion({
  artifacts,
  generating,
  error,
  onGenerate,
  onPreview,
}: {
  artifacts: Artifact[]
  generating: ArtifactFormat | null
  error: string | null
  onGenerate: (format: ArtifactFormat) => void
  onPreview: (artifact: Artifact) => void
}) {
  const generated = new Set(artifacts.map((artifact) => artifact.format))
  const remaining = ARTIFACT_FORMATS.filter((item) => !generated.has(item.format))

  return (
    <section
      className="mt-5 rounded-card border border-hairline bg-white/[0.022] p-4"
      aria-label="Create a document"
    >
      <div className="flex items-start gap-3">
        <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-[10px] border border-ember/20 bg-ember/[0.07] text-ember-soft">
          <svg
            viewBox="0 0 20 20"
            className="size-4"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M5 2.75h6.5l3.5 3.5v11H5V2.75Z" />
            <path d="M11.5 2.75v3.5H15M10 9.5v5M7.5 12h5" />
          </svg>
        </span>

        <div className="min-w-0 flex-1">
          <p className="text-[12.5px] font-semibold text-bone">
            {artifacts.length === 0 ? 'Take this answer with you?' : 'Documents from this run'}
          </p>
          <p className="mt-1 max-w-[52ch] text-[11.5px] leading-relaxed text-ink-500">
            {artifacts.length === 0
              ? 'Create a formatted document, presentation, or spreadsheet from this run.'
              : 'Open a file to preview it, or download it to keep.'}
          </p>

          {artifacts.length > 0 && (
            <ul className="mt-3 flex flex-col gap-1.5">
              {artifacts.map((artifact) => {
                const info = artifactFormat(artifact.format)
                return (
                  <li
                    key={artifact.format}
                    className="flex items-center gap-2 rounded-xl border border-hairline bg-white/[0.025] p-1.5 pl-2 transition-colors hover:border-hairline-strong hover:bg-white/[0.045]"
                  >
                    <button
                      type="button"
                      onClick={() => onPreview(artifact)}
                      aria-label={`Preview ${info.label} document`}
                      className="group flex min-w-0 flex-1 items-center gap-2.5 text-left"
                    >
                      <span className="flex size-7 shrink-0 items-center justify-center rounded-[8px] bg-ember/10 text-ember-soft">
                        <ArtifactIcon format={artifact.format} />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[11.5px] font-medium text-ink-200 group-hover:text-bone">
                          {artifact.title}
                        </span>
                        <span className="mt-0.5 block text-[9.5px] text-ink-600">
                          {info.label} · {info.extension} · {formatFileSize(artifact.size)} · Preview
                        </span>
                      </span>
                      <PanelIcon />
                    </button>
                    <a
                      href={artifact.url}
                      download={artifact.filename}
                      aria-label={`Download ${artifact.filename}`}
                      className="flex size-8 shrink-0 items-center justify-center rounded-full text-ink-500 transition-colors hover:bg-white/[0.07] hover:text-bone"
                    >
                      <DownloadIcon />
                    </a>
                  </li>
                )
              })}
            </ul>
          )}

          {remaining.length > 0 && (
            <div className="mt-3">
              {artifacts.length > 0 && (
                <p className="mb-1.5 text-[10px] font-medium text-ink-600">Create another</p>
              )}
              <div className="flex flex-wrap gap-1.5" aria-busy={generating !== null}>
                {remaining.map((item) => (
                  <button
                    key={item.format}
                    type="button"
                    onClick={() => onGenerate(item.format)}
                    disabled={generating !== null}
                    className="inline-flex h-8 items-center gap-1.5 rounded-full border border-hairline bg-white/[0.035] px-2.5 text-[11px] font-medium text-ink-300 transition-colors hover:border-hairline-strong hover:bg-white/[0.07] hover:text-bone disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    <ArtifactIcon format={item.format} className="size-3" />
                    {generating === item.format ? 'Creating…' : item.label}
                  </button>
                ))}
              </div>
            </div>
          )}

          {remaining.length === 0 && generating === null && (
            <p className="mt-2 text-[10px] text-ink-600">All formats are ready above.</p>
          )}

          {error !== null && (
            <p className="mt-2 text-[10.5px] leading-relaxed text-rust" role="alert">
              {error}
            </p>
          )}
        </div>
      </div>
    </section>
  )
}
