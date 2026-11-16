import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'

import { describeError } from '../features/auth/AuthContext'
import { api } from '../lib/api'
import type { ProviderConfig, ProviderTestResult, ProviderType } from '../lib/api'

function EligibilityBadge({ provider }: { provider: ProviderConfig }) {
  if (provider.fallback_eligible) {
    return (
      <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 text-xs text-emerald-300">
        fallback eligible
      </span>
    )
  }

  return (
    <span
      className="rounded-full border border-amber-500/30 bg-amber-500/10 px-2.5 py-0.5 text-xs text-amber-300"
      title={provider.fallback_ineligible_reason ?? undefined}
    >
      not fallback eligible
    </span>
  )
}

interface TestState {
  id: string
  result: ProviderTestResult
}

function ProviderCard({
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
    <li className="rounded-xl border border-white/10 bg-white/[0.03] p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-semibold text-white">{provider.display_name}</h3>
            {provider.is_default && (
              <span className="rounded-full border border-auron-500/40 bg-auron-500/10 px-2 py-0.5 text-xs text-auron-400">
                default
              </span>
            )}
            <EligibilityBadge provider={provider} />
          </div>
          <p className="mt-1 font-mono text-xs text-slate-400">
            {provider.provider_type} · {provider.model_name} · {provider.base_url}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            key: {provider.api_key_masked ?? 'none stored'}
          </p>
          {!provider.fallback_eligible && provider.fallback_ineligible_reason !== null && (
            <p className="mt-1 max-w-prose text-xs text-slate-500">
              {provider.fallback_ineligible_reason}
            </p>
          )}
        </div>

        <div className="flex flex-wrap gap-2">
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
            className="rounded-lg border border-white/10 px-3 py-1.5 text-xs text-slate-200 hover:border-white/25 disabled:opacity-50"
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
              className="rounded-lg border border-white/10 px-3 py-1.5 text-xs text-slate-200 hover:border-white/25 disabled:opacity-50"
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
            className="rounded-lg border border-red-500/30 px-3 py-1.5 text-xs text-red-300 hover:border-red-500/60 disabled:opacity-50"
          >
            Delete
          </button>
        </div>
      </div>

      {testState?.id === provider.id && (
        <div
          className={`mt-3 rounded-lg border px-3 py-2 text-xs ${
            testState.result.ok
              ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200'
              : 'border-amber-500/30 bg-amber-500/10 text-amber-200'
          }`}
        >
          <p className="font-medium">{testState.result.ok ? 'Connection verified' : 'Test failed'}</p>
          <p className="mt-0.5">{testState.result.message}</p>
          {testState.result.capabilities !== null && (
            <p className="mt-1 text-slate-400">
              structured output:{' '}
              {testState.result.capabilities.structured_output ? 'verified' : 'not verified'} ·
              model listing: {testState.result.capabilities.model_listing ? 'yes' : 'no'}
              {testState.result.latency_ms !== null && ` · ${testState.result.latency_ms}ms`}
            </p>
          )}
          {testState.result.models.length > 0 && (
            <p className="mt-1 font-mono text-slate-400">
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
    setError(null)
    try {
      setProviders(await api.listProviders())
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
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Model providers</h1>
          <p className="mt-1 max-w-2xl text-sm text-slate-400">
            Auron calls a provider through one interface. A provider can serve as a fallback
            only after its connection test confirms it returns valid JSON for a schema.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setFormOpen((open) => !open)}
          className="rounded-lg bg-auron-500 px-3 py-1.5 text-sm font-medium text-white hover:bg-auron-400"
        >
          {formOpen ? 'Cancel' : 'Add provider'}
        </button>
      </div>

      {error !== null && (
        <p
          role="alert"
          className="rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-200"
        >
          {error}
        </p>
      )}

      {formOpen && (
        <form
          onSubmit={handleSubmit}
          className="rounded-xl border border-white/10 bg-white/[0.03] p-5"
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="text-sm text-slate-300">
              Type
              <select
                value={providerType}
                onChange={(event) => {
                  const next = event.target.value as ProviderType
                  setProviderType(next)
                  setBaseUrl(
                    next === 'ollama' ? 'http://localhost:11434' : 'https://api.openai.com/v1',
                  )
                }}
                className="mt-1 block w-full rounded-lg border border-white/10 bg-auron-950 px-3 py-2 text-sm text-white"
              >
                <option value="openai">OpenAI-compatible API</option>
                <option value="ollama">Ollama (local)</option>
              </select>
            </label>

            <label className="text-sm text-slate-300">
              Display name
              <input
                required
                value={displayName}
                onChange={(event) => setDisplayName(event.target.value)}
                className="mt-1 block w-full rounded-lg border border-white/10 bg-auron-950 px-3 py-2 text-sm text-white"
              />
            </label>

            <label className="text-sm text-slate-300">
              Base URL
              <input
                required
                value={baseUrl}
                onChange={(event) => setBaseUrl(event.target.value)}
                className="mt-1 block w-full rounded-lg border border-white/10 bg-auron-950 px-3 py-2 font-mono text-sm text-white"
              />
            </label>

            <label className="text-sm text-slate-300">
              Model
              <input
                required
                value={modelName}
                onChange={(event) => setModelName(event.target.value)}
                placeholder={providerType === 'ollama' ? 'qwen2.5:7b' : 'gpt-4o-mini'}
                className="mt-1 block w-full rounded-lg border border-white/10 bg-auron-950 px-3 py-2 font-mono text-sm text-white"
              />
            </label>

            {providerType === 'openai' && (
              <div className="text-sm text-slate-300">
                <label htmlFor="provider-api-key">API key</label>
                <input
                  id="provider-api-key"
                  required
                  type="password"
                  value={apiKey}
                  onChange={(event) => setApiKey(event.target.value)}
                  autoComplete="off"
                  className="mt-1 block w-full rounded-lg border border-white/10 bg-auron-950 px-3 py-2 font-mono text-sm text-white"
                />
                <span className="mt-1 block text-xs text-slate-500">
                  Stored encrypted. Only the last four characters are ever shown again.
                </span>
              </div>
            )}

            <label className="flex items-center gap-2 self-end text-sm text-slate-300">
              <input
                type="checkbox"
                checked={makeDefault}
                onChange={(event) => setMakeDefault(event.target.checked)}
              />
              Use as default provider
            </label>
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="mt-5 rounded-lg bg-auron-500 px-3 py-1.5 text-sm font-medium text-white hover:bg-auron-400 disabled:opacity-50"
          >
            {submitting ? 'Saving…' : 'Save provider'}
          </button>
        </form>
      )}

      {providers === null && <p className="text-sm text-slate-500">Loading providers…</p>}

      {providers !== null && providers.length === 0 && (
        <p className="rounded-xl border border-white/10 bg-white/[0.03] p-5 text-sm text-slate-400">
          No provider configured. Add an OpenAI-compatible endpoint or a local Ollama runtime
          before running a workflow.
        </p>
      )}

      {providers !== null && providers.length > 0 && (
        <ul className="space-y-3">
          {providers.map((provider) => (
            <ProviderCard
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
