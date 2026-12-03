import type { Capabilities } from '../lib/api'
import { estimateGpuSeconds, outputSize } from '../lib/estimate'

const MAX_SEED = 2147483647

interface Props {
  caps: Capabilities
  open: boolean
  onToggle: (open: boolean) => void
  duration: number
  onDurationChange: (seconds: number) => void
  quality: string | null
  onQualityChange: (quality: string) => void
  seed: string
  onSeedChange: (seed: string) => void
  imageSize: { width: number; height: number } | null
  disabled?: boolean
}

/** Controls built from what the active provider supports (GET /api/health). */
export function SettingsPanel({
  caps,
  open,
  onToggle,
  duration,
  onDurationChange,
  quality,
  onQualityChange,
  seed,
  onSeedChange,
  imageSize,
  disabled,
}: Props) {
  const selectedQuality = caps.qualities.find((q) => q.id === quality)
  const summary = [`${formatSeconds(duration)}`, selectedQuality?.label, caps.supports_seed && seed ? `seed ${seed}` : null]
    .filter(Boolean)
    .join(' · ')

  return (
    <details open={open} onToggle={(e) => onToggle(e.currentTarget.open)} className="rounded-md border border-zinc-300">
      <summary className="cursor-pointer px-3 py-2 text-sm">
        Settings <span className="text-zinc-500">· {summary}</span>
      </summary>

      <div className="space-y-4 border-t border-zinc-300 px-3 py-3 text-sm">
        {caps.qualities.length > 0 && (
          <fieldset>
            <legend>Quality</legend>
            <div className="mt-1 flex flex-wrap gap-x-5 gap-y-1">
              {caps.qualities.map((option) => (
                <label key={option.id} className="flex items-center gap-2">
                  <input
                    type="radio"
                    name="quality"
                    value={option.id}
                    checked={quality === option.id}
                    disabled={disabled}
                    onChange={() => onQualityChange(option.id)}
                    className="accent-zinc-900"
                  />
                  {option.label}
                  {option.usd_per_second !== null && (
                    <span className="text-zinc-500">${option.usd_per_second.toFixed(2)}/s</span>
                  )}
                </label>
              ))}
            </div>
          </fieldset>
        )}

        <div>
          <label htmlFor="duration" className="flex justify-between">
            <span>Length</span>
            <span className="tabular-nums">{formatSeconds(duration)}</span>
          </label>
          <input
            id="duration"
            type="range"
            min={caps.min_duration}
            max={caps.max_duration}
            step={caps.duration_step}
            value={duration}
            disabled={disabled}
            onChange={(e) => onDurationChange(Number(e.target.value))}
            className="mt-1 w-full accent-zinc-900"
          />
          <p className="text-zinc-500">
            <CostNote caps={caps} duration={duration} pricePerSecond={selectedQuality?.usd_per_second ?? null} imageSize={imageSize} />
          </p>
        </div>

        {caps.supports_seed && (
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
        )}
      </div>
    </details>
  )
}

function CostNote({
  caps,
  duration,
  pricePerSecond,
  imageSize,
}: {
  caps: Capabilities
  duration: number
  pricePerSecond: number | null
  imageSize: { width: number; height: number } | null
}) {
  if (caps.cost_basis === 'usd' && pricePerSecond !== null) {
    return (
      <>
        Costs about ${(pricePerSecond * duration).toFixed(2)}
        {caps.has_audio && ' · includes sound'}.
      </>
    )
  }
  if (caps.cost_basis === 'gpu_quota') {
    const size = imageSize ? outputSize(imageSize.width, imageSize.height) : null
    return (
      <>
        Reserves about {estimateGpuSeconds(duration, imageSize?.width, imageSize?.height)} s of free GPU quota
        {size && ` · output ${size.width}×${size.height}`}.
      </>
    )
  }
  return <>Free (mock provider returns a sample clip).</>
}

function formatSeconds(seconds: number): string {
  return `${Number.isInteger(seconds) ? seconds : seconds.toFixed(1)} s`
}
