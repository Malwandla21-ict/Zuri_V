import { useCallback, useEffect, useState } from 'react'
import { ApiError, getGpu, startGpu, stopGpu, type GpuStatus } from '../lib/api'

/**
 * Your own rented GPU: its status (checked every few seconds while it's on),
 * and Start / Stop. `enabled` is false when the backend has no GPU set up.
 */
export function useGpu(enabled: boolean) {
  const [status, setStatus] = useState<GpuStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [pending, setPending] = useState(false)

  const on = status !== null && status.state !== 'off' && status.state !== 'error'

  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    const check = () =>
      getGpu()
        .then((s) => !cancelled && setStatus(s))
        .catch(() => {}) // a missed check is fine; the next one catches up
    check()
    // Often while it's on (setup progress, cost), less often while it's off (it may be started
    // from your phone), and straight away when you come back to the tab.
    const timer = setInterval(check, on ? 5000 : 10000)
    const onShow = () => {
      if (document.visibilityState === 'visible') check()
    }
    window.addEventListener('focus', onShow)
    document.addEventListener('visibilitychange', onShow)
    return () => {
      cancelled = true
      clearInterval(timer)
      window.removeEventListener('focus', onShow)
      document.removeEventListener('visibilitychange', onShow)
    }
  }, [enabled, on])

  const run = useCallback(async (action: () => Promise<GpuStatus>) => {
    setPending(true)
    setError(null)
    try {
      setStatus(await action())
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Something went wrong. Please try again.')
    } finally {
      setPending(false)
    }
  }, [])

  return {
    status,
    error,
    pending,
    start: useCallback(() => run(startGpu), [run]),
    stop: useCallback(() => run(stopGpu), [run]),
  }
}
