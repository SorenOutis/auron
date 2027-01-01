import type { ThemePreference } from '../lib/theme'

function SunIcon() {
  return (
    <svg
      viewBox="0 0 16 16"
      className="size-3.5"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      aria-hidden="true"
    >
      <circle cx="8" cy="8" r="2.75" />
      <path d="M8 1.75v1.5M8 12.75v1.5M1.75 8h1.5M12.75 8h1.5M3.6 3.6l1.05 1.05M11.35 11.35l1.05 1.05M12.4 3.6l-1.05 1.05M4.65 11.35 3.6 12.4" />
    </svg>
  )
}

function MoonIcon() {
  return (
    <svg
      viewBox="0 0 16 16"
      className="size-3.5"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M12.75 9.85A5 5 0 0 1 6.15 3.25a5.25 5.25 0 1 0 6.6 6.6Z" />
    </svg>
  )
}

function SystemIcon() {
  return (
    <svg
      viewBox="0 0 16 16"
      className="size-3.5"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <rect x="2" y="2.75" width="12" height="8.5" rx="1.5" />
      <path d="M5.5 13.5h5M8 11.25v2.25" />
    </svg>
  )
}

const OPTIONS: { value: ThemePreference; label: string; icon: () => React.ReactNode }[] = [
  { value: 'light', label: 'Light', icon: SunIcon },
  { value: 'dark', label: 'Dark', icon: MoonIcon },
  { value: 'system', label: 'System', icon: SystemIcon },
]

export function ThemeSwitch({
  value,
  onChange,
  compact = false,
}: {
  value: ThemePreference
  onChange: (next: ThemePreference) => void
  compact?: boolean
}) {
  return (
    <div
      role="radiogroup"
      aria-label="Color theme"
      className="inline-flex items-center gap-0.5 rounded-lg border border-hairline bg-surface-subtle p-0.5"
    >
      {OPTIONS.map((option) => {
        const selected = value === option.value
        return (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={selected}
            aria-label={`${option.label} theme`}
            title={`${option.label} theme`}
            onClick={() => onChange(option.value)}
            className={`inline-flex cursor-pointer items-center justify-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition-colors duration-150 ${
              selected
                ? 'bg-surface text-bone shadow-sm ring-1 ring-inset ring-hairline'
                : 'text-ink-500 hover:text-bone'
            }`}
          >
            {option.icon()}
            {!compact && <span>{option.label}</span>}
          </button>
        )
      })}
    </div>
  )
}
