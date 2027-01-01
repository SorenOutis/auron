import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'

import { AuronMark } from '../../components/AuronMark'
import { ThemeSwitch } from '../../components/ThemeSwitch'
import { api } from '../../lib/api'
import { useTheme } from '../../lib/theme'
import { describeError, useAuth } from './auth-context'

type AuthMode = 'signin' | 'register' | 'forgot' | 'reset'

const PIPELINE = [
  { name: 'Orchestrator', note: 'plans inside a fixed graph and a hard budget' },
  { name: 'Research', note: 'retrieves sources through verified allowlisted tools' },
  { name: 'Writer', note: 'cites only the sources it was given, by id' },
]

function readHashParam(name: string): string | null {
  const raw = window.location.hash
  const qIndex = raw.indexOf('?')
  if (qIndex === -1) return null
  const params = new URLSearchParams(raw.slice(qIndex + 1))
  return params.get(name)
}

export function LoginPage() {
  const { signIn, register, refreshUser } = useAuth()
  const { theme, setTheme } = useTheme()
  const initialResetToken = readHashParam('reset')
  const [mode, setMode] = useState<AuthMode>(initialResetToken ? 'reset' : 'signin')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [resetToken, setResetToken] = useState(initialResetToken ?? '')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    const verifyToken = readHashParam('verify')
    if (!verifyToken) return
    let cancelled = false
    api
      .verifyEmail(verifyToken)
      .then(async () => {
        if (cancelled) return
        setNotice('Email verified. You can sign in and start running research workflows.')
        await refreshUser().catch(() => undefined)
      })
      .catch((caught) => {
        if (cancelled) return
        setError(describeError(caught))
      })
    return () => {
      cancelled = true
    }
  }, [refreshUser])

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    setNotice(null)
    setSubmitting(true)
    try {
      if (mode === 'signin') {
        await signIn(email, password)
      } else if (mode === 'register') {
        await register(name, email, password)
      } else if (mode === 'forgot') {
        const res = await api.forgotPassword(email)
        setNotice(res.message)
      } else {
        const res = await api.resetPassword(resetToken, password)
        setNotice(res.message)
        setPassword('')
        setMode('signin')
      }
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      setSubmitting(false)
    }
  }

  const switchMode = (next: AuthMode) => {
    setMode(next)
    setError(null)
    setNotice(null)
  }

  return (
    <main className="hero-glow relative min-h-full bg-canvas-subtle">
      <div className="absolute right-5 top-5 z-10">
        <ThemeSwitch value={theme} onChange={setTheme} compact />
      </div>

      <div className="relative mx-auto grid min-h-screen max-w-6xl grid-cols-1 items-center gap-y-12 px-6 py-12 lg:grid-cols-[1fr_420px] lg:gap-x-20 lg:py-16">
        <section className="flex flex-col">
          <div className="flex items-center gap-3">
            <AuronMark size="lg" />
            <div>
              <p className="text-[17px] font-semibold leading-none tracking-[-0.02em] text-bone">
                Auron
              </p>
              <p className="mt-1.5 text-[11px] text-ink-600">Academic intelligence workspace</p>
            </div>
          </div>

          <h1 className="mt-10 max-w-[15ch] text-[40px] font-semibold leading-[1.06] tracking-[-0.04em] text-bone sm:text-[52px]">
            A research task, worked through by a team you can watch.
          </h1>
          <p className="mt-5 max-w-[46ch] text-[15px] leading-[1.65] text-ink-400">
            Every step is attributed to the model that produced it. Provider fallback is
            never silent, and a workflow that runs out of budget stops instead of
            improvising.
          </p>

          <ol className="mt-12 hidden max-w-md gap-3 lg:grid">
            {PIPELINE.map((item, index) => (
              <li
                key={item.name}
                className="flex items-start gap-3 rounded-xl border border-hairline bg-surface px-4 py-3 shadow-card"
              >
                <span className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-md bg-badge font-mono text-[10px] tabular-nums text-ink-400">
                  {index + 1}
                </span>
                <span>
                  <span className="block text-[12.5px] font-medium text-ink-200">
                    {item.name}
                  </span>
                  <span className="mt-0.5 block text-[11.5px] leading-relaxed text-ink-500">
                    {item.note}
                  </span>
                </span>
              </li>
            ))}
          </ol>
        </section>

        <section className="rounded-panel border border-hairline bg-surface p-6 shadow-float sm:p-8">
          <div
            role="tablist"
            aria-label="Account access mode"
            className="mb-6 flex rounded-lg border border-hairline bg-surface-subtle p-1 text-[12px]"
          >
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'signin'}
              onClick={() => switchMode('signin')}
              className={`flex-1 cursor-pointer rounded-md py-1.5 font-medium transition-colors ${
                mode === 'signin'
                  ? 'bg-surface text-bone shadow-card'
                  : 'text-ink-500 hover:text-ink-200'
              }`}
            >
              Sign in
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'register'}
              onClick={() => switchMode('register')}
              className={`flex-1 cursor-pointer rounded-md py-1.5 font-medium transition-colors ${
                mode === 'register'
                  ? 'bg-surface text-bone shadow-card'
                  : 'text-ink-500 hover:text-ink-200'
              }`}
            >
              Create account
            </button>
          </div>

          <h2 className="text-[20px] font-semibold tracking-[-0.02em] text-bone">
            {mode === 'signin'
              ? 'Sign in'
              : mode === 'register'
                ? 'Create student account'
                : mode === 'forgot'
                  ? 'Reset password'
                  : 'Choose a new password'}
          </h2>
          <p className="mt-1.5 text-[12px] leading-relaxed text-ink-500">
            {mode === 'signin'
              ? 'Continue to your workspace.'
              : mode === 'register'
                ? 'Student accounts are created with standard access. Email verification is required before running AI workflows.'
                : mode === 'forgot'
                  ? 'Enter your email address and we will send a password reset link if an account exists.'
                  : 'Paste your reset token and enter a new password (at least 10 characters).'}
          </p>

          <form onSubmit={handleSubmit} className="mt-6 space-y-4">
            {mode === 'register' && (
              <div>
                <label htmlFor="name" className="block text-[11px] font-medium text-ink-400">
                  Full name
                </label>
                <input
                  id="name"
                  type="text"
                  autoComplete="name"
                  required
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  className="field mt-1.5"
                />
              </div>
            )}

            {mode !== 'reset' && (
              <div>
                <label htmlFor="email" className="block text-[11px] font-medium text-ink-400">
                  Email
                </label>
                <input
                  id="email"
                  type="email"
                  autoComplete="username"
                  required
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  className="field mt-1.5"
                />
              </div>
            )}

            {mode === 'reset' && (
              <div>
                <label
                  htmlFor="reset-token"
                  className="block text-[11px] font-medium text-ink-400"
                >
                  Reset token
                </label>
                <input
                  id="reset-token"
                  type="text"
                  required
                  value={resetToken}
                  onChange={(event) => setResetToken(event.target.value)}
                  className="field mt-1.5 font-mono text-[12px]"
                />
              </div>
            )}

            {(mode === 'signin' || mode === 'register' || mode === 'reset') && (
              <div>
                <label htmlFor="password" className="block text-[11px] font-medium text-ink-400">
                  {mode === 'reset' ? 'New password' : 'Password'}
                </label>
                <input
                  id="password"
                  type="password"
                  autoComplete={mode === 'signin' ? 'current-password' : 'new-password'}
                  required
                  minLength={mode === 'signin' ? 1 : 10}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  className="field mt-1.5"
                />
                {mode !== 'signin' && (
                  <p className="mt-1 text-[10.5px] text-ink-600">Minimum 10 characters.</p>
                )}
              </div>
            )}

            {notice !== null && (
              <p
                role="status"
                className="rounded-xl border border-sage/25 bg-sage/[0.08] px-3 py-2 text-[12px] leading-relaxed text-sage"
              >
                {notice}
              </p>
            )}

            {error !== null && (
              <p
                role="alert"
                className="rounded-xl border border-rust/20 bg-rust/[0.07] px-3 py-2 text-[12px] leading-relaxed text-rust"
              >
                {error}
              </p>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="btn btn-primary h-11 w-full justify-center text-[13.5px] sm:h-10"
            >
              {submitting
                ? mode === 'signin'
                  ? 'Signing in…'
                  : mode === 'register'
                    ? 'Creating account…'
                    : 'Sending…'
                : mode === 'signin'
                  ? 'Sign in'
                  : mode === 'register'
                    ? 'Create account'
                    : mode === 'forgot'
                      ? 'Send reset link'
                      : 'Update password'}
            </button>
          </form>

          <div className="mt-5 flex items-center justify-between border-t border-hairline pt-4 text-[11px] text-ink-500">
            {mode === 'signin' ? (
              <button
                type="button"
                onClick={() => switchMode('forgot')}
                className="cursor-pointer hover:text-bone"
              >
                Forgot password?
              </button>
            ) : (
              <button
                type="button"
                onClick={() => switchMode('signin')}
                className="cursor-pointer hover:text-bone"
              >
                Back to sign in
              </button>
            )}
            <span className="text-ink-600">Verified student accounts</span>
          </div>
        </section>
      </div>
    </main>
  )
}
