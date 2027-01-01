import { useEffect, useMemo, useRef, useState } from 'react'

export interface CommandItem {
  id: string
  label: string
  group: string
  hint?: string
  action: () => void
}

export function CommandPalette({
  open,
  items,
  onClose,
}: {
  open: boolean
  items: CommandItem[]
  onClose: () => void
}) {
  const dialogRef = useRef<HTMLDialogElement | null>(null)
  const [query, setQuery] = useState('')
  const [activeIndex, setActiveIndex] = useState(0)

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return items
    return items.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        item.group.toLowerCase().includes(q) ||
        (item.hint?.toLowerCase().includes(q) ?? false),
    )
  }, [items, query])

  useEffect(() => {
    setActiveIndex(0)
  }, [query, open])

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return

    if (open) {
      setQuery('')
      if (!dialog.open) {
        if (typeof dialog.showModal === 'function') {
          dialog.showModal()
        } else {
          dialog.setAttribute('open', '')
        }
      }
    } else if (dialog.open) {
      if (typeof dialog.close === 'function') {
        dialog.close()
      } else {
        dialog.removeAttribute('open')
      }
    }
  }, [open])

  // Fallback light-dismiss where <dialog closedby="any"> is not yet supported.
  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog || 'closedBy' in HTMLDialogElement.prototype) return

    const outside = (event: PointerEvent) => {
      const rect = dialog.getBoundingClientRect()
      return (
        event.clientX < rect.left ||
        event.clientX > rect.right ||
        event.clientY < rect.top ||
        event.clientY > rect.bottom
      )
    }
    let pressedOutside = false
    const onDown = (event: PointerEvent) => {
      pressedOutside = outside(event)
    }
    const onUp = (event: PointerEvent) => {
      if (pressedOutside && outside(event)) onClose()
    }
    dialog.addEventListener('pointerdown', onDown)
    dialog.addEventListener('pointerup', onUp)
    return () => {
      dialog.removeEventListener('pointerdown', onDown)
      dialog.removeEventListener('pointerup', onUp)
    }
  }, [onClose])

  const runItem = (item: CommandItem | undefined) => {
    if (!item) return
    onClose()
    item.action()
  }

  return (
    <dialog
      ref={dialogRef}
      aria-label="Command menu"
      {...({ closedby: 'any' } as Record<string, string>)}
      onClose={onClose}
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      className="mx-auto mt-[14vh] w-[min(560px,calc(100%-2rem))] rounded-panel border border-hairline-strong bg-panel-raised p-0 text-bone shadow-float backdrop:bg-scrim open:flex open:flex-col"
    >
      <div className="flex items-center gap-2.5 border-b border-hairline px-3.5 py-2.5">
        <svg
          viewBox="0 0 16 16"
          className="size-4 shrink-0 text-ink-500"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
          aria-hidden="true"
        >
          <circle cx="7" cy="7" r="4.25" />
          <path d="m10.25 10.25 3 3" />
        </svg>
        <input
          type="search"
          autoFocus
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'ArrowDown') {
              event.preventDefault()
              setActiveIndex((i) => Math.min(i + 1, Math.max(0, filtered.length - 1)))
            } else if (event.key === 'ArrowUp') {
              event.preventDefault()
              setActiveIndex((i) => Math.max(i - 1, 0))
            } else if (event.key === 'Enter') {
              event.preventDefault()
              runItem(filtered[activeIndex])
            }
          }}
          placeholder="Type a command or search conversations…"
          aria-label="Search commands and conversations"
          className="w-full bg-transparent text-[13.5px] text-bone outline-none placeholder:text-ink-600"
        />
        <button
          type="button"
          onClick={onClose}
          className="rounded-md border border-hairline bg-surface-subtle px-1.5 py-0.5 font-mono text-[10px] text-ink-500 transition-colors hover:text-bone"
        >
          Esc
        </button>
      </div>

      <div className="chat-scroll max-h-[340px] overflow-y-auto p-1.5">
        {filtered.length === 0 ? (
          <p className="px-3 py-6 text-center text-[12.5px] text-ink-500">
            No matching commands or conversations.
          </p>
        ) : (
          <ul role="listbox" aria-label="Commands" className="space-y-0.5">
            {filtered.map((item, index) => {
              const active = index === activeIndex
              return (
                <li key={item.id} role="option" aria-selected={active}>
                  <button
                    type="button"
                    onMouseEnter={() => setActiveIndex(index)}
                    onClick={() => runItem(item)}
                    className={`flex w-full cursor-pointer items-center justify-between gap-3 rounded-lg px-2.5 py-2 text-left text-[13px] transition-colors ${
                      active ? 'bg-surface-active text-bone' : 'text-ink-300 hover:bg-surface-hover'
                    }`}
                  >
                    <span className="min-w-0 truncate font-medium">{item.label}</span>
                    <span className="shrink-0 text-[11px] text-ink-500">
                      {item.hint ?? item.group}
                    </span>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </dialog>
  )
}
