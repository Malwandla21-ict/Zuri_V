import type { GpuStatus } from '../lib/api'
import { dangerSecondaryButton, secondaryButton } from '../lib/ui'
import { Spinner } from './icons'

interface Props {
  status: GpuStatus | null
  error: string | null
  pending: boolean
  onStart: () => void
  onStop: () => void
}

const button = 'h-10 pointer-coarse:h-11'

/**
 * Your own rented GPU for MiniMax H3: Start, Stop and what it's costing.
 * Shown instead of the usage line when the H3 model is selected.
 */
export function GpuCard({ status, error, pending, onStart, onStop }: Props) {
  const state = status?.state ?? 'off'
  const money = status ? moneyLine(status) : null

  return (
    <section aria-label="Your GPU" className="flex flex-col gap-3 rounded-box border border-line px-3.5 py-3">
      <div className="flex items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2">
          <StateDot state={state} />
          <p className="min-w-0 text-[15px] font-semibold">{title(status)}</p>
        </div>
        {state === 'off' || state === 'error' ? (
          <button type="button" className={`${secondaryButton} ${button}`} disabled={pending} onClick={onStart}>
            {pending && <Spinner size={16} strokeWidth={2.5} />}
            Start GPU
          </button>
        ) : (
          <button
            type="button"
            className={`${dangerSecondaryButton} ${button} disabled:cursor-not-allowed disabled:opacity-45`}
            disabled={pending || state === 'stopping'}
            onClick={() => {
              if (!status?.busy || window.confirm('A video is being made on the GPU. Stop it anyway?')) onStop()
            }}
          >
            Stop GPU
          </button>
        )}
      </div>

      {(state === 'starting' || state === 'setting_up') && (
        <div className="flex flex-col gap-1.5">
          <div className="h-1 overflow-hidden rounded-full bg-line" aria-hidden="true">
            <div
              className="h-full rounded-full bg-accent transition-[width] duration-500"
              style={{ width: `${state === 'starting' ? 4 : Math.max(4, status?.progress ?? 0)}%` }}
            />
          </div>
          <p className="text-[13px] text-muted">
            Usually 5–10 minutes. You can leave this page; it keeps going.
          </p>
        </div>
      )}

      {(state === 'off' || state === 'error') && status && status.message !== 'The GPU is off.' && (
        <p className={`text-[13px] ${state === 'error' ? 'text-danger' : 'text-muted'}`}>{status.message}</p>
      )}

      {money && <p className="text-[13px] text-muted tabular-nums">{money}</p>}

      {state === 'off' && (
        <p className="text-[13px] text-muted">
          Rents an RTX PRO 6000 on Runpod, billed by the hour while it's on. It turns itself off after{' '}
          {status?.idle_minutes ?? 15} minutes with nothing to do.
        </p>
      )}

      {error && (
        <p role="alert" className="text-[13px] text-danger">
          {error}
        </p>
      )}
    </section>
  )
}

function title(status: GpuStatus | null): string {
  if (!status) return 'Checking your GPU…'
  switch (status.state) {
    case 'off':
      return 'GPU off'
    case 'error':
      return "GPU didn't start"
    case 'starting':
      return status.message
    case 'setting_up':
      return status.progress !== null && status.progress < 100 ? `${status.message} ${status.progress}%` : status.message
    case 'ready':
      return status.busy ? 'GPU ready · making a video' : 'GPU ready'
    case 'stopping':
      return 'Turning the GPU off…'
  }
}

function moneyLine(status: GpuStatus): string | null {
  const parts: string[] = []
  if (status.state !== 'off' && status.state !== 'error' && status.cost_so_far_usd !== null) {
    parts.push(`$${status.cost_so_far_usd.toFixed(2)} so far`)
    if (status.cost_per_hour !== null) parts.push(`$${status.cost_per_hour.toFixed(2)}/hr`)
  }
  if (status.state === 'ready' && status.auto_stop_at && !status.busy) {
    parts.push(`turns off at ${timeOfDay(status.auto_stop_at)} if idle`)
  }
  if (status.balance_usd !== null) parts.push(`$${status.balance_usd.toFixed(2)} credit left`)
  return parts.length ? parts.join(' · ') : null
}

function StateDot({ state }: { state: GpuStatus['state'] }) {
  if (state === 'starting' || state === 'setting_up' || state === 'stopping') {
    return <Spinner size={14} strokeWidth={2.5} className="shrink-0 text-muted" />
  }
  const color = state === 'ready' ? 'bg-ok' : state === 'error' ? 'bg-danger' : 'bg-faint'
  return <span className={`size-2 shrink-0 rounded-full ${color}`} aria-hidden="true" />
}

/** "21:30" in the viewer's own time zone. */
function timeOfDay(iso: string): string {
  return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}
