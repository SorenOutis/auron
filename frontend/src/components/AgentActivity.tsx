import type { Status, TimelineChild, TimelineItem } from '../lib/timeline'

function Marker({ status }: { status: Status }) {
  if (status === 'idle') {
    return (
      <span
        className="absolute -left-[4px] top-[6px] size-[7px] rounded-full border border-ink-600 bg-ink-950"
        aria-hidden="true"
      />
    )
  }
  const fill =
    status === 'running'
      ? 'bg-ember marker-live'
      : status === 'failed'
        ? 'bg-rust'
        : status === 'waiting'
          ? 'bg-ochre'
          : 'bg-moss'
  return (
    <span
      className={`absolute -left-[4px] top-[6px] size-[7px] rounded-full transition-colors duration-300 ${fill}`}
      aria-hidden="true"
    />
  )
}

const STATUS_WORDS: Record<Status, string> = {
  done: 'done',
  running: 'running',
  failed: 'failed',
  waiting: 'waiting',
  idle: 'not started',
}

function domainOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}

function Child({ child }: { child: TimelineChild }) {
  if (child.kind === 'plan') {
    return (
      <div className="mt-2 flex flex-wrap gap-1.5">
        {child.nodes.map((node) => (
          <span key={node} className="tag">
            {node.replace(/_/g, ' ')}
          </span>
        ))}
      </div>
    )
  }

  if (child.kind === 'search') {
    return (
      <div className="evidence mt-2 flex flex-wrap items-baseline gap-x-3 gap-y-1 px-3 py-2">
        <span className="label-micro">query</span>
        <span className="min-w-0 flex-1 break-words font-mono text-[11px] text-ink-300">
          {child.query}
        </span>
        <span className="font-mono text-[10px] text-ink-600">
          {child.results} result{child.results === 1 ? '' : 's'}
        </span>
      </div>
    )
  }

  if (child.kind === 'sources') {
    return (
      <div className="evidence mt-2">
        <div className="flex items-baseline justify-between border-b border-hairline px-3 py-2">
          <span className="label-micro">sources · {child.sources.length} retrieved</span>
        </div>
        <ol>
          {child.sources.map((source) => (
            <li
              key={source.source_id}
              className="flex items-baseline gap-3 border-b border-hairline px-3 py-1.5 last:border-b-0"
            >
              <span className="w-6 shrink-0 font-mono text-[10px] text-ink-500">
                {source.source_id}
              </span>
              <a
                href={source.url}
                target="_blank"
                rel="noreferrer"
                className="min-w-0 flex-1 truncate text-[12px] text-ink-300 underline-offset-4 hover:text-bone hover:underline"
              >
                {source.title}
              </a>
              {/* Dropped below sm rather than allowed to squeeze the title to nothing. */}
              <span className="hidden shrink-0 font-mono text-[10px] text-ink-600 sm:inline">
                {domainOf(source.url)}
              </span>
            </li>
          ))}
        </ol>
      </div>
    )
  }

  if (child.kind === 'count') {
    return (
      <p className="mt-1.5 flex flex-wrap items-baseline gap-x-2 font-mono text-[11px] text-ink-400">
        <span className="text-ink-300">{child.label}</span>
        {child.meta !== null && <span className="text-ink-600">· {child.meta}</span>}
      </p>
    )
  }

  if (child.kind === 'verdict') {
    return (
      <p className="mt-1.5 font-mono text-[11px] text-ink-400">
        verdict <span className="text-ink-200">{child.verdict}</span>
        {child.notes > 0 && (
          <span className="text-ink-600">
            {' '}
            · {child.notes} note{child.notes === 1 ? '' : 's'}
          </span>
        )}
      </p>
    )
  }

  const tone =
    child.tone === 'error' ? 'text-rust' : child.tone === 'warn' ? 'text-ochre' : 'text-ink-500'
  return (
    <p className={`mt-1.5 max-w-[62ch] text-[12px] leading-relaxed ${tone}`}>
      {child.text}
    </p>
  )
}

/**
 * The run, told as it happened: one continuous rail, newest at the bottom, each node
 * carrying the evidence it produced.
 */
export function AgentActivity({
  items,
  live,
  heading = true,
}: {
  items: TimelineItem[]
  live: boolean
  /** False when the caller already supplies the section label, as the chat turn does. */
  heading?: boolean
}) {
  if (items.length === 0) return null

  return (
    <section aria-labelledby={heading ? 'activity-heading' : undefined}>
      {heading && (
        <div className="flex items-baseline justify-between">
          <h2 id="activity-heading" className="label-micro">
            {live ? 'Activity' : 'Recorded activity'}
          </h2>
          <span className="font-mono text-[10px] text-ink-600">
            {items.length} step{items.length === 1 ? '' : 's'}
          </span>
        </div>
      )}

      <ol className={heading ? 'mt-3' : undefined}>
        {items.map((item) => (
          <li key={item.key} className="rail pb-5 last:pb-0">
            <Marker status={item.status} />
            <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
              <h3
                className={`text-[13px] ${
                  item.status === 'idle' ? 'text-ink-500' : 'text-bone'
                }`}
              >
                {item.title}
              </h3>
              <span className="font-mono text-[10px] text-ink-600">
                {/* Status is a word, not a colour: the marker alone would not survive a
                    monochrome screen or a reader who cannot tell moss from rust. */}
                {STATUS_WORDS[item.status]}
                {item.at !== null && <span className="hidden sm:inline"> · {item.at}</span>}
              </span>
            </div>
            <p className="mt-0.5 break-words font-mono text-[10px] text-ink-600">
              {item.subject}
              {item.detail !== null && ` · ${item.detail}`}
            </p>
            {item.children.map((child, index) => (
              <Child key={`${item.key}:${child.kind}:${index}`} child={child} />
            ))}
          </li>
        ))}
      </ol>
    </section>
  )
}
