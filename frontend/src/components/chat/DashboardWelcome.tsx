import { AuronMark } from '../AuronMark'
import type { ProviderConfig, RunMode } from '../../lib/api'

type SuggestionKind = 'research' | 'draft' | 'verify' | 'compare'

const SUGGESTIONS: {
  kind: SuggestionKind
  title: string
  prompt: string
  mode: RunMode
  skillSlug?: string
}[] = [
  {
    kind: 'research',
    title: 'Explain a question',
    prompt:
      "Explain nitrate levels in Riverdale's water supply and what drives them. Cite the sources you use.",
    mode: 'research',
    skillSlug: 'executive-briefing',
  },
  {
    kind: 'draft',
    title: 'Write a briefing',
    prompt:
      'Draft a one-page briefing on how small teams should evaluate an AI model before adopting it.',
    mode: 'research',
    skillSlug: 'executive-briefing',
  },
  {
    kind: 'verify',
    title: 'Check a claim',
    prompt:
      'Find sources that support or contradict the claim that remote work raises productivity for software teams.',
    mode: 'deep',
    skillSlug: 'claim-verification',
  },
  {
    kind: 'compare',
    title: 'Compare options',
    prompt:
      'Compare Postgres and SQLite for a small multi-tenant SaaS, and recommend one with evidence.',
    mode: 'research',
    skillSlug: 'tech-comparison',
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

export function Welcome({
  provider,
  providersLoaded,
  onPick,
  onManageProviders,
}: {
  provider: ProviderConfig | undefined
  providersLoaded: boolean
  onPick: (prompt: string, mode?: RunMode, skillSlug?: string) => void
  onManageProviders: () => void
}) {
  const providerFailed = provider !== undefined && provider.last_test_ok === false

  return (
    <div className="py-8 sm:py-12">
      <div className="flex flex-col items-start gap-3">
        <AuronMark size="md" />
        <div>
          <h1 className="text-[28px] font-semibold leading-tight tracking-[-0.03em] text-bone sm:text-[32px]">
            What should we work through?
          </h1>
          <p className="mt-1.5 text-[14px] text-ink-500">
            Ask anything, or pick a structured research task below.
          </p>
        </div>

        {provider !== undefined && !providerFailed && (
          <button
            type="button"
            onClick={onManageProviders}
            className="mt-1 inline-flex max-w-full cursor-pointer items-center gap-2 rounded-full border border-hairline bg-surface px-3 py-1 text-[11.5px] text-ink-500 shadow-card transition-[border-color,color] duration-150 hover:border-hairline-strong hover:text-bone"
          >
            <span className="glyph glyph-ok" aria-hidden="true" />
            <span className="font-medium text-ink-200">{provider.display_name}</span>
            <span className="truncate font-mono text-[10.5px] text-ink-600">
              {provider.model_name}
            </span>
          </button>
        )}

        {providerFailed && (
          <div className="flex w-full flex-wrap items-center justify-between gap-3 rounded-card border border-ochre/25 bg-ochre/[0.06] px-3.5 py-2.5">
            <span className="flex min-w-0 items-center gap-2 text-[12px] text-ink-300">
              <span className="glyph glyph-warn" aria-hidden="true" />
              <span className="truncate">
                Last connection test for {provider.display_name} failed.
              </span>
            </span>
            <button type="button" onClick={onManageProviders} className="btn shrink-0">
              Check provider
            </button>
          </div>
        )}

        {providersLoaded && provider === undefined && (
          <div className="flex w-full flex-wrap items-center justify-between gap-3 rounded-card border border-ochre/25 bg-ochre/[0.06] px-3.5 py-2.5">
            <span className="flex min-w-0 items-center gap-2 text-[12px] text-ink-300">
              <span className="glyph glyph-warn" aria-hidden="true" />
              <span>No provider is configured yet.</span>
            </span>
            <button type="button" onClick={onManageProviders} className="btn shrink-0">
              Add provider
            </button>
          </div>
        )}
      </div>

      <div className="mt-7 grid min-w-0 gap-2.5 sm:grid-cols-2">
        {SUGGESTIONS.map((suggestion) => (
          <button
            key={suggestion.title}
            type="button"
            onClick={() => onPick(suggestion.prompt, suggestion.mode, suggestion.skillSlug)}
            className="group flex w-full min-w-0 cursor-pointer items-start gap-3 overflow-hidden rounded-card border border-hairline bg-surface px-4 py-3.5 text-left shadow-card transition-[border-color,background-color,transform,box-shadow] duration-150 hover:-translate-y-px hover:border-hairline-strong hover:bg-surface-hover"
          >
            <span className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-lg bg-badge text-ember-soft transition-colors group-hover:bg-ember-tint">
              <SuggestionIcon kind={suggestion.kind} />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[13px] font-medium text-ink-200 group-hover:text-bone">
                {suggestion.title}
              </span>
              <span className="mt-0.5 block truncate text-[11.5px] text-ink-500">
                {suggestion.prompt}
              </span>
            </span>
            <span
              aria-hidden="true"
              className="mt-1 text-[12px] text-ink-600 transition-transform duration-150 group-hover:translate-x-0.5 group-hover:text-bone"
            >
              →
            </span>
          </button>
        ))}
      </div>
    </div>
  )
}
