/**
 * Typed client for the Auron API.
 *
 * The contract is the FastAPI OpenAPI document at /api/openapi.json. `openapi-typescript`
 * cannot be used here: it requires typescript ^5 and this template ships typescript 7.
 * These types are therefore hand-written and deliberately mirror
 * `app/schemas/{auth,health}.py`; when the backend schema changes, this file changes
 * with it in the same commit.
 */

export interface User {
  id: string
  name: string
  email: string
}

export interface HealthCheck {
  ok: boolean
  detail: string
}

export interface Health {
  status: 'ok' | 'degraded'
  version: string
  checks: Record<string, HealthCheck>
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details?: unknown

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE'
  body?: unknown
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const init: RequestInit = {
    method: options.method ?? 'GET',
    // The session cookie is HttpOnly, so the browser must be told to send it.
    credentials: 'include',
  }

  if (options.body !== undefined) {
    init.headers = { 'Content-Type': 'application/json' }
    init.body = JSON.stringify(options.body)
  }

  let response: Response
  try {
    response = await fetch(path, init)
  } catch {
    throw new ApiError(0, 'network_error', 'Cannot reach the Auron API.')
  }

  if (response.status === 204) {
    return undefined as T
  }

  const raw = await response.text()
  let payload: unknown = null
  if (raw) {
    try {
      payload = JSON.parse(raw)
    } catch {
      payload = null
    }
  }

  if (!response.ok) {
    const body = payload as { error_code?: string; message?: string; details?: unknown } | null
    throw new ApiError(
      response.status,
      body?.error_code ?? 'internal_error',
      body?.message ?? response.statusText,
      body?.details,
    )
  }

  return payload as T
}

export const api = {
  health: () => request<Health>('/api/health'),

  me: () => request<User>('/api/auth/me'),

  login: (email: string, password: string) =>
    request<User>('/api/auth/login', { method: 'POST', body: { email, password } }),

  logout: () => request<void>('/api/auth/logout', { method: 'POST' }),
}
