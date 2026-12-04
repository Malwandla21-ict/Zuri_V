import type { Health } from '../lib/api'
import { LogoMark } from './icons'

const PROVIDER_NAMES: Record<string, string> = {
  mock: 'Mock provider (sample video)',
  hf_space: 'Wan 2.2 on Hugging Face',
  xai: 'Grok Imagine (xAI)',
}

interface Props {
  health: Health | null
  offline: boolean
}

export function Header({ health, offline }: Props) {
  let label = 'Connecting…'
  let pill = 'bg-paper text-muted'
  let dot = 'bg-[#B5AFA5]'
  if (offline) {
    label = 'API offline'
    pill = 'bg-danger-bg text-danger-ink font-semibold'
    dot = 'bg-danger'
  } else if (health) {
    label = PROVIDER_NAMES[health.provider] ?? health.provider
    pill = 'bg-paper text-ink'
    dot = 'bg-ok'
  }

  return (
    <header className="border-b border-line bg-surface">
      <div className="mx-auto flex h-14 w-full max-w-6xl items-center justify-between gap-3 px-4 md:px-6 lg:h-16">
        <a href="/" className="flex items-center gap-2 text-ink lg:gap-2.5">
          <LogoMark className="size-6 lg:size-7" />
          <span className="text-[19px] font-extrabold tracking-[-0.035em] lg:text-[22px]">Zuri_V</span>
        </a>
        <span
          className={`inline-flex h-7 items-center gap-1.5 rounded-full px-2.5 text-[13px] font-medium whitespace-nowrap lg:h-[30px] lg:px-3 lg:text-sm ${pill}`}
        >
          <span aria-hidden="true" className={`size-[7px] rounded-full ${dot}`} />
          {label}
        </span>
      </div>
    </header>
  )
}
