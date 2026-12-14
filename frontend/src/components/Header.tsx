import type { Page } from '../hooks/usePage'
import { LogoMark } from './icons'

const PAGES: { id: Page; label: string }[] = [
  { id: 'create', label: 'Create' },
  { id: 'characters', label: 'Characters' },
]

interface Props {
  page: Page
  /** The selected model's name, or null until the API has answered. */
  modelLabel: string | null
  offline: boolean
}

export function Header({ page, modelLabel, offline }: Props) {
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
      <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-x-3 px-4 sm:h-14 md:px-6 lg:h-16">
        <a href="/" className="flex items-center gap-2 text-ink max-sm:h-14 lg:gap-2.5">
          <LogoMark className="size-6 lg:size-7" />
          <span className="text-[19px] font-extrabold tracking-[-0.035em] lg:text-[22px]">Zuri_V</span>
        </a>
        {/* On phones the pages sit on their own row under the logo. */}
        <nav aria-label="Pages" className="flex gap-5 self-stretch max-sm:order-last max-sm:w-full sm:mr-auto sm:ml-5">
          {PAGES.map((item) => (
            <a
              key={item.id}
              href={`#${item.id}`}
              aria-current={item.id === page ? 'page' : undefined}
              className={`flex items-center border-y-2 border-t-transparent text-[15px] max-sm:h-11 ${
                item.id === page ? 'border-b-ink font-semibold text-ink' : 'border-b-transparent font-medium text-muted hover:text-ink'
              }`}
            >
              {item.label}
            </a>
          ))}
        </nav>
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
