import { AuronMark } from '../AuronMark'
import type { ProviderConfig } from '../../lib/api'

type SuggestionKind = 'research' | 'draft' | 'verify' | 'compare'

const SUGGESTIONS: {
  label: string
  kind: SuggestionKind
  title: string
  prompt: string
}[] = [
  {
    label: 'Research',
    kind: 'research',
    title: 'Explain a question',
    prompt:
      "Explain nitrate levels in Riverdale's water supply and what drives them. Cite the sources you use.",
  },
  {
    label: 'Draft',
    kind: 'draft',
    title: 'Write a briefing',
    prompt:
      'Draft a one-page briefing on how small teams should evaluate an AI model before adopting it.',
  },
  {
    label: 'Verify',
    kind: 'verify',
    title: 'Check a claim',
    prompt:
      'Find sources that support or contradict the claim that remote work raises productivity for software teams.',
  },
  {
    label: 'Compare',
    kind: 'compare',
    title: 'Compare options',
    prompt:
      'Compare Postgres and SQLite for a small multi-tenant SaaS, and recommend one with evidence.',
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
  onPick: (prompt: string) => void
  onManageProviders: () => void
}) {
  return (
    <div className="py-4 sm:py-6">
      <div className="hidden items-center gap-3 sm:flex">
        <AuronMark size="lg" />
        <div>
          <p className="text-[11px] font-medium text-ember-soft">Auron</p>
          <p className="mt-0.5 text-[11px] text-ink-600">Multi-agent workflow</p>
        </div>
      </div>

      <h1 className="mt-2 max-w-[19ch] text-[34px] font-semibold leading-[1.04] tracking-[-0.04em] text-bone sm:mt-5 sm:text-[44px]">
        What should we work through?
      </h1>
      <p className="mt-3.5 max-w-[54ch] text-[14px] leading-[1.6] text-ink-400">
        Ask a question and Auron plans the work, retrieves sources, writes an answer, and
        checks its own claims. Every claim keeps its source, and every run stays in the
        sidebar.
      </p>

      {provider !== undefined && (
        <p className="mt-5 inline-flex max-w-full flex-wrap items-center gap-x-2 gap-y-1 rounded-full border border-hairline bg-white/[0.03] px-3 py-1.5 text-[11px] text-ink-500">
          <span
            className={`glyph ${provider.last_test_ok === false ? 'glyph-warn' : 'glyph-ok'}`}
            aria-hidden="true"
          />
          <span>Working through</span>
          <span className="font-medium text-ink-200">{provider.display_name}</span>
          <span className="text-ink-600">
            · <span className="hidden sm:inline">{provider.provider_type} · </span>
            <span className="font-mono text-[10.5px]">{provider.model_name}</span>
          </span>
        </p>
      )}

      {provider !== undefined && provider.last_test_ok === false && (
        // A run cannot start through a provider whose last test failed. Saying so here
        // is cheaper than letting the reader write a question and watch it fail.
        <div className="mt-4 flex items-start gap-3 rounded-card border border-ochre/20 bg-ochre/[0.055] p-3.5">
          <span className="mt-1.5 glyph glyph-warn" aria-hidden="true" />
          <div>
            <p className="text-[12px] leading-relaxed text-ink-300">
              The last connection test for {provider.display_name} failed, so a run may not
              start.
            </p>
            <button type="button" onClick={onManageProviders} className="btn mt-2.5">
              Check provider
            </button>
          </div>
        </div>
      )}

      <div className="mt-6 grid gap-2.5 sm:grid-cols-2">
        {SUGGESTIONS.map((suggestion) => (
          <button
            key={suggestion.label}
            type="button"
            onClick={() => onPick(suggestion.prompt)}
            className="group cursor-pointer rounded-[16px] border border-hairline bg-white/[0.028] p-3.5 text-left transition-all duration-200 hover:border-hairline-strong hover:bg-white/[0.055] hover:shadow-card motion-safe:hover:-translate-y-0.5"
          >
            <div className="flex items-center gap-2.5">
              <span className="flex size-7 items-center justify-center rounded-[8px] bg-white/[0.06] text-ember-soft transition-colors group-hover:bg-ember/10">
                <SuggestionIcon kind={suggestion.kind} />
              </span>
              <span className="text-[10.5px] font-medium tracking-[0.01em] text-ink-500">
                {suggestion.label}
              </span>
            </div>
            <span className="mt-2.5 block text-[13px] font-semibold text-ink-200 group-hover:text-bone">
              {suggestion.title}
            </span>
            <span className="mt-1 line-clamp-2 block text-[11px] leading-relaxed text-ink-500">
              {suggestion.prompt}
            </span>
          </button>
        ))}
      </div>

      {providersLoaded && provider === undefined && (
        <div className="mt-8 flex items-start gap-3 rounded-card border border-ochre/20 bg-ochre/[0.055] p-4">
          <span className="mt-1.5 glyph glyph-warn" aria-hidden="true" />
          <div>
            <p className="text-[12.5px] leading-relaxed text-ink-300">
              No provider is configured yet. Auron needs an OpenAI-compatible endpoint or a
              local Ollama runtime before a task can run.
            </p>
            <button type="button" onClick={onManageProviders} className="btn mt-2.5">
              Add provider
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
