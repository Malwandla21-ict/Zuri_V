/** Shared class lists for the design's buttons and text (see design/DESIGN.md, "Buttons"). */

/** White button with a strong border. Add a height: 44 px on touch screens, 36–40 px with a mouse. */
export const secondaryButton =
  'inline-flex shrink-0 items-center justify-center gap-1.5 rounded-field border border-line-strong bg-surface px-3 text-sm font-semibold text-ink hover:bg-paper-2 disabled:cursor-not-allowed disabled:opacity-45 disabled:hover:bg-surface'

/** Secondary button tinted red, for the offline banner. */
export const dangerSecondaryButton =
  'inline-flex shrink-0 items-center justify-center rounded-field border border-danger-button-line bg-surface px-3.5 text-sm font-semibold text-danger-ink hover:bg-danger-bg'

export const primaryButton =
  'inline-flex items-center justify-center gap-2 rounded-box bg-ink font-semibold text-white hover:bg-ink-hover'

export const cardHeading = 'text-lg font-semibold tracking-[-0.01em]'

export const card = 'rounded-card border border-line bg-surface p-4 lg:p-6'
