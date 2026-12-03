import type { Health } from '../lib/api'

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
  let mode = 'Connecting…'
  if (offline) mode = 'API offline'
  else if (health) mode = PROVIDER_NAMES[health.provider] ?? health.provider

  return (
    <header className="border-b border-zinc-200">
      <div className="mx-auto flex max-w-5xl items-center justify-between px-5 py-4">
        <span className="font-semibold">Zuri_V</span>
        <span className={`text-sm ${offline ? 'text-red-600' : 'text-zinc-500'}`}>{mode}</span>
      </div>
    </header>
  )
}
