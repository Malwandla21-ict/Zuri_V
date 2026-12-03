import type { Health } from '../lib/api'

interface Props {
  health: Health | null
  offline: boolean
}

export function Header({ health, offline }: Props) {
  let mode = 'Connecting…'
  if (offline) mode = 'API offline'
  else if (health?.provider === 'mock') mode = 'Mock provider (sample video)'
  else if (health) mode = 'Wan 2.2 on Hugging Face'

  return (
    <header className="border-b border-zinc-200">
      <div className="mx-auto flex max-w-5xl items-center justify-between px-5 py-4">
        <span className="font-semibold">Zuri_V</span>
        <span className={`text-sm ${offline ? 'text-red-600' : 'text-zinc-500'}`}>{mode}</span>
      </div>
    </header>
  )
}
