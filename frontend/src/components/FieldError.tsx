import type { ReactNode } from 'react'
import { AlertCircleIcon } from './icons'

/** Inline error line: red text with an alert icon. */
export function FieldError({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="flex items-center gap-1.5 text-sm text-danger">
      <AlertCircleIcon size={16} className="shrink-0" />
      {children}
    </p>
  )
}
