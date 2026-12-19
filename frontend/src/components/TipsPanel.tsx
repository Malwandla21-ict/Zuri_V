import type { ReactNode } from 'react'
import type { Tip } from '../lib/guides'
import { ChevronIcon } from './icons'

interface Props {
  title: string
  tips: Tip[]
  /** Starts open, e.g. the first time someone uses a mode. */
  defaultOpen?: boolean
  /** Extra content under the tips, e.g. a button. */
  children?: ReactNode
}

/** A closed "How to get the best result" box: short, bold lead-ins, then the detail. */
export function TipsPanel({ title, tips, defaultOpen, children }: Props) {
  return (
    <details open={defaultOpen} className="group rounded-box border border-line">
      <summary className="flex h-11 cursor-pointer items-center justify-between gap-3 px-3.5 text-sm font-semibold">
        {title}
        <ChevronIcon size={18} className="shrink-0 text-muted group-open:rotate-180" />
      </summary>
      <ul className="flex list-disc flex-col gap-2 border-t border-line py-3 pr-3.5 pl-8 text-sm leading-[1.45]">
        {tips.map((tip) => (
          <li key={tip.title}>
            <strong className="font-semibold">{tip.title}</strong> {tip.text}
          </li>
        ))}
      </ul>
      {children && <div className="border-t border-line px-3.5 py-3">{children}</div>}
    </details>
  )
}
