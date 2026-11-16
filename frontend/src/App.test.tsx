import { render, screen } from '@testing-library/react'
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
})
