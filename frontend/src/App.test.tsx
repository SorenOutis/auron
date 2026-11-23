import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from './lib/api'
import type { Health } from './lib/api'
import { App } from './App'

vi.mock('./lib/api', async () => {
  const actual = await vi.importActual<typeof import('./lib/api')>('./lib/api')
  return {
    ...actual,
    api: {
      me: vi.fn(),
      login: vi.fn(),
      logout: vi.fn(),
      health: vi.fn(),
      listWorkflows: vi.fn(),
      listProviders: vi.fn(),
      listRuns: vi.fn(),
      createWorkflow: vi.fn(),
    },
  }
})

const mockedApi = vi.mocked(api)

const HEALTHY: Health = {
  status: 'ok',
  version: '0.1.0',
  checks: { database: { ok: true, detail: 'connection established' } },
}

const DEGRADED: Health = {
  status: 'degraded',
  version: '0.1.0',
  checks: { database: { ok: false, detail: 'ConnectionRefusedError' } },
}

const USER = { id: 'u1', name: 'Administrator', email: 'admin@auron.local' }

beforeEach(() => {
  vi.clearAllMocks()
  // The dashboard asks for both lists on mount; default to the honest empty state.
  mockedApi.listWorkflows.mockResolvedValue({ items: [], next_cursor: null })
  mockedApi.listRuns.mockResolvedValue({ items: [], next_cursor: null })
  mockedApi.listProviders.mockResolvedValue([])
})

describe('App routing', () => {
  it('shows the login page when there is no session', async () => {
    mockedApi.me.mockRejectedValue(new ApiError(401, 'unauthenticated', 'Authentication required'))

    render(<App />)

    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeTruthy()
    expect(screen.queryByText('Recent workflows')).toBeNull()
  })

  it('shows the dashboard when a session exists', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.health.mockResolvedValue(HEALTHY)

    render(<App />)

    expect(await screen.findByText(/Welcome back, Administrator/)).toBeTruthy()
    expect(screen.getByText('Recent workflows')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Sign in' })).toBeNull()
  })
})

describe('DashboardPage', () => {
  it('reports a healthy system with the database check detail', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.health.mockResolvedValue(HEALTHY)

    render(<App />)

    expect(await screen.findByText('healthy')).toBeTruthy()
    expect(screen.getByText('connection established')).toBeTruthy()
    // Version lives in the system strip; the page header no longer repeats it.
    expect(screen.getByText('0.1.0')).toBeTruthy()
  })

  it('reports a degraded system rather than claiming success', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.health.mockResolvedValue(DEGRADED)

    render(<App />)

    expect(await screen.findByText('degraded')).toBeTruthy()
    expect(screen.getByText('ConnectionRefusedError')).toBeTruthy()
  })

  it('surfaces a health request failure', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.health.mockRejectedValue(new ApiError(0, 'network_error', 'Cannot reach the Auron API.'))

    render(<App />)

    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('Cannot reach the Auron API.')
  })

  it('shows honest empty states instead of placeholder data', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.health.mockResolvedValue(HEALTHY)

    render(<App />)

    expect(await screen.findByText(/No provider is configured yet/)).toBeTruthy()
    // The workflows section loads asynchronously, so it is awaited rather than read
    // synchronously — an empty list must still say so instead of rendering blank.
    expect(await screen.findByText(/No workflows yet/)).toBeTruthy()
  })

  it('lists recent runs with their model and marks fallback', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.health.mockResolvedValue(HEALTHY)
    mockedApi.listRuns.mockResolvedValue({
      items: [
        {
          id: 'run-1',
          workflow_id: 'w1',
          workflow_title: 'Nitrate in Riverdale',
          run_number: 2,
          trigger: 'initial',
          status: 'completed',
          budgets_json: { max_steps: 12 },
          fallback_used: true,
          tokens_in: 900,
          tokens_out: 400,
          error_code: null,
          error_message: null,
          created_at: '2026-01-01T10:00:00Z',
          started_at: '2026-01-01T10:00:01Z',
          completed_at: '2026-01-01T10:00:31Z',
          cancel_requested_at: null,
          provider_type: 'ollama',
          model_name: 'llama3',
        },
      ],
      next_cursor: null,
    })

    render(<App />)

    // The heading is static; the rows are fetched, so wait for the row itself.
    expect(await screen.findByText('Nitrate in Riverdale')).toBeTruthy()
    expect(screen.getByText('Recent runs')).toBeTruthy()
    expect(screen.getByText('llama3')).toBeTruthy()
    // A fallback that is not labelled is a fallback nobody notices.
    expect(screen.getByText('fallback')).toBeTruthy()
    expect(screen.getByText('1300')).toBeTruthy()
  })
})

describe('New workflow form', () => {
  it('does not require an objective, and sends none when it is left blank', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.health.mockResolvedValue(HEALTHY)
    // Never resolves: this test is about what the form sends, not where it navigates.
    mockedApi.createWorkflow.mockReturnValue(new Promise(() => {}))

    render(<App />)

    fireEvent.click(await screen.findByRole('button', { name: /new workflow/i }))

    const objective = screen.getByLabelText(/objective/i) as HTMLTextAreaElement
    expect(objective.required).toBe(false)

    fireEvent.change(screen.getByLabelText('Title'), {
      target: { value: 'Computer programming Java' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Create workflow' }))

    await waitFor(() => expect(mockedApi.createWorkflow).toHaveBeenCalledTimes(1))
    // No `objective` key at all: the server composes it from the title, and an empty
    // string would be refused rather than quietly replaced.
    expect(mockedApi.createWorkflow.mock.calls[0][0]).toEqual({
      title: 'Computer programming Java',
      instructions: null,
    })
  })
})
