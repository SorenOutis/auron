import { AuronMark } from '../AuronMark'
import { formatWhen } from '../../lib/status'

export function UserTurn({
  text,
  at,
  initial = 'A',
}: {
  text: string
  at?: string | null
  initial?: string
}) {
  return (
    <article className="turn-in flex justify-end gap-2.5" aria-label="Your message">
      <div className="max-w-[82%] sm:max-w-[72%]">
        <div className="rounded-[18px] rounded-tr-[5px] bg-user-bubble px-4 py-2">
          <p className="whitespace-pre-wrap text-[14px] leading-[1.5] text-bone">{text}</p>
        </div>
        {at !== undefined && at !== null && (
          <p className="mt-1 pr-1 text-right text-[10px] text-ink-600">{formatWhen(at)}</p>
        )}
      </div>
      <span
        aria-hidden="true"
        className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full bg-badge text-[11.5px] font-medium text-ink-300"
      >
        {initial}
      </span>
    </article>
  )
}

function TypingDots({ label }: { label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5" aria-hidden="true">
      <span className="flex items-center gap-[3px]">
        {[0, 1, 2].map((index) => (
          <span
            key={index}
            className="typing-dot size-1 rounded-full bg-ember-soft"
            style={{ animationDelay: `${index * 140}ms` }}
          />
        ))}
      </span>
      <span className="text-[10.5px] font-medium text-ink-500">{label}</span>
    </span>
  )
}

export function ThinkingTurn({ label = 'Starting' }: { label?: string }) {
  return (
    <article className="turn-in flex gap-3 sm:gap-3.5" aria-label="Auron is working">
      <AuronMark />
      <div className="min-w-0 flex-1 pt-1">
        <div className="inline-flex items-center gap-2">
          <svg
            viewBox="0 0 16 16"
            className="size-3.5 shrink-0 text-ember"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M8 2.2 9.45 6.55 13.8 8 9.45 9.45 8 13.8 6.55 9.45 2.2 8l4.35-1.45L8 2.2Z" />
          </svg>
          <span className="think-shimmer text-[13px] font-medium">{label}</span>
          <TypingDots label="" />
        </div>
        <div className="mt-2 h-[2px] w-full max-w-[200px] overflow-hidden rounded-full bg-badge">
          <div className="bar-sweep h-full w-1/4 rounded-full bg-ember/75" />
        </div>
      </div>
    </article>
  )
}

/** A turn whose record is still arriving, or could not be read. */
export function EarlierAnswer({
  failed,
  onOpenRecord,
}: {
  failed: boolean
  onOpenRecord: () => void
}) {
  return (
    <article className="turn-in flex gap-3 sm:gap-3.5" aria-label="Auron response">
      <AuronMark />
      <div className="min-w-0 flex-1 pt-0.5">
        <span className="text-[13.5px] font-semibold leading-none text-bone">Auron</span>
        <p className="mt-2 text-[12.5px] leading-relaxed text-ink-500">
          {failed
            ? 'This earlier answer could not be loaded here.'
            : 'Loading this earlier answer…'}
        </p>
        {failed && (
          <button type="button" onClick={onOpenRecord} className="btn-quiet -ml-2 mt-1">
            Open the full record
          </button>
        )}
      </div>
    </article>
  )
}

export function IdleTurn({ busy, onStart }: { busy: boolean; onStart: () => void }) {
  return (
    <article className="turn-in flex gap-3 sm:gap-3.5">
      <AuronMark />
      <div className="panel min-w-0 flex-1 p-4">
        <span className="text-[13.5px] font-semibold leading-none text-bone">Auron</span>
        <p className="mt-2 max-w-[58ch] text-[13px] leading-relaxed text-ink-400">
          This conversation has not run yet. Starting it plans the task, retrieves sources,
          writes a draft, and checks the claims.
        </p>
        <button type="button" onClick={onStart} disabled={busy} className="btn btn-primary mt-3">
          {busy ? 'Starting…' : 'Start run'}
        </button>
      </div>
    </article>
  )
}
