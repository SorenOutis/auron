import { useEffect, useState } from 'react'

import { describeError } from '../features/auth/auth-context'
import { api } from '../lib/api'
import type { DefenseSession, ResearchProject } from '../lib/api'

export function DefensePracticePage({
  projects,
  activeProjectId,
}: {
  projects: ResearchProject[]
  activeProjectId: string | null
}) {
  const [projectId, setProjectId] = useState(activeProjectId ?? projects[0]?.id ?? '')
  const [session, setSession] = useState<DefenseSession | null>(null)
  const [qIndex, setQIndex] = useState(0)
  const [answer, setAnswer] = useState('')
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!projectId && projects.length > 0) setProjectId(activeProjectId ?? projects[0].id)
  }, [activeProjectId, projectId, projects])

  const start = async () => {
    if (!projectId) return
    setError(null)
    try {
      const ds = await api.createDefenseSession(projectId, null, 5)
      setSession(ds)
      setQIndex(0)
      setAnswer('')
    } catch (caught) {
      setError(describeError(caught))
    }
  }

  const submit = async () => {
    if (!session || !answer.trim()) return
    setError(null)
    try {
      const updated = await api.submitDefenseAnswer(session.id, qIndex, answer.trim())
      setSession(updated)
      setAnswer('')
    } catch (caught) {
      setError(describeError(caught))
    }
  }

  const finish = async () => {
    if (!session) return
    setError(null)
    try {
      setSession(await api.finishDefenseSession(session.id))
    } catch (caught) {
      setError(describeError(caught))
    }
  }

  const currentQ = session?.questions_json[qIndex]
  const currentA = session?.answers_json.find((a) => a.question_index === qIndex)

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-[28px] font-semibold tracking-[-0.03em] text-bone">
            Defense Practice Room
          </h1>
          <p className="mt-1.5 text-[13.5px] text-ink-400">
            Practice panelist-style questions grounded in your project and sources. Feedback is for
            study practice only — never a grade prediction.
          </p>
        </div>
        {projects.length > 0 && (
          <select
            aria-label="Select project"
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
            className="field h-9 w-64 text-[12.5px]"
          >
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
          </select>
        )}
      </header>

      {error && (
        <p role="alert" className="rounded-xl border border-rust/20 bg-rust/[0.07] px-4 py-2.5 text-[12px] text-rust">
          {error}
        </p>
      )}

      {!session ? (
        <div className="rounded-xl border border-hairline bg-surface p-8 text-center">
          <p className="text-[14px] font-medium text-bone">Ready to practice your defense?</p>
          <p className="mt-1 text-[12.5px] text-ink-500">
            Generate 5 targeted questions across rationale, literature, methodology, limitations,
            and ethics.
          </p>
          <button type="button" onClick={() => void start()} className="btn btn-primary mt-4 h-9 px-4 text-[12.5px]">
            Start practice session
          </button>
        </div>
      ) : (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2">
            {session.questions_json.map((q, idx) => (
              <button
                key={idx}
                type="button"
                onClick={() => setQIndex(idx)}
                className={`btn h-8 px-3 text-[11.5px] ${
                  idx === qIndex ? 'btn-primary' : 'btn-secondary'
                }`}
              >
                Q{idx + 1} · {q.category}
              </button>
            ))}
          </div>

          {currentQ && (
            <section className="space-y-3 rounded-xl border border-hairline bg-surface p-5">
              <p className="font-mono text-[10.5px] uppercase text-ink-500">
                {currentQ.category} · {currentQ.locator}
              </p>
              <h2 className="text-[16px] font-semibold leading-snug text-bone">
                {currentQ.question}
              </h2>
              <textarea
                rows={4}
                value={answer}
                onChange={(e) => setAnswer(e.target.value)}
                placeholder="Type how you would respond to the panel…"
                className="field w-full text-[13px]"
              />
              <div className="flex flex-wrap gap-2">
                <button type="button" onClick={() => void submit()} className="btn btn-primary h-8 px-3 text-[12px]">
                  Submit answer
                </button>
                <button type="button" onClick={() => void finish()} className="btn btn-secondary h-8 px-3 text-[12px]">
                  Finish & view summary
                </button>
              </div>

              {currentA && (
                <div className="rounded-lg border border-hairline bg-surface-subtle p-3 text-[12px]">
                  <p className="font-medium text-sage">
                    Strengths: {currentA.feedback.strengths.join(' ')}
                  </p>
                  <p className="mt-1 text-ink-300">
                    Suggestions: {currentA.feedback.suggestions.join(' ')}
                  </p>
                </div>
              )}
            </section>
          )}

          {session.summary_json && (
            <section className="rounded-xl border border-hairline bg-surface p-5 text-[12.5px]">
              <h3 className="text-[14px] font-semibold text-bone">Practice Summary</h3>
              <p className="mt-1 text-ink-400">
                Answered {session.summary_json.questions_answered} /{' '}
                {session.summary_json.questions_total} ({session.summary_json.completion_rate}%)
              </p>
              <p className="mt-2 text-[11px] text-amber">{session.summary_json.disclaimer}</p>
            </section>
          )}
        </div>
      )}
    </div>
  )
}
