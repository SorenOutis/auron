import { useEffect, useRef } from 'react'
import type { FormEvent } from 'react'

import type { RunMode, Skill } from '../../lib/api'

const MODES: { value: RunMode; label: string; title: string }[] = [
  { value: 'auto', label: 'Auto', title: 'Let Auron decide whether to search the web' },
  { value: 'chat', label: 'Chat', title: 'Fast direct answer without web search' },
  { value: 'research', label: 'Research', title: 'Search the web and cite sources' },
  { value: 'deep', label: 'Deep', title: 'Full research, analysis, fact-check, and review' },
]

/**
 * The composer.
 *
 * One floating material surface, not a form inside a frame. Enter sends, Shift+Enter
 * makes a line: the contract every chat window already has. The field grows with the
 * text up to a limit and then scrolls, so a long task does not turn the page into one
 * field.
 */
export function ChatComposer({
  value,
  onChange,
  onSubmit,
  disabled = false,
  autoFocus = false,
  note,
  error,
  placeholder = 'Ask Auron to research, verify, and write…',
  mode,
  onModeChange,
  skills = [],
  selectedSkill,
  onSkillChange,
}: {
  value: string
  onChange: (value: string) => void
  onSubmit: () => void
  disabled?: boolean
  autoFocus?: boolean
  note?: string
  error?: string | null
  placeholder?: string
  mode?: RunMode
  onModeChange?: (mode: RunMode) => void
  skills?: Skill[]
  selectedSkill?: Skill | null
  onSkillChange?: (skill: Skill | null) => void
}) {
  const field = useRef<HTMLTextAreaElement | null>(null)
  const enabledSkills = skills.filter((item) => item.is_enabled)
  const slashQuery = value.startsWith('/') ? value.slice(1).split(/\s/)[0].toLowerCase() : null
  const showSkillMenu =
    onSkillChange !== undefined && slashQuery !== null && !value.includes(' ')
  const matchingSkills = showSkillMenu
    ? enabledSkills.filter(
        (item) =>
          item.slug.toLowerCase().includes(slashQuery) ||
          item.name.toLowerCase().includes(slashQuery),
      )
    : []

  useEffect(() => {
    const element = field.current
    if (element === null) return
    element.style.height = 'auto'
    element.style.height = `${Math.min(element.scrollHeight, 176)}px`
  }, [value])

  useEffect(() => {
    if (!autoFocus) return
    // A phone opens the keyboard when a field takes focus, which would cover the very
    // welcome screen it was meant to invite a question from.
    const wide = window.matchMedia?.('(min-width: 768px)').matches ?? true
    if (wide) field.current?.focus()
  }, [autoFocus])

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (disabled || value.trim() === '') return
    onSubmit()
  }

  const canSend = !disabled && value.trim() !== ''

  return (
    <div className="px-3 pb-4 pt-2 sm:px-6 sm:pb-5">
      <form onSubmit={submit} className="mx-auto w-full max-w-[760px]">
        {error !== undefined && error !== null && (
          <p
            role="alert"
            className="mb-2.5 rounded-xl border border-rust/20 bg-rust/[0.08] px-3 py-2 text-[12px] leading-relaxed text-rust"
          >
            {error}
          </p>
        )}

        <div className="relative rounded-composer border border-hairline-strong bg-panel-raised shadow-composer transition-[border-color,box-shadow] duration-150 focus-within:border-ember/45 focus-within:ring-2 focus-within:ring-ember/15">
          {showSkillMenu && matchingSkills.length > 0 && (
            <div
              role="listbox"
              aria-label="Skills"
              className="material absolute inset-x-0 bottom-full z-20 mb-2 max-h-60 overflow-y-auto rounded-card border border-hairline-strong p-1.5 shadow-float"
            >
              {matchingSkills.map((skill) => (
                <button
                  key={skill.id ?? skill.slug}
                  type="button"
                  role="option"
                  aria-selected={selectedSkill?.slug === skill.slug}
                  onClick={() => {
                    onSkillChange?.(skill)
                    if (skill.default_mode !== 'auto' && mode === 'auto') {
                      onModeChange?.(skill.default_mode)
                    }
                    onChange('')
                    field.current?.focus()
                  }}
                  className="flex w-full cursor-pointer items-center justify-between gap-3 rounded-lg px-2.5 py-2 text-left transition-colors hover:bg-surface-hover"
                >
                  <span className="min-w-0">
                    <span className="flex items-center gap-1.5">
                      <span className="text-[12.5px] font-medium text-bone">{skill.name}</span>
                      <code className="rounded bg-badge px-1 py-0.5 font-mono text-[10px] text-ink-500">
                        /{skill.slug}
                      </code>
                    </span>
                    <span className="mt-0.5 block truncate text-[11px] text-ink-500">
                      {skill.description}
                    </span>
                  </span>
                  <span className="tag shrink-0">{skill.default_mode}</span>
                </button>
              ))}
            </div>
          )}
          <label htmlFor="chat-composer" className="sr-only">
            Message Auron
          </label>
          <textarea
            id="chat-composer"
            ref={field}
            rows={1}
            value={value}
            onChange={(event) => onChange(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault()
                if (canSend) onSubmit()
              }
            }}
            placeholder={placeholder}
            className="block max-h-44 min-h-[64px] w-full resize-none rounded-t-composer bg-transparent px-4 pb-1 pt-3 text-[15px] leading-[1.5] text-bone outline-none placeholder:text-ink-600 focus:outline-none focus-visible:outline-none sm:min-h-[48px]"
            aria-describedby={note !== undefined ? 'composer-note' : undefined}
          />

          <div className="flex flex-wrap items-center justify-between gap-2 px-2.5 pb-2 pl-3">
            <div className="flex flex-wrap items-center gap-2">
              {mode !== undefined && onModeChange !== undefined ? (
                <div
                  role="radiogroup"
                  aria-label="Run mode"
                  className="segmented"
                >
                  {MODES.map((option) => {
                    const selected = mode === option.value
                    return (
                      <button
                        key={option.value}
                        type="button"
                        role="radio"
                        aria-checked={selected}
                        title={option.title}
                        onClick={() => onModeChange(option.value)}
                        className={`segmented-item px-2 py-0.5 text-[11px] ${
                          selected ? 'segmented-item-active' : ''
                        }`}
                      >
                        {option.label}
                      </button>
                    )
                  })}
                </div>
              ) : (
                <span id="composer-note" className="flex items-center gap-1.5 text-[10.5px] text-ink-600">
                  {note ?? (
                    <>
                      <kbd className="kbd">↵</kbd>
                      <span>Send</span>
                      <span aria-hidden="true">·</span>
                      <kbd className="kbd">⇧↵</kbd>
                      <span>New line</span>
                    </>
                  )}
                </span>
              )}
              {selectedSkill !== undefined && selectedSkill !== null && (
                <button
                  type="button"
                  onClick={() => onSkillChange?.(null)}
                  aria-label={`Remove skill ${selectedSkill.name}`}
                  title="Click to remove skill"
                  className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-ember/30 bg-ember-tint px-2 py-0.5 text-[11px] font-medium text-ember-soft transition-colors hover:border-ember/50"
                >
                  <span>/{selectedSkill.slug}</span>
                  <span aria-hidden="true">×</span>
                </button>
              )}
            </div>
            <button
              type="submit"
              disabled={!canSend}
              aria-label="Send message"
              className="flex size-9 shrink-0 cursor-pointer items-center justify-center rounded-lg bg-ember text-ember-ink shadow-[0_1px_0_rgba(255,255,255,0.18)_inset] transition-all duration-150 hover:bg-ember-hover active:scale-95 disabled:cursor-not-allowed disabled:bg-badge disabled:text-ink-600 disabled:shadow-none sm:size-8"
            >
              <svg
                viewBox="0 0 20 20"
                className="size-[15px]"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d="M10 15V5M5.5 9.5 10 5l4.5 4.5" />
              </svg>
            </button>
          </div>
        </div>

        <p className="mt-2 hidden text-center text-[10.5px] leading-relaxed text-ink-600 sm:block">
          {mode !== undefined ? (
            <>
              <kbd className="kbd">↵</kbd> Send · <kbd className="kbd">⇧↵</kbd> New line ·{' '}
              generated content may be inaccurate
            </>
          ) : (
            'Auron plans the task, retrieves sources, and checks its own claims · generated content may be inaccurate'
          )}
        </p>
      </form>
    </div>
  )
}
