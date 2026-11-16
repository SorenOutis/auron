import { useState } from 'react'
import type { FormEvent } from 'react'

import { describeError, useAuth } from './AuthContext'

const PIPELINE = [
  { step: '01', name: 'Orchestrator', note: 'plans within a fixed graph and a hard budget' },
  { step: '02', name: 'Research', note: 'retrieves sources through one allowlisted tool' },
  { step: '03', name: 'Writer', note: 'cites only sources it was given, by id' },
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
    <main className="min-h-full">
      <div className="mx-auto grid min-h-screen max-w-5xl grid-cols-1 gap-y-12 px-6 py-10 lg:grid-cols-[1fr_340px] lg:gap-x-14 lg:py-16">
        {/* Left: what this is. Deliberately not a marketing hero — three lines about
            how the system actually behaves, because that is what the tool is. */}
        <section className="flex flex-col">
          <div>
            <div className="flex items-baseline gap-4">
              <span className="font-serif text-[26px] leading-none tracking-tight text-bone">
                Auron
              </span>
              <span className="label-micro">multi-agent workflow platform</span>
            </div>

            <h1 className="mt-10 max-w-lg font-serif text-[34px] leading-[1.15] text-bone">
              A research task, worked through by a team of agents you can watch.
            </h1>
            <p className="mt-4 max-w-md text-[13px] leading-relaxed text-ink-400">
              Each step is attributed to the model that produced it. Provider fallback is
              never silent, and a workflow that runs out of budget stops instead of
              improvising.
            </p>
          </div>

          <ol className="mt-16 hidden max-w-md lg:block">
            {PIPELINE.map((item) => (
              <li
                key={item.step}
                className="grid grid-cols-[2.5rem_7rem_1fr] items-baseline gap-4 border-t border-ink-800 py-3 last:border-b"
              >
                <span className="font-mono text-[11px] text-ink-600">{item.step}</span>
                <span className="font-mono text-[12px] text-ink-300">{item.name}</span>
                <span className="text-[12px] text-ink-500">{item.note}</span>
              </li>
            ))}
          </ol>
        </section>

        {/* Right: sign in. A rule, not a card. */}
        <section className="lg:border-l lg:border-ink-800 lg:pl-14">
          <h2 className="label-micro">Sign in</h2>

          <form onSubmit={handleSubmit} className="mt-6 space-y-6">
            <div>
              <label htmlFor="email" className="label-micro">
                Email
              </label>
              <input
                id="email"
                type="email"
                autoComplete="username"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                className="field mt-2"
              />
            </div>

            <div>
              <label htmlFor="password" className="label-micro">
                Password
              </label>
              <input
                id="password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                className="field mt-2"
              />
            </div>

            {error !== null && (
              <p
                role="alert"
                className="border-l-2 border-rust bg-rust/5 py-1.5 pl-3 text-[12px] text-rust"
              >
                {error}
              </p>
            )}

            <button type="submit" disabled={submitting} className="btn btn-primary w-full justify-center">
              {submitting ? 'Signing in…' : 'Sign in'}
            </button>
          </form>

          <p className="mt-8 border-t border-ink-800 pt-4 text-[11px] leading-relaxed text-ink-600">
            Single-user deployment. There is no registration endpoint, and no account can be
            created from this screen.
          </p>
        </section>
      </div>
    </main>
  )
}
