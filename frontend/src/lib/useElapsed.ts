import { useEffect, useState } from 'react'

/** Seconds since a timestamp, ticking while the clock is live. A clock that never moves
 *  reads as a frozen page, which is the thing a progress indicator exists to prevent. */
export function useElapsed(
  startedAt: string | null,
  stoppedAt: string | null,
  live: boolean,
): number | null {
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (!live) return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [live])

  if (startedAt === null) return null
  const start = new Date(startedAt).getTime()
  if (Number.isNaN(start)) return null
  const end = stoppedAt !== null ? new Date(stoppedAt).getTime() : now
  if (Number.isNaN(end)) return null
  return Math.max(0, Math.round((end - start) / 1000))
}
