import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'

import { describeError } from '../features/auth/auth-context'
import { api } from '../lib/api'
import type { ProviderConfig, ProviderTestResult, ProviderType } from '../lib/api'

interface TestState {
  id: string
  result: ProviderTestResult
}

function EligibilityTag({ provider }: { provider: ProviderConfig }) {
  if (provider.fallback_eligible) {
    return (
      <span className="tag border-moss/40 text-moss" title="verified structured output">
        fallback eligible
      </span>
    )
  }

  return (
    <span
      className="tag border-ochre/40 text-ochre"
      title={provider.fallback_ineligible_reason ?? undefined}
    >
      not fallback eligible
    </span>
  )
}

function testGlyph(provider: ProviderConfig): string {
  if (provider.last_test_at === null) return 'glyph-idle'
  return provider.last_test_ok === true ? 'glyph-ok' : 'glyph-bad'
}

function ProviderRow({
  provider,
  onChanged,
  onError,
  testState,
  onTested,
}: {
  provider: ProviderConfig
  onChanged: () => Promise<void>
  onError: (message: string) => void
  testState: TestState | null
  onTested: (state: TestState | null) => void
}) {
  const [busy, setBusy] = useState(false)

  async function run(action: () => Promise<void>) {
    setBusy(true)
    try {
      await action()
    } catch (caught) {
      onError(describeError(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <li className="border-t border-hairline px-4 py-4 transition-colors first:border-t-0 hover:bg-surface-hover/50 sm:px-5">
      <div className="flex flex-wrap items-start justify-between gap-x-8 gap-y-3">
        <div className="flex min-w-0 items-start gap-3">
          <span
            aria-hidden="true"
            className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg border border-hairline bg-surface-subtle text-ink-400"
          >
            {provider.provider_type === 'ollama' ? (
              <svg
                viewBox="0 0 16 16"
                className="size-4"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.4"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <rect x="2.5" y="3" width="11" height="10" rx="2" />
                <path d="M5.5 7h5M5.5 10h3" />
              </svg>
            ) : (
              <svg
                viewBox="0 0 16 16"
                className="size-4"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.4"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M8 2.25 13 5v6l-5 2.75L3 11V5l5-2.75Z" />
                <path d="M8 7.75V13.75M13 5 8 7.75 3 5" />
              </svg>
            )}
          </span>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
              <span className={`glyph ${testGlyph(provider)}`} aria-hidden="true" />
              <span className="text-[13.5px] font-medium text-bone">{provider.display_name}</span>
              {provider.is_default && (
                <span className="tag border-ember/30 bg-ember-tint text-ember-soft">default</span>
              )}
              <EligibilityTag provider={provider} />
            </div>

            <p className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-ink-500">
              <span className="rounded bg-badge px-1.5 py-0.5 font-mono text-[10.5px] text-ink-300">
                {provider.model_name}
              </span>
              <span>{provider.provider_type}</span>
              <span className="truncate">{provider.base_url}</span>
            </p>
            <p className="mt-1 font-mono text-[10.5px] text-ink-600">
              key: {provider.api_key_masked ?? 'none stored'}
            </p>
            {!provider.fallback_eligible &&
              provider.fallback_ineligible_reason !== null &&
              testState?.id !== provider.id && (
                <p className="mt-1.5 max-w-prose text-[12px] leading-relaxed text-ink-500">
                  {provider.fallback_ineligible_reason}
                </p>
              )}
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-4 pt-0.5">
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              void run(async () => {
                const result = await api.testProvider(provider.id)
                onTested({ id: provider.id, result })
                await onChanged()
              })
            }}
            className="btn-quiet"
          >
            Test connection
          </button>

          {!provider.is_default && (
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                void run(async () => {
                  await api.updateProvider(provider.id, { is_default: true })
                  await onChanged()
                })
              }}
              className="btn-quiet"
            >
              Make default
            </button>
          )}

          <button
            type="button"
            disabled={busy}
            onClick={() => {
              void run(async () => {
                await api.deleteProvider(provider.id)
                onTested(null)
                await onChanged()
              })
            }}
            className="btn-quiet hover:text-rust"
          >
            Delete
          </button>
        </div>
      </div>

      {testState?.id === provider.id && (
        <div
          className={`mt-3 rounded-xl border px-3 py-2.5 ${
            testState.result.ok
              ? 'border-moss/20 bg-moss/[0.05]'
              : 'border-ochre/20 bg-ochre/[0.05]'
          }`}
        >
          <p
            className={`text-[10px] font-semibold ${testState.result.ok ? 'text-moss' : 'text-ochre'}`}
          >
            {testState.result.ok ? 'Connection verified' : 'Test failed'}
          </p>
          <p className="mt-1 text-[12px] text-ink-300">{testState.result.message}</p>
          {testState.result.capabilities !== null && (
            <p className="mt-1.5 text-[11px] text-ink-500">
              structured output:{' '}
              {testState.result.capabilities.structured_output ? 'verified' : 'not verified'} ·
              model listing: {testState.result.capabilities.model_listing ? 'yes' : 'no'}
              {testState.result.latency_ms !== null && ` · ${testState.result.latency_ms}ms`}
            </p>
          )}
          {testState.result.models.length > 0 && (
            <p className="mt-1 truncate font-mono text-[11px] text-ink-600">
              {testState.result.models.slice(0, 6).join(', ')}
              {testState.result.models.length > 6 && ' …'}
            </p>
          )}
        </div>
      )}
    </li>
  )
}

