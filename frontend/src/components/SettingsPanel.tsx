import { estimateGpuSeconds, outputSize } from '../lib/estimate'

const MAX_SEED = 2147483647

interface Props {
  open: boolean
  onToggle: (open: boolean) => void
  duration: number
  onDurationChange: (seconds: number) => void
  seed: string
  onSeedChange: (seed: string) => void
  imageSize: { width: number; height: number } | null
  disabled?: boolean
}

export function SettingsPanel({
  open,
  onToggle,
  duration,
  onDurationChange,
  seed,
  onSeedChange,
  imageSize,
  disabled,
}: Props) {
  const gpuSeconds = estimateGpuSeconds(duration, imageSize?.width, imageSize?.height)
  const size = imageSize ? outputSize(imageSize.width, imageSize.height) : null

  return (
    <details open={open} onToggle={(e) => onToggle(e.currentTarget.open)} className="rounded-md border border-zinc-300">
      <summary className="cursor-pointer px-3 py-2 text-sm">
        Settings <span className="text-zinc-500">· {duration.toFixed(1)} s{seed ? ` · seed ${seed}` : ''}</span>
      </summary>

      <div className="space-y-4 border-t border-zinc-300 px-3 py-3 text-sm">
        <div>
          <label htmlFor="duration" className="flex justify-between">
            <span>Length</span>
            <span className="tabular-nums">{duration.toFixed(1)} s</span>
          </label>
          <input
            id="duration"
            type="range"
            min={1}
            max={5}
            step={0.5}
            value={duration}
            disabled={disabled}
            onChange={(e) => onDurationChange(Number(e.target.value))}
            className="mt-1 w-full accent-zinc-900"
          />
          <p className="text-zinc-500">
            Reserves about {gpuSeconds} s of free GPU quota
            {size ? ` · output ${size.width}×${size.height}` : ''}.
          </p>
        </div>

        <div>
          <label htmlFor="seed">Seed</label>
          <input
            id="seed"
            type="number"
            min={0}
            max={MAX_SEED}
            placeholder="Random"
            value={seed}
            disabled={disabled}
            onChange={(e) => onSeedChange(e.target.value)}
            className="mt-1 block w-full rounded-md border border-zinc-300 px-3 py-1.5 tabular-nums"
          />
          <p className="mt-1 text-zinc-500">Same image, prompt and seed give the same video.</p>
        </div>
      </div>
    </details>
  )
}
