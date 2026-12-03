import type { ReactNode } from 'react'
import type { Health } from '../lib/api'

interface Props {
  health: Health | null
  offline: boolean
}

export function Header({ health, offline }: Props) {
  return (
    <header className="flex items-center justify-between gap-4">
      <div className="flex items-center gap-3">
        <img src="/favicon.svg" alt="" className="size-9" />
        <div>
          <h1 className="text-lg font-semibold tracking-tight">Zuri_V</h1>
          <p className="text-xs text-zinc-400">Image → AI video</p>
        </div>
      </div>
      <ProviderBadge health={health} offline={offline} />
    </header>
  )
}

function ProviderBadge({ health, offline }: Props) {
  let label: ReactNode = 'Connecting…'
  let tone = 'border-zinc-700 text-zinc-400'
  let dot = 'bg-zinc-500'

  if (offline) {
    label = 'API offline'
    tone = 'border-red-500/30 bg-red-500/10 text-red-300'
    dot = 'bg-red-400'
  } else if (health?.provider === 'mock') {
    label = (
      <>
        Demo mode<span className="hidden sm:inline"> · sample video</span>
      </>
    )
    tone = 'border-amber-500/30 bg-amber-500/10 text-amber-200'
    dot = 'bg-amber-400'
  } else if (health) {
    label = 'Live · Wan 2.2'
    tone = 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200'
    dot = 'bg-emerald-400'
  }

  return (
    <span className={`flex shrink-0 items-center gap-2 whitespace-nowrap rounded-full border px-3 py-1 text-xs font-medium ${tone}`}>
      <span className={`size-1.5 rounded-full ${dot}`} />
      {label}
    </span>
  )
}
