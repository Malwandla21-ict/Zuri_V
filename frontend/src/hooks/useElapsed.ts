import { useEffect, useState } from 'react'

/** Seconds since `startIso`, ticking every second while `active` is true. */
export function useElapsed(startIso: string | null, active: boolean): number {
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (!active) return
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [active])

  if (!startIso) return 0
  return Math.max(0, Math.floor((now - new Date(startIso).getTime()) / 1000))
}

export function formatDuration(totalSeconds: number): string {
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  return minutes > 0 ? `${minutes}m ${seconds.toString().padStart(2, '0')}s` : `${seconds}s`
}
