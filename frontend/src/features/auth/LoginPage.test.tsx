import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '../../lib/api'
import { AuthProvider } from './AuthContext'
import { LoginPage } from './LoginPage'

vi.mock('../../lib/api', async () => {
  const actual = await vi.importActual<typeof import('../../lib/api')>('../../lib/api')
  return {
    ...actual,
    api: {
      me: vi.fn(),
      login: vi.fn(),
      logout: vi.fn(),
      health: vi.fn(),
    },
  }
})

const mockedApi = vi.mocked(api)

function renderLogin() {
  return render(
    <AuthProvider>
      <LoginPage />
    </AuthProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
})

describe('LoginPage', () => {
  it('renders labelled email and password fields and a submit button', async () => {
    mockedApi.me.mockRejectedValue(new ApiError(401, 'unauthenticated', 'Authentication required'))

    renderLogin()

    expect(await screen.findByLabelText('Email')).toBeTruthy()
    expect(screen.getByLabelText('Password')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeTruthy()
  })

  it('sends credentials to the API on submit', async () => {
    mockedApi.me.mockRejectedValue(new ApiError(401, 'unauthenticated', 'Authentication required'))
    mockedApi.login.mockResolvedValue({ id: 'u1', name: 'Administrator', email: 'admin@auron.local' })

    renderLogin()
    const user = userEvent.setup()

    await user.type(await screen.findByLabelText('Email'), 'admin@auron.local')
    await user.type(screen.getByLabelText('Password'), 'auron-dev-password')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(mockedApi.login).toHaveBeenCalledWith('admin@auron.local', 'auron-dev-password')
  })

  it('shows the server message when credentials are rejected', async () => {
    mockedApi.me.mockRejectedValue(new ApiError(401, 'unauthenticated', 'Authentication required'))
    mockedApi.login.mockRejectedValue(new ApiError(401, 'unauthenticated', 'Invalid email or password'))

    renderLogin()
    const user = userEvent.setup()

    await user.type(await screen.findByLabelText('Email'), 'admin@auron.local')
    await user.type(screen.getByLabelText('Password'), 'wrong')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('Invalid email or password')
  })

  it('reports an unreachable API instead of failing silently', async () => {
    mockedApi.me.mockRejectedValue(new ApiError(401, 'unauthenticated', 'Authentication required'))
    mockedApi.login.mockRejectedValue(new ApiError(0, 'network_error', 'Cannot reach the Auron API.'))

    renderLogin()
    const user = userEvent.setup()

    await user.type(await screen.findByLabelText('Email'), 'admin@auron.local')
    await user.type(screen.getByLabelText('Password'), 'auron-dev-password')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('Cannot reach the Auron API.')
  })
})
