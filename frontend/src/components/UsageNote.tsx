import type { ProviderUsage } from '../lib/api'
import { formatClock } from '../lib/format'

interface Props {
  usage: ProviderUsage
  /** What the next job will probably use: GPU-seconds for hf_space, dollars for paid providers. */
  needGpuSeconds: number | null
  needUsd: number | null
}

/** "What's left" for the selected model, refreshed after every generation. */
export function UsageNote({ usage, needGpuSeconds, needUsd }: Props) {
  const quota = usage.gpu_quota
  if (quota) {
    const left = Math.max(0, quota.remaining_seconds)
    const share = quota.total_seconds > 0 ? Math.min(1, left / quota.total_seconds) : 0
    const resets = quota.resets_at ? ` · resets ${timeOfDay(quota.resets_at)}` : ''
    const short = needGpuSeconds !== null && needGpuSeconds > left
    return (
      <div className="flex flex-col gap-1.5">
        <p className="text-[13px] text-muted tabular-nums">
          Free GPU left today:{' '}
          <strong className="font-semibold text-ink">
            {formatClock(Math.floor(left))} of {formatClock(Math.round(quota.total_seconds))}
          </strong>
          {resets}
        </p>
        <div className="h-1 overflow-hidden rounded-full bg-line" aria-hidden="true">
          <div className={`h-full rounded-full ${short ? 'bg-warn-ink' : 'bg-ink'}`} style={{ width: `${share * 100}%` }} />
        </div>
        {short && (
          <p role="status" className="rounded-field bg-warn-bg px-3 py-2 text-[13px] text-warn-ink">
            This needs about {Math.round(needGpuSeconds)} s of GPU time but only {Math.floor(left)} s are left. It will
            probably fail until the quota resets{quota.resets_at ? ` at ${timeOfDay(quota.resets_at)}` : ''}.
          </p>
        )}
      </div>
    )
  }

  if (usage.spending) {
    const parts = [`Spent $${usage.spending.today_usd.toFixed(2)} today`, `$${usage.spending.month_usd.toFixed(2)} this month`]
    if (usage.credit_usd !== null) parts.push(`$${usage.credit_usd.toFixed(2)} credit left`)
    const short = usage.credit_usd !== null && needUsd !== null && needUsd > usage.credit_usd
    return (
      <div className="flex flex-col gap-1.5">
        <p className="text-[13px] text-muted tabular-nums">{parts.join(' · ')}</p>
        {short && (
          <p role="status" className="rounded-field bg-warn-bg px-3 py-2 text-[13px] text-warn-ink">
            This costs about ${needUsd.toFixed(2)} but only ${usage.credit_usd!.toFixed(2)} of credit is left. Top up in
            the xAI console first.
          </p>
        )}
        {usage.note && <p className="text-[13px] text-muted">{usage.note}</p>}
      </div>
    )
  }

  return usage.note ? <p className="text-[13px] text-muted">{usage.note}</p> : null
}

/** "12:30" in the viewer's own time zone. */
function timeOfDay(iso: string): string {
  return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}
