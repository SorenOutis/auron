import type { WorkflowSource } from '../../lib/api'
import { sourceHost, sourcePreview } from '../../lib/sources'

function PanelIcon() {
  return (
    <svg
      viewBox="0 0 16 16"
      className="size-3.5 shrink-0 text-ink-600 transition-colors group-hover/source:text-ember-soft"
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
 * The evidence behind an answer. Each row opens the retrieved excerpt in the preview
 * panel rather than navigating away, so reading a claim and checking its source stay in
 * the same place.
 */
export function SourceList({
  sources,
  onPreview,
}: {
  sources: WorkflowSource[]
  onPreview: (source: WorkflowSource) => void
}) {
  return (
    <ol className="flex flex-col gap-1.5">
      {sources.map((source) => {
        const preview = sourcePreview(source)
        return (
          <li key={source.source_id}>
            <button
              type="button"
              onClick={() => onPreview(source)}
              aria-label={`Preview ${source.source_id}: ${source.title}`}
              className="group/source flex w-full items-start gap-2.5 rounded-xl border border-hairline bg-surface-subtle px-2.5 py-2 text-left transition-colors duration-150 hover:border-hairline-strong hover:bg-surface-hover"
            >
              <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-[6px] bg-ember/10 font-mono text-[9.5px] text-ember-soft">
                {source.source_id}
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex items-baseline gap-2">
                  <span className="min-w-0 flex-1 truncate text-[12px] text-ink-300 group-hover/source:text-bone">
                    {source.title}
                  </span>
                  <span className="hidden shrink-0 text-[10px] text-ink-600 sm:inline">
                    {sourceHost(source)}
                  </span>
                </span>
                <span className="mt-0.5 line-clamp-1 text-[10.5px] leading-relaxed text-ink-600">
                  {preview ?? 'No excerpt stored for this source'}
                </span>
              </span>
              <span className="mt-0.5">
                <PanelIcon />
              </span>
            </button>
          </li>
        )
      })}
    </ol>
  )
}
