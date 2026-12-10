import type { ReactNode } from 'react'

interface IconProps {
  size?: number
  className?: string
}

/** Inline stroke icons (24×24 viewBox). Stroke is 1.75, or 2 at 16–18 px. */
function Icon({ size = 20, className, children }: IconProps & { children: ReactNode }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={size <= 18 ? 2 : 1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
    >
      {children}
    </svg>
  )
}

export const UploadIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M12 16V4M7 9l5-5 5 5M5 15v3a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-3" />
  </Icon>
)

export const ChevronIcon = ({ up, ...p }: IconProps & { up?: boolean }) => (
  <Icon {...p}>
    <path d={up ? 'M6 15l6-6 6 6' : 'M6 9l6 6 6-6'} />
  </Icon>
)

export const RefreshIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7" />
  </Icon>
)

export const StarIcon = ({ filled, ...p }: IconProps & { filled?: boolean }) => (
  <Icon {...p}>
    <path
      d="M12 3.5l2.6 5.3 5.9.9-4.25 4.1 1 5.8L12 16.9l-5.25 2.7 1-5.8L3.5 9.7l5.9-.9z"
      fill={filled ? 'currentColor' : 'none'}
    />
  </Icon>
)

export const PencilIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4" />
  </Icon>
)

export const TrashIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3" />
  </Icon>
)

/** "Use again": an arrow turning back. */
export const ReuseIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M9 14L4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3" />
  </Icon>
)

/** Upscale: corners pulled outwards. */
export const ExpandIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" />
  </Icon>
)

/** Smooth: a gentle wave. */
export const WaveIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M3 12c2.5-5 5.5-5 8 0s5.5 5 8 0" />
  </Icon>
)

/** Extend: a clip with another added after it. */
export const ExtendIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M3 6h9v12H3zM16 12h6M19 9v6" />
  </Icon>
)

export const SearchIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4" />
  </Icon>
)

export const CheckIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M5 12.5l4.5 4.5L19 7.5" />
  </Icon>
)

export const DownloadIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M12 4v12M7 11l5 5 5-5M5 20h14" />
  </Icon>
)

export const AlertCircleIcon = (p: IconProps) => (
  <Icon {...p}>
    <circle cx="12" cy="12" r="9" />
    <path d="M12 7.5v5.5M12 16.5v.01" />
  </Icon>
)

export const WifiOffIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M2 8.8a15 15 0 0 1 4.2-2.6M9.8 5.2A15 15 0 0 1 22 8.8M5 12.5a10 10 0 0 1 5.2-2.6M16.2 10.6A10 10 0 0 1 19 12.5M8.5 16a5 5 0 0 1 7 0M12 20h.01M3 3l18 18" />
  </Icon>
)

/** Ring spinner. Rotation is skipped for people who prefer reduced motion. */
export function Spinner({ size = 18, strokeWidth = 3, className = '' }: IconProps & { strokeWidth?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" className={`motion-safe:animate-spin ${className}`}>
      <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeOpacity="0.3" strokeWidth={strokeWidth} />
      <path d="M21 12a9 9 0 0 0-9-9" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" />
    </svg>
  )
}

/** The Zuri_V mark (design/brand/logo-mark-small.svg): three offset frames. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" aria-hidden="true" className={className}>
      <rect x="8" y="10" width="34" height="26" rx="4" fill="none" stroke="#1A1916" strokeOpacity="0.28" strokeWidth="5" />
      <rect x="16" y="20" width="34" height="26" rx="4" fill="#FFFFFF" stroke="#1A1916" strokeWidth="5" />
      <rect x="24" y="30" width="34" height="26" rx="4" fill="#D9472B" />
    </svg>
  )
}

/** Greyed-out mark for the empty result box (sits on the paper background). */
export function GhostMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" aria-hidden="true" className={className}>
      <rect x="8" y="10" width="34" height="26" rx="4" fill="none" stroke="#B5AFA5" strokeOpacity="0.6" strokeWidth="3.5" />
      <rect x="16" y="20" width="34" height="26" rx="4" fill="#F6F4F0" stroke="#B5AFA5" strokeWidth="3.5" />
      <rect x="24" y="30" width="34" height="26" rx="4" fill="#D3CFC7" />
    </svg>
  )
}
