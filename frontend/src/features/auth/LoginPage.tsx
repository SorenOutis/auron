import { useState } from 'react'
import type { FormEvent } from 'react'

import { AuronMark } from '../../components/AuronMark'
import { describeError, useAuth } from './auth-context'

const PIPELINE = [
  { name: 'Orchestrator', note: 'plans inside a fixed graph and a hard budget' },
  { name: 'Research', note: 'retrieves sources through one allowlisted tool' },
  { name: 'Writer', note: 'cites only the sources it was given, by id' },
]

export function LoginPage() {
  const { signIn } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      await signIn(email, password)
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="relative min-h-full overflow-hidden">
      <div
        className="pointer-events-none absolute -right-40 -top-52 size-[560px] rounded-full bg-ember/[0.07] blur-[110px]"
        aria-hidden="true"
      />
      <div
        className="pointer-events-none absolute -bottom-64 -left-40 size-[520px] rounded-full bg-[#8b9dab]/[0.04] blur-[110px]"
        aria-hidden="true"
      />

      <div className="relative mx-auto grid min-h-screen max-w-6xl grid-cols-1 items-center gap-y-12 px-6 py-12 lg:grid-cols-[1fr_400px] lg:gap-x-20 lg:py-16">
        <section className="flex flex-col">
          <div className="flex items-center gap-3">
            <AuronMark size="lg" />
            <div>
              <p className="text-[17px] font-semibold leading-none tracking-[-0.02em] text-bone">
                Auron
              </p>
              <p className="mt-1.5 text-[11px] text-ink-600">Multi-agent workspace</p>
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
                className="flex items-start gap-3 rounded-[14px] border border-hairline bg-white/[0.025] px-4 py-3"
              >
                <span className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full bg-white/[0.055] font-mono text-[10px] text-ink-400">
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

        <section className="rounded-[24px] border border-hairline bg-white/[0.035] p-6 shadow-float backdrop-blur-xl sm:p-8">
          <h2 className="text-[20px] font-semibold tracking-[-0.02em] text-bone">Sign in</h2>
          <p className="mt-1.5 text-[12px] leading-relaxed text-ink-500">
            Continue to your workspace.
          </p>

          <form onSubmit={handleSubmit} className="mt-7 space-y-5">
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

            <div>
              <label htmlFor="password" className="block text-[11px] font-medium text-ink-400">
                Password
              </label>
              <input
                id="password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                className="field mt-1.5"
              />
            </div>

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
              {submitting ? 'Signing in…' : 'Sign in'}
            </button>
          </form>

          <p className="mt-7 border-t border-hairline pt-4 text-[11px] leading-relaxed text-ink-600">
            Single-user deployment. There is no registration endpoint, and no account can be
            created from this screen.
          </p>
        </section>
      </div>
    </main>
  )
}
