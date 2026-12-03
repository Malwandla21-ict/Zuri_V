const MAX_LENGTH = 500

const SUGGESTIONS = [
  'Slow cinematic zoom in, soft light',
  'Gentle wind moves the hair and clothes',
  'The camera slowly orbits around the subject',
  'Clouds drift across the sky, water ripples',
]

interface Props {
  value: string
  disabled?: boolean
  onChange: (value: string) => void
  onSubmitShortcut: () => void
}

export function PromptInput({ value, disabled, onChange, onSubmitShortcut }: Props) {
  return (
    <div>
      <div className="mb-2 flex items-baseline justify-between">
        <label htmlFor="prompt" className="text-sm font-medium text-zinc-200">
          Describe the motion
        </label>
        <span className={`text-xs tabular-nums ${value.length > MAX_LENGTH * 0.9 ? 'text-amber-400' : 'text-zinc-500'}`}>
          {value.length}/{MAX_LENGTH}
        </span>
      </div>
      <textarea
        id="prompt"
        rows={3}
        maxLength={MAX_LENGTH}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) onSubmitShortcut()
        }}
        placeholder="e.g. The person smiles and slowly turns their head"
        className="w-full resize-none rounded-xl border border-zinc-800 bg-zinc-900 px-4 py-3 text-zinc-100 placeholder:text-zinc-500 transition outline-none focus:border-violet-500 focus:ring-2 focus:ring-violet-500/30 disabled:opacity-50"
      />
      <div className="mt-2 flex flex-wrap gap-2">
        {SUGGESTIONS.map((suggestion) => (
          <button
            key={suggestion}
            type="button"
            disabled={disabled}
            onClick={() => onChange(suggestion)}
            className="rounded-full border border-zinc-800 bg-zinc-900 px-3 py-1 text-xs text-zinc-400 transition hover:border-violet-500/50 hover:text-zinc-100 disabled:opacity-40"
          >
            {suggestion}
          </button>
        ))}
      </div>
    </div>
  )
}
