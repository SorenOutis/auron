import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'

import { describeError } from '../features/auth/auth-context'
import { api } from '../lib/api'
import type { RunMode, Skill } from '../lib/api'
import { Markdown } from '../components/Markdown'

const MODE_LABELS: Record<RunMode, string> = {
  auto: 'Auto',
  chat: 'Chat',
  research: 'Research',
  deep: 'Deep',
}

function SkillRow({
  skill,
  onChanged,
  onError,
}: {
  skill: Skill
  onChanged: () => Promise<void>
  onError: (message: string) => void
}) {
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)

  const toggle = async () => {
    if (skill.id === null) return
    setBusy(true)
    try {
      await api.updateSkill(skill.id, { is_enabled: !skill.is_enabled })
      await onChanged()
    } catch (caught) {
      onError(describeError(caught))
    } finally {
      setBusy(false)
    }
  }

  const remove = async () => {
    if (skill.id === null) return
    setBusy(true)
    try {
      await api.deleteSkill(skill.id)
      await onChanged()
    } catch (caught) {
      onError(describeError(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <li className="border-t border-hairline px-4 py-4 transition-colors first:border-t-0 hover:bg-surface-hover/40 sm:px-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`glyph ${skill.is_enabled ? 'glyph-ok' : 'glyph-idle'}`}
              aria-hidden="true"
            />
            <span className="text-[13.5px] font-medium text-bone">{skill.name}</span>
            <code className="rounded bg-badge px-1.5 py-0.5 font-mono text-[10.5px] text-ink-400">
              /{skill.slug}
            </code>
            <span className="tag">{MODE_LABELS[skill.default_mode]}</span>
            <span className="tag">{skill.is_builtin ? 'built-in' : 'custom'}</span>
          </div>
          <p className="mt-1.5 text-[12px] leading-relaxed text-ink-500">{skill.description}</p>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            onClick={() => setOpen((value) => !value)}
            aria-expanded={open}
            className="btn-quiet"
          >
            {open ? 'Hide' : 'Preview'}
          </button>
          {!skill.is_builtin && skill.id !== null && (
            <>
              <button type="button" disabled={busy} onClick={() => void toggle()} className="btn-quiet">
                {skill.is_enabled ? 'Disable' : 'Enable'}
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void remove()}
                className="btn-quiet hover:text-rust"
              >
                Delete
              </button>
            </>
          )}
        </div>
      </div>

      {open && (
        <div className="mt-3 rounded-lg border border-hairline bg-evidence px-4 py-3 text-[12.5px] leading-relaxed">
          <Markdown source={skill.instructions} />
        </div>
      )}
    </li>
  )
}

export function SkillsPage() {
  const [skills, setSkills] = useState<Skill[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [formOpen, setFormOpen] = useState(false)

  const [slug, setSlug] = useState('')
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [defaultMode, setDefaultMode] = useState<RunMode>('auto')
  const [instructions, setInstructions] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const refresh = useCallback(async () => {
    try {
      const result = await api.listSkills()
      setSkills(result.items)
      setError(null)
    } catch (caught) {
      setError(describeError(caught))
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setSubmitting(true)
    setError(null)
    try {
      await api.createSkill({
        slug,
        name,
        description,
        default_mode: defaultMode,
        instructions,
      })
      setFormOpen(false)
      setSlug('')
      setName('')
      setDescription('')
      setDefaultMode('auto')
      setInstructions('')
      await refresh()
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      setSubmitting(false)
    }
  }

  const builtinCount = skills?.filter((s) => s.is_builtin).length ?? 0
  const customCount = skills?.filter((s) => !s.is_builtin).length ?? 0

  return (
    <div className="space-y-7">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-[28px] font-semibold leading-none tracking-[-0.03em] text-bone">
            Skills
          </h1>
          <p className="mt-2.5 max-w-xl text-[13px] leading-[1.65] text-ink-400">
            Reusable Markdown playbooks that shape how Auron structures, verifies, and writes
            an answer. Type <kbd className="kbd">/</kbd> inside the composer to attach any
            skill to a turn.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setFormOpen((open) => !open)}
          className={formOpen ? 'btn' : 'btn btn-primary'}
        >
          {formOpen ? 'Cancel' : 'New skill'}
        </button>
      </div>

      {error !== null && (
        <p
          role="alert"
          className="rounded-xl border border-rust/20 bg-rust/[0.07] px-3 py-2 text-[12px] leading-relaxed text-rust"
        >
          {error}
        </p>
      )}

      {skills !== null && (
        <section
          aria-label="Skills summary"
          className="panel grid grid-cols-1 divide-y divide-hairline sm:grid-cols-3 sm:divide-x sm:divide-y-0"
        >
          <div className="px-4 py-3.5 sm:px-5">
            <p className="text-[10.5px] font-medium text-ink-500">Total</p>
            <p className="mt-1 text-[18px] font-semibold tracking-[-0.02em] tabular-nums text-bone">
              {skills.length}
            </p>
          </div>
          <div className="px-4 py-3.5 sm:px-5">
            <p className="text-[10.5px] font-medium text-ink-500">Built-in</p>
            <p className="mt-1 text-[18px] font-semibold tracking-[-0.02em] tabular-nums text-bone">
              {builtinCount}
            </p>
          </div>
          <div className="px-4 py-3.5 sm:px-5">
            <p className="text-[10.5px] font-medium text-ink-500">Custom</p>
            <p className="mt-1 text-[18px] font-semibold tracking-[-0.02em] tabular-nums text-bone">
              {customCount}
            </p>
          </div>
        </section>
      )}

      {formOpen && (
        <form onSubmit={handleSubmit} className="panel p-5 sm:p-6">
          <h2 className="text-[14px] font-semibold text-bone">New custom skill</h2>
          <p className="mt-1 text-[11.5px] text-ink-500">
            Instructions are appended when you invoke this skill with <code>/slug</code>.
          </p>

          <div className="mt-5 grid gap-x-6 gap-y-4 sm:grid-cols-2">
            <div>
              <label htmlFor="skill-name" className="label-micro">
                Name
              </label>
              <input
                id="skill-name"
                required
                value={name}
                onChange={(event) => {
                  const next = event.target.value
                  setName(next)
                  if (!slug) {
                    setSlug(
                      next
                        .toLowerCase()
                        .replace(/[^a-z0-9]+/g, '-')
                        .replace(/^-|-$/g, ''),
                    )
                  }
                }}
                placeholder="Release Notes"
                className="field mt-1.5"
              />
            </div>

            <div>
              <label htmlFor="skill-slug" className="label-micro">
                Slash slug
              </label>
              <input
                id="skill-slug"
                required
                value={slug}
                onChange={(event) => setSlug(event.target.value)}
                placeholder="release-notes"
                className="field mt-1.5 font-mono text-[12px]"
              />
            </div>

            <div>
              <label htmlFor="skill-description" className="label-micro">
                Short description
              </label>
              <input
                id="skill-description"
                required
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                placeholder="Concise changelog grouped by impact."
                className="field mt-1.5"
              />
            </div>

            <div>
              <label htmlFor="skill-mode" className="label-micro">
                Default mode
              </label>
              <select
                id="skill-mode"
                value={defaultMode}
                onChange={(event) => setDefaultMode(event.target.value as RunMode)}
                className="field mt-1.5 cursor-pointer"
              >
                <option value="auto">Auto</option>
                <option value="chat">Chat</option>
                <option value="research">Research</option>
                <option value="deep">Deep</option>
              </select>
            </div>
          </div>

          <div className="mt-4">
            <label htmlFor="skill-instructions" className="label-micro">
              Markdown instructions
            </label>
            <textarea
              id="skill-instructions"
              required
              rows={5}
              value={instructions}
              onChange={(event) => setInstructions(event.target.value)}
              placeholder="Write release notes with Highlights, Breaking Changes, and Migration Steps."
              className="field mt-1.5 font-mono text-[12px] leading-relaxed"
            />
          </div>

          <div className="mt-5 flex justify-end gap-2">
            <button type="button" onClick={() => setFormOpen(false)} className="btn">
              Cancel
            </button>
            <button type="submit" disabled={submitting} className="btn btn-primary">
              {submitting ? 'Saving…' : 'Create skill'}
            </button>
          </div>
        </form>
      )}

      {skills === null && error === null && (
        <div className="panel flex items-center gap-2.5 px-4 py-3 text-[12px] text-ink-500">
          <span className="glyph glyph-live marker-live" aria-hidden="true" />
          Loading skills…
        </div>
      )}

      {skills !== null && (
        <section aria-label="Available skills" className="panel overflow-hidden">
          <ul>
            {skills.map((skill) => (
              <SkillRow
                key={skill.id ?? `builtin:${skill.slug}`}
                skill={skill}
                onChanged={refresh}
                onError={setError}
              />
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
