import { useEffect, useRef, useState } from 'react'
import { getJob, type Job } from '../lib/api'

const POLL_INTERVAL_MS = 3000

interface PollState {
  jobId: string
  job: Job | null
  connectionLost: boolean
}

/**
 * Polling: ask the backend "is job X finished yet?" every few seconds until it
 * says done or failed. A network blip doesn't stop polling; we just flag it
 * and try again on the next tick.
 */
export function useJobPolling(jobId: string | null, onFinished?: (job: Job) => void) {
  // Results are tagged with the job they belong to, so when jobId changes the
  // old job's data is simply ignored (no need to reset state in the effect).
  const [state, setState] = useState<PollState | null>(null)

  // Keep the latest callback in a ref so changing it doesn't restart polling.
  const onFinishedRef = useRef(onFinished)
  useEffect(() => {
    onFinishedRef.current = onFinished
  }, [onFinished])

  useEffect(() => {
    if (!jobId) return

    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | undefined

    const tick = async () => {
      try {
        const latest = await getJob(jobId)
        if (cancelled) return
        setState({ jobId, job: latest, connectionLost: false })
        if (latest.status === 'done' || latest.status === 'failed') {
          onFinishedRef.current?.(latest)
          return // stop polling
        }
      } catch {
        if (cancelled) return
        setState((prev) => ({ jobId, job: prev?.jobId === jobId ? prev.job : null, connectionLost: true }))
      }
      // setTimeout chain (not setInterval) so slow requests never pile up.
      timer = setTimeout(tick, POLL_INTERVAL_MS)
    }

    tick()

    // Cleanup runs when jobId changes or the component unmounts.
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [jobId])

  const current = state && state.jobId === jobId ? state : null
  return { job: current?.job ?? null, connectionLost: current?.connectionLost ?? false }
}
