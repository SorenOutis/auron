import { useEffect, useRef } from 'react'
import type { ReactNode } from 'react'

/**
 * The narrow-screen form of a preview panel. The same content is a rail on large screens;
 * below xl it becomes a bottom sheet so the answer is never trapped behind a 320px column.
 */
export function PreviewSheet({
  label,
  onClose,
  children,
}: {
  label: string
  onClose: () => void
  children: ReactNode
}) {
  const sheet = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  useEffect(() => {
    // The sheet is hidden at xl, where the rail is the preview. Only move focus when the
    // sheet is actually the visible surface.
    if (
      typeof window.matchMedia === 'function' &&
      !window.matchMedia('(max-width: 1279px)').matches
    ) {
      return
    }
    const previous =
      document.activeElement instanceof HTMLElement ? document.activeElement : null
    sheet.current
      ?.querySelector<HTMLButtonElement>('button[aria-label^="Close"]')
      ?.focus()
    return () => previous?.focus()
  }, [])

  return (
    <div className="fixed inset-0 z-[60] flex items-end justify-center sm:items-center xl:hidden">
      <div
        className="absolute inset-0 bg-black/55 backdrop-blur-[2px]"
        onClick={onClose}
        aria-hidden="true"
      />
      <div
        ref={sheet}
        role="dialog"
        aria-modal="true"
        aria-label={label}
        className="relative flex max-h-[86dvh] w-full flex-col overflow-hidden rounded-t-panel border border-hairline-strong bg-[#211f1c] shadow-float motion-safe:animate-[auron-rise_240ms_ease-out] sm:mx-4 sm:max-h-[80dvh] sm:w-[640px] sm:max-w-[calc(100%-2rem)] sm:rounded-panel"
      >
        {children}
      </div>
    </div>
  )
}
