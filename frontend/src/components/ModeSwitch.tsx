/** The modes that pick a model from the Model menu. */
export type Mode = 'video' | 'edit'
/** Every tab of the form: the model modes plus Replace character and Upscale. */
export type FormMode = Mode | 'replace' | 'upscale'

const MODES: { id: FormMode; label: string }[] = [
  { id: 'video', label: 'Animate' },
  { id: 'edit', label: 'Edit image' },
  { id: 'replace', label: 'Replace' },
  { id: 'upscale', label: 'Upscale' },
]

interface Props {
  mode: FormMode
  /** The modes on offer (Edit and Replace depend on what's set up). */
  available: FormMode[]
  onChange: (mode: FormMode) => void
  disabled?: boolean
}

/** Switch at the top of the form: make a video, edit the photo, or replace a character. Real radios, so arrow keys work. */
export function ModeSwitch({ mode, available, onChange, disabled }: Props) {
  const modes = MODES.filter((option) => available.includes(option.id))
  return (
    <fieldset
      className={`grid gap-1 rounded-box border border-line bg-paper-2 p-1 ${modes.length === 4 ? 'grid-cols-4' : modes.length === 3 ? 'grid-cols-3' : 'grid-cols-2'}`}
    >
      <legend className="sr-only">What to make</legend>
      {modes.map((option) => {
        const checked = option.id === mode
        return (
          <label
            key={option.id}
            className={`flex h-10 items-center justify-center rounded-field ${modes.length === 4 ? 'text-[14px]' : 'text-[15px]'} has-focus-visible:outline-2 has-focus-visible:outline-ink pointer-coarse:h-11 ${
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
