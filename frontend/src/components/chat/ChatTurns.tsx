import { AuronMark } from '../AuronMark'
import { formatWhen } from '../../lib/status'

export function UserTurn({ text, at }: { text: string; at?: string | null }) {
  return (
    <article className="turn-in flex justify-end" aria-label="Your message">
      <div className="max-w-[86%] sm:max-w-[76%]">
        <div className="rounded-panel border border-hairline bg-user-bubble px-4 py-2.5">
          <p className="whitespace-pre-wrap text-[14.5px] leading-[1.55] text-bone">{text}</p>
        </div>
        {at !== undefined && at !== null && (
          <p className="mt-1.5 pr-1 text-right text-[10px] text-ink-600">{formatWhen(at)}</p>
        )}
      </div>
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
      <div className="min-w-0 flex-1 overflow-hidden rounded-card border border-ember/25 bg-surface shadow-card">
        <div className="flex flex-wrap items-center gap-2.5 px-3.5 py-2.5">
          <span
            aria-hidden="true"
            className="flex size-5 shrink-0 items-center justify-center rounded-md bg-ember-tint text-ember"
          >
            <span className="size-1.5 rounded-full bg-ember marker-live" />
          </span>
          <span className="think-shimmer text-[12.5px] font-medium">{label}</span>
          <span className="ml-auto">
            <TypingDots label="Working" />
          </span>
        </div>
        <div className="h-0.5 w-full overflow-hidden bg-badge">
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
