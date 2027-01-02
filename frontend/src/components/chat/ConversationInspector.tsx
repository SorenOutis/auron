import type { ProviderConfig, RunDetail, WorkflowRunSummary, WorkflowSource } from '../../lib/api'
import { estimateCostUsd, formatCostUsd } from '../../lib/costs'
import { sourceHost } from '../../lib/sources'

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

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-hairline bg-surface p-3">
      <dt className="text-[9.5px] font-semibold uppercase tracking-[0.07em] text-ink-600">
        {label}
      </dt>
      <dd className="mt-1 text-[15px] font-medium tabular-nums text-bone">{value}</dd>
    </div>
  )
}

function uniqueSources(details: RunDetail[]): WorkflowSource[] {
  const seen = new Set<string>()
  const sources: WorkflowSource[] = []
  for (const detail of details) {
    for (const source of detail.sources) {
      if (seen.has(source.url)) continue
      seen.add(source.url)
      sources.push(source)
    }
  }
  return sources
}

/**
 * The conversation's ledger, kept beside it rather than inside the answer.
 *
 * Turns and tokens answer "what has this cost", the source list answers "what did it
 * read", and both come from what the engine recorded. Nothing here is estimated.
 */
export function ConversationInspector({
  runs,
  details,
  provider,
  providersLoaded,
  onPreviewSource,
  onClose,
}: {
  runs: WorkflowRunSummary[]
  details: RunDetail[]
  provider: ProviderConfig | undefined
  providersLoaded: boolean
  onPreviewSource: (source: WorkflowSource) => void
  onClose: () => void
}) {
  // A live run's detail is fresher than its summary, so details win where both exist.
  const recorded = new Map<string, WorkflowRunSummary>(runs.map((run) => [run.id, run]))
  for (const detail of details) recorded.set(detail.id, detail)
  const tokensIn = [...recorded.values()].reduce((sum, run) => sum + run.tokens_in, 0)
  const tokensOut = [...recorded.values()].reduce((sum, run) => sum + run.tokens_out, 0)
  const estCost = estimateCostUsd(provider?.model_name, provider?.provider_type, tokensIn, tokensOut)
  const sources = uniqueSources(details)

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-12 shrink-0 items-center justify-between border-b border-hairline px-4">
        <h2 className="text-[11px] font-medium text-ink-500">Sources &amp; usage</h2>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close sources and usage"
          className="flex size-9 items-center justify-center rounded-lg text-ink-500 transition-colors hover:bg-surface-hover hover:text-bone sm:size-8"
        >
          <CloseIcon />
        </button>
      </div>

      <div className="chat-scroll min-h-0 flex-1 overflow-y-auto overscroll-contain px-5 py-5">
        <dl className="grid grid-cols-2 gap-2.5">
          <Stat label="Turns" value={String(runs.length)} />
          <Stat label="Sources" value={String(sources.length)} />
          <Stat label="Tokens in" value={tokensIn.toLocaleString()} />
          <Stat label="Tokens out" value={tokensOut.toLocaleString()} />
          <div className="col-span-2 rounded-lg border border-hairline bg-surface px-3 py-2.5 flex items-baseline justify-between">
            <dt className="text-[9.5px] font-semibold uppercase tracking-[0.07em] text-ink-600">
              Est. cost
            </dt>
            <dd className="text-[14px] font-medium tabular-nums text-bone">
              {formatCostUsd(estCost)}
            </dd>
          </div>
        </dl>

        <section className="mt-6">
          <h3 className="text-[9.5px] font-semibold uppercase tracking-[0.07em] text-ink-600">
            Model
          </h3>
          {provider !== undefined ? (
            <div className="mt-2">
              <p className="text-[12px] leading-snug text-ink-300">{provider.display_name}</p>
              <p className="mt-0.5 truncate font-mono text-[10.5px] text-ink-600">
                {provider.model_name}
              </p>
              {provider.last_test_ok === false && (
                <p className="mt-2 flex items-start gap-1.5 text-[10.5px] leading-relaxed text-ochre">
                  <span className="mt-1 glyph glyph-warn shrink-0" aria-hidden="true" />
                  <span>The last connection test failed.</span>
                </p>
              )}
            </div>
          ) : (
            <p className="mt-2 text-[11.5px] leading-relaxed text-ink-500">
              {tokensIn + tokensOut > 0
                ? 'Platform-managed model'
                : providersLoaded
                  ? 'No provider configured.'
                  : 'Checking the configured provider…'}
            </p>
          )}
        </section>

        <section className="mt-6">
          <div className="flex items-baseline justify-between gap-3">
            <h3 className="text-[9.5px] font-semibold uppercase tracking-[0.07em] text-ink-600">
              Retrieved sources
            </h3>
            {sources.length > 0 && (
              <span className="font-mono text-[10px] tabular-nums text-ink-600">
                {sources.length}
              </span>
            )}
          </div>
          {sources.length === 0 ? (
            <p className="mt-2 text-[11.5px] leading-relaxed text-ink-500">
              No sources retrieved yet. They appear here as research reads them.
            </p>
          ) : (
            <ul className="-mx-2 mt-2">
              {sources.map((source) => (
                <li key={source.url}>
                  <button
                    type="button"
                    onClick={() => onPreviewSource(source)}
                    className="group flex w-full cursor-pointer items-start gap-2.5 rounded-lg px-2 py-2 text-left transition-colors hover:bg-surface-hover"
                  >
                    <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-[6px] bg-ember/10 font-mono text-[9.5px] text-ember-soft">
                      {source.source_id}
                    </span>
                    <span className="min-w-0">
                      <span className="block truncate text-[11.5px] leading-snug text-ink-300 group-hover:text-bone">
                        {source.title}
                      </span>
                      <span className="mt-0.5 block truncate text-[10px] text-ink-600">
                        {sourceHost(source)}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <p className="mt-6 border-t border-hairline pt-3 text-[10px] leading-relaxed text-ink-600">
          These are the numbers the engine recorded for this conversation. Nothing is
          estimated.
        </p>
      </div>
    </div>
  )
}
