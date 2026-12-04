export type Mode = 'video' | 'edit'

const MODES: { id: Mode; label: string }[] = [
  { id: 'video', label: 'Animate' },
  { id: 'edit', label: 'Edit image' },
]

interface Props {
  mode: Mode
  onChange: (mode: Mode) => void
  disabled?: boolean
}

/** Two-way switch at the top of the form: make a video, or edit the photo. Real radios, so arrow keys work. */
export function ModeSwitch({ mode, onChange, disabled }: Props) {
  return (
    <fieldset className="grid grid-cols-2 gap-1 rounded-box border border-line bg-paper-2 p-1">
      <legend className="sr-only">What to make</legend>
      {MODES.map((option) => {
        const checked = option.id === mode
        return (
          <label
            key={option.id}
            className={`flex h-10 items-center justify-center rounded-field text-[15px] has-focus-visible:outline-2 has-focus-visible:outline-ink pointer-coarse:h-11 ${
              checked ? 'border border-line-strong bg-surface font-semibold text-ink' : 'font-medium text-muted'
            } ${disabled ? 'cursor-not-allowed opacity-45' : 'cursor-pointer hover:text-ink'}`}
          >
            <input
              type="radio"
              name="mode"
              value={option.id}
              checked={checked}
              disabled={disabled}
              onChange={() => onChange(option.id)}
              className="sr-only"
            />
            {option.label}
          </label>
        )
      })}
    </fieldset>
  )
}
