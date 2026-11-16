import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '../lib/api'
import type { ProviderConfig, ProviderTestResult } from '../lib/api'
import { ProviderSettingsPage } from './ProviderSettingsPage'

vi.mock('../lib/api', async () => {
  const actual = await vi.importActual<typeof import('../lib/api')>('../lib/api')
  return {
    ...actual,
    api: {
      me: vi.fn(),
      login: vi.fn(),
      logout: vi.fn(),
      health: vi.fn(),
      listProviders: vi.fn(),
      createProvider: vi.fn(),
      updateProvider: vi.fn(),
      deleteProvider: vi.fn(),
      testProvider: vi.fn(),
      listProviderModels: vi.fn(),
    },
  }
})

const mockedApi = vi.mocked(api)

function provider(overrides: Partial<ProviderConfig> = {}): ProviderConfig {
  return {
    id: 'p1',
    provider_type: 'ollama',
    display_name: 'Local Ollama',
    base_url: 'http://localhost:11434',
    model_name: 'qwen2.5:7b',
    api_key_masked: null,
    configuration_json: {},
    is_enabled: true,
    is_default: false,
    last_test_at: null,
    last_test_ok: null,
    last_test_error: null,
    last_test_capabilities: null,
    fallback_eligible: false,
    fallback_ineligible_reason: 'not tested yet',
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    ...overrides,
  }
}

function testResult(overrides: Partial<ProviderTestResult> = {}): ProviderTestResult {
  return {
    ok: true,
    message: 'Ollama reachable. Model is available.',
    latency_ms: 12,
    capabilities: {
      structured_output: true,
      streaming: false,
      usage_reporting: true,
      model_listing: true,
    },
    structured_output_verified: true,
    fallback_eligible: true,
    fallback_ineligible_reason: null,
    model_listing_ok: true,
    models: ['qwen2.5:7b'],
    ...overrides,
  }
}

beforeEach(() => {
  vi.clearAllMocks()
})

describe('ProviderSettingsPage', () => {
  it('shows an honest empty state when nothing is configured', async () => {
    mockedApi.listProviders.mockResolvedValue([])

    render(<ProviderSettingsPage />)

    expect(await screen.findByText(/No provider configured/)).toBeTruthy()
  })

  it('lists providers with their fallback eligibility and reason', async () => {
    mockedApi.listProviders.mockResolvedValue([
      provider({ id: 'p1', display_name: 'Local Ollama' }),
      provider({
        id: 'p2',
        display_name: 'Primary API',
        provider_type: 'openai',
        is_default: true,
        fallback_eligible: true,
        fallback_ineligible_reason: null,
        api_key_masked: '***...4f2a',
      }),
    ])

    render(<ProviderSettingsPage />)

    expect(await screen.findByText('Local Ollama')).toBeTruthy()
    expect(screen.getByText('not fallback eligible')).toBeTruthy()
    expect(screen.getByText('fallback eligible')).toBeTruthy()
    expect(screen.getByText('not tested yet')).toBeTruthy()
    expect(screen.getByText('key: ***...4f2a')).toBeTruthy()
  })

  it('creates a provider with the entered values', async () => {
    mockedApi.listProviders.mockResolvedValue([])
    mockedApi.createProvider.mockResolvedValue(provider())

    render(<ProviderSettingsPage />)
    const user = userEvent.setup()

    await user.click(await screen.findByRole('button', { name: 'Add provider' }))
    await user.selectOptions(screen.getByLabelText('Type'), 'ollama')
    await user.type(screen.getByLabelText('Display name'), 'Local Ollama')
    await user.clear(screen.getByLabelText('Base URL'))
    await user.type(screen.getByLabelText('Base URL'), 'http://localhost:11434')
    await user.type(screen.getByLabelText('Model'), 'qwen2.5:7b')
    await user.click(screen.getByRole('button', { name: 'Save provider' }))

    await waitFor(() => {
      expect(mockedApi.createProvider).toHaveBeenCalledWith({
        provider_type: 'ollama',
        display_name: 'Local Ollama',
        base_url: 'http://localhost:11434',
        model_name: 'qwen2.5:7b',
        api_key: undefined,
        is_default: true,
      })
    })
  })

  it('requires an API key field for openai providers only', async () => {
    mockedApi.listProviders.mockResolvedValue([])

    render(<ProviderSettingsPage />)
    const user = userEvent.setup()

    await user.click(await screen.findByRole('button', { name: 'Add provider' }))
    expect(screen.getByLabelText('API key')).toBeTruthy()

    await user.selectOptions(screen.getByLabelText('Type'), 'ollama')
    expect(screen.queryByLabelText('API key')).toBeNull()
  })

  it('reports a connection test result with its capability verdict', async () => {
    mockedApi.listProviders.mockResolvedValue([provider({ id: 'p1' })])
    mockedApi.testProvider.mockResolvedValue(
      testResult({
        ok: false,
        message: 'Connected, but the model did not return valid JSON for a schema.',
        structured_output_verified: false,
        fallback_eligible: false,
        capabilities: {
          structured_output: false,
          streaming: false,
          usage_reporting: true,
          model_listing: true,
        },
      }),
    )

    render(<ProviderSettingsPage />)
    const user = userEvent.setup()

    await user.click(await screen.findByRole('button', { name: 'Test connection' }))

    expect(await screen.findByText('Test failed')).toBeTruthy()
    expect(screen.getByText(/did not return valid JSON/)).toBeTruthy()
    expect(screen.getByText(/structured output: not verified/)).toBeTruthy()
  })

  it('promotes a provider to default', async () => {
    mockedApi.listProviders.mockResolvedValue([provider({ id: 'p1', is_default: false })])
    mockedApi.updateProvider.mockResolvedValue(provider({ id: 'p1', is_default: true }))

    render(<ProviderSettingsPage />)
    const user = userEvent.setup()

    await user.click(await screen.findByRole('button', { name: 'Make default' }))

    expect(mockedApi.updateProvider).toHaveBeenCalledWith('p1', { is_default: true })
  })

  it('deletes a provider', async () => {
    mockedApi.listProviders.mockResolvedValue([provider({ id: 'p1' })])
    mockedApi.deleteProvider.mockResolvedValue(undefined)

    render(<ProviderSettingsPage />)
    const user = userEvent.setup()

    await user.click(await screen.findByRole('button', { name: 'Delete' }))

    expect(mockedApi.deleteProvider).toHaveBeenCalledWith('p1')
  })

  it('surfaces a rejected create with the server message', async () => {
    mockedApi.listProviders.mockResolvedValue([])
    mockedApi.createProvider.mockRejectedValue(
      new ApiError(422, 'validation_error', 'Request validation failed'),
    )

    render(<ProviderSettingsPage />)
    const user = userEvent.setup()

    await user.click(await screen.findByRole('button', { name: 'Add provider' }))
    await user.selectOptions(screen.getByLabelText('Type'), 'ollama')
    await user.type(screen.getByLabelText('Display name'), 'Broken')
    await user.type(screen.getByLabelText('Model'), 'x')
    await user.click(screen.getByRole('button', { name: 'Save provider' }))

    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('Request validation failed')
  })
})
