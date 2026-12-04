import { LogoMark } from './icons'

interface Props {
  /** The selected model's name, or null until the API has answered. */
  modelLabel: string | null
  offline: boolean
}

export function Header({ modelLabel, offline }: Props) {
  let label = 'Connecting…'
  let pill = 'bg-paper text-muted'
  let dot = 'bg-[#B5AFA5]'
  if (offline) {
    label = 'API offline'
    pill = 'bg-danger-bg text-danger-ink font-semibold'
    dot = 'bg-danger'
  } else if (modelLabel) {
    label = modelLabel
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
