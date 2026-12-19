interface Props {
  value: number
  onChange: (takes: number) => void
  disabled?: boolean
}

const CHOICES = [1, 2, 3, 4]

/** H3: make several versions of the same idea in one press, then keep the best one. */
export function TakesPicker({ value, onChange, disabled }: Props) {
  return (
    <fieldset className="flex flex-col gap-2" disabled={disabled}>
      <legend className="mb-2 text-sm font-semibold">Takes</legend>
      <div className="flex gap-2">
        {CHOICES.map((n) => (
          <label
            key={n}
            className="flex h-10 min-w-12 flex-1 cursor-pointer items-center justify-center rounded-field border border-line-strong text-[15px] has-checked:border-ink has-checked:bg-ink has-checked:text-paper has-disabled:cursor-not-allowed has-disabled:opacity-60"
          >
            <input type="radio" name="takes" value={n} checked={value === n} onChange={() => onChange(n)} className="sr-only" />
            {n}
          </label>
        ))}
      </div>
      <p className="text-[13px] text-muted">
        {value === 1
          ? 'Pros make several takes and keep the best. Each take tries a different variation.'
          : `Makes ${value} versions one after another (about ${value}× the time). Keep the best one from History.`}
      </p>
    </fieldset>
  )
}