export function ProviderSettingsPage() {
  const [providers, setProviders] = useState<ProviderConfig[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [testState, setTestState] = useState<TestState | null>(null)
  const [formOpen, setFormOpen] = useState(false)

  const [providerType, setProviderType] = useState<ProviderType>('openai')
  const [displayName, setDisplayName] = useState('')
  const [baseUrl, setBaseUrl] = useState('https://api.openai.com/v1')
  const [modelName, setModelName] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [makeDefault, setMakeDefault] = useState(true)
  const [submitting, setSubmitting] = useState(false)

  const refresh = useCallback(async () => {
    try {
      setProviders(await api.listProviders())
      setError(null)
    } catch (caught) {
      setError(describeError(caught))
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSubmitting(true)
    setError(null)
    try {
      await api.createProvider({
        provider_type: providerType,
        display_name: displayName,
        base_url: baseUrl,
        model_name: modelName,
        api_key: providerType === 'openai' ? apiKey : undefined,
        is_default: makeDefault,
      })
      setFormOpen(false)
      setDisplayName('')
      setModelName('')
      setApiKey('')
      await refresh()
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="space-y-7">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-[28px] font-semibold leading-none tracking-[-0.03em] text-bone">
            Model providers
          </h1>
          <p className="mt-2.5 max-w-xl text-[13px] leading-[1.65] text-ink-400">
            Auron calls every provider through one interface. A provider may serve as a
            fallback only after its connection test confirms it returns valid JSON for a
            schema — a switch to a model that cannot honour the schema corrupts a run
            instead of saving it.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setFormOpen((open) => !open)}
          className={formOpen ? 'btn' : 'btn btn-primary'}
        >
          {formOpen ? 'Cancel' : 'Add provider'}
        </button>
      </div>

      {error !== null && (
        <p
          role="alert"
          className="rounded-xl border border-rust/20 bg-rust/[0.07] px-3 py-2 text-[12px] leading-relaxed text-rust"
        >
          {error}
        </p>
      )}

      {providers !== null && providers.length > 0 && (
        <section
          aria-label="Provider summary"
          className="panel grid grid-cols-1 divide-y divide-hairline sm:grid-cols-3 sm:divide-x sm:divide-y-0"
        >
          <div className="px-4 py-3.5 sm:px-5">
            <p className="text-[10.5px] font-medium text-ink-500">Configured</p>
            <p className="mt-1 text-[18px] font-semibold tracking-[-0.02em] tabular-nums text-bone">
              {providers.length}
            </p>
          </div>
          <div className="px-4 py-3.5 sm:px-5">
            <p className="text-[10.5px] font-medium text-ink-500">Default</p>
            <p className="mt-1 truncate text-[13.5px] font-medium text-bone">
              {providers.find((p) => p.is_default)?.display_name ?? 'None'}
            </p>
          </div>
          <div className="px-4 py-3.5 sm:px-5">
            <p className="text-[10.5px] font-medium text-ink-500">Fallback ready</p>
            <p className="mt-1 flex items-center gap-2 text-[18px] font-semibold tracking-[-0.02em] tabular-nums text-bone">
              <span
                className={`glyph ${
                  providers.some((p) => p.fallback_eligible) ? 'glyph-ok' : 'glyph-idle'
                }`}
                aria-hidden="true"
              />
              {providers.filter((p) => p.fallback_eligible).length}
            </p>
          </div>
        </section>
      )}

      {formOpen && (
        <form onSubmit={handleSubmit} className="panel p-5 sm:p-6">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-[14px] font-semibold text-bone">New provider</h2>
              <p className="mt-1 text-[11.5px] text-ink-500">
                Credentials are stored encrypted. Add and test separately.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {[
                { label: 'OpenAI', type: 'openai' as ProviderType, url: 'https://api.openai.com/v1' },
                { label: 'OpenRouter', type: 'openai' as ProviderType, url: 'https://openrouter.ai/api/v1' },
                { label: 'Ollama', type: 'ollama' as ProviderType, url: 'http://localhost:11434' },
              ].map((preset) => (
                <button
                  key={preset.label}
                  type="button"
                  onClick={() => {
                    setProviderType(preset.type)
                    setBaseUrl(preset.url)
                  }}
                  className="cursor-pointer rounded-md border border-hairline bg-surface-subtle px-2 py-1 text-[11px] font-medium text-ink-400 transition-colors hover:border-hairline-strong hover:text-bone"
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>
          <div className="mt-5 grid gap-x-6 gap-y-5 sm:grid-cols-2">
            <div>
              <label htmlFor="provider-type" className="label-micro">
                Type
              </label>
              <select
                id="provider-type"
                value={providerType}
                onChange={(event) => {
                  const next = event.target.value as ProviderType
                  setProviderType(next)
                  setBaseUrl(
                    next === 'ollama' ? 'http://localhost:11434' : 'https://api.openai.com/v1',
                  )
                }}
                className="field mt-2 cursor-pointer [&>option]:bg-ink-900"
              >
                <option value="openai">OpenAI-compatible API</option>
                <option value="ollama">Ollama (local)</option>
              </select>
            </div>

            <div>
              <label htmlFor="provider-name" className="label-micro">
                Display name
              </label>
              <input
                id="provider-name"
                required
                value={displayName}
                onChange={(event) => setDisplayName(event.target.value)}
                className="field mt-2"
              />
            </div>

            <div>
              <label htmlFor="provider-base-url" className="label-micro">
                Base URL
              </label>
              <input
                id="provider-base-url"
                required
                value={baseUrl}
                onChange={(event) => setBaseUrl(event.target.value)}
                className="field mt-2 font-mono text-[12px]"
              />
            </div>

            <div>
              <label htmlFor="provider-model" className="label-micro">
                Model
              </label>
              <input
                id="provider-model"
                required
                value={modelName}
                onChange={(event) => setModelName(event.target.value)}
                placeholder={providerType === 'ollama' ? 'qwen2.5:7b' : 'gpt-4o-mini'}
                className="field mt-2 font-mono text-[12px]"
              />
            </div>

            {providerType === 'openai' && (
              <div>
                <label htmlFor="provider-api-key" className="label-micro">
                  API key
                </label>
                <input
                  id="provider-api-key"
                  required
                  type="password"
                  value={apiKey}
                  onChange={(event) => setApiKey(event.target.value)}
                  autoComplete="off"
                  className="field mt-2 font-mono text-[12px]"
                />
                <span className="mt-1.5 block text-[11px] text-ink-600">
                  Stored encrypted. Only the last four characters are shown again.
                </span>
              </div>
            )}

            <label className="flex cursor-pointer items-center gap-2 self-end pb-2 text-[12px] text-ink-400 sm:col-span-2">
              <input
                type="checkbox"
                checked={makeDefault}
                onChange={(event) => setMakeDefault(event.target.checked)}
                className="size-3.5 accent-[var(--color-ember)]"
              />
              Use as default provider
            </label>
          </div>

          <div className="mt-5 flex flex-col gap-3 border-t border-hairline pt-4 sm:flex-row sm:items-center">
            <button type="submit" disabled={submitting} className="btn btn-primary">
              {submitting ? 'Saving…' : 'Save provider'}
            </button>
            <span className="text-[11px] leading-relaxed text-ink-600">
              The connection test is a separate step, so a typo in the URL is not charged
              twice.
            </span>
          </div>
        </form>
      )}

      {providers === null && (
        <div className="panel flex items-center gap-2.5 px-4 py-3 text-[12px] text-ink-500">
          <span className="glyph glyph-live marker-live" aria-hidden="true" />
          Loading providers…
        </div>
      )}

      {providers !== null && providers.length === 0 && !formOpen && (
        <div className="panel px-5 py-5">
          <p className="text-[13px] leading-relaxed text-ink-400">
            No provider configured. Add an OpenAI-compatible endpoint or a local Ollama
            runtime before running a workflow.
          </p>
        </div>
      )}

      {providers !== null && providers.length > 0 && (
        <ul className="overflow-hidden rounded-card border border-hairline bg-surface">
          {providers.map((provider) => (
            <ProviderRow
              key={provider.id}
              provider={provider}
              onChanged={refresh}
              onError={setError}
              testState={testState}
              onTested={setTestState}
            />
          ))}
        </ul>
      )}
    </div>
  )
}
