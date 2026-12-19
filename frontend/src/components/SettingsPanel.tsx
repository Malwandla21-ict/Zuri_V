import type { CSSProperties, ReactNode } from 'react'
import type { Capabilities, ImageEditCapabilities, QualityOption } from '../lib/api'
import { EDIT_GPU_SECONDS, estimateGpuSeconds, outputSize } from '../lib/estimate'
import { formatSeconds } from '../lib/format'
import { ChevronIcon } from './icons'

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
  const summary = [formatSeconds(duration), selectedQuality?.label, caps.supports_seed && seed ? `seed ${seed}` : null]
    .filter(Boolean)
    .join(' · ')

  const range = caps.max_duration - caps.min_duration
  const fill = range > 0 ? ((duration - caps.min_duration) / range) * 100 : 100

  return (
    <details open={open} onToggle={(e) => onToggle(e.currentTarget.open)} className="rounded-box border border-line">
      <summary className="flex h-[52px] cursor-pointer items-center justify-between gap-3 rounded-box px-3.5 lg:h-12">
        <span className="flex min-w-0 items-baseline gap-2">
          <span className="text-[15px] font-semibold">Settings</span>
          <span className="truncate text-sm text-muted tabular-nums">{summary}</span>
        </span>
        <ChevronIcon up={open} size={20} className="shrink-0 text-muted" />
      </summary>

      <div className="flex flex-col gap-5 border-t border-line px-3.5 py-4">
        {caps.qualities.length > 0 && (
          <fieldset className="min-w-0">
            <legend className="mb-2 text-sm font-semibold">Quality</legend>
            <div className="grid grid-cols-2 gap-2">
              {caps.qualities.map((option) => (
                <QualityCard
                  key={option.id}
                  option={option}
                  checked={quality === option.id}
                  disabled={disabled}
                  onChange={() => onQualityChange(option.id)}
                />
              ))}
            </div>
          </fieldset>
        )}

        <div className="flex flex-col gap-2">
          <div className="flex items-baseline justify-between">
            <label htmlFor="duration" className="text-sm font-semibold">
              Length
            </label>
            <span className="text-[15px] font-semibold tabular-nums">{formatSeconds(duration)}</span>
          </div>
          <input
            id="duration"
            type="range"
            min={caps.min_duration}
            max={caps.max_duration}
            step={caps.duration_step}
            value={duration}
            disabled={disabled}
            onChange={(e) => onDurationChange(Number(e.target.value))}
            className="zv-range"
            style={{ '--fill': `${fill}%` } as CSSProperties}
          />
          <div className="flex justify-between text-xs text-muted tabular-nums" aria-hidden="true">
            <span>{formatSeconds(caps.min_duration)}</span>
            <span>{formatSeconds(caps.max_duration)}</span>
          </div>
          <p className="text-sm text-muted">
            <CostNote caps={caps} duration={duration} pricePerSecond={selectedQuality?.usd_per_second ?? null} imageSize={imageSize} />
          </p>
        </div>

        {caps.supports_seed && (
          <SeedField seed={seed} onChange={onSeedChange} disabled={disabled}>
            Same photo, prompt and seed give the same video. Leave empty for random.
          </SeedField>
        )}
      </div>
    </details>
  )
}

function SeedField({
  seed,
  onChange,
  disabled,
  children,
}: {
  seed: string
  onChange: (seed: string) => void
  disabled?: boolean
  /** The helper text under the field. */
  children: ReactNode
}) {
  return (
    <div className="flex flex-col gap-2">
      <label htmlFor="seed" className="text-sm font-semibold">
        Seed <span className="font-normal text-muted">(optional)</span>
      </label>
      <input
        id="seed"
        type="number"
        inputMode="numeric"
        min={0}
        max={MAX_SEED}
        placeholder="Random"
        value={seed}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        className="h-11 w-full rounded-field border border-line-strong bg-surface px-3.5 text-base tabular-nums focus:border-ink focus:outline-3 focus:outline-offset-0 focus:outline-line disabled:border-line disabled:bg-paper-2 disabled:text-muted lg:text-[15px]"
      />
      <p className="text-[13px] text-muted">{children}</p>
    </div>
  )
}

function QualityCard({
  option,
  checked,
  disabled,
  onChange,
}: {
  option: QualityOption
  checked: boolean
  disabled?: boolean
  onChange: () => void
}) {
  // Backend labels look like "Draft · 720p": the name, then the details.
  const [name, ...rest] = option.label.split(' · ')
  const details = [...rest, priceLabel(option)].filter(Boolean).join(' · ')

  return (
    <label
      className={`flex min-h-16 gap-2.5 rounded-field border-[1.5px] p-3 ${
        checked ? 'border-ink bg-paper-2' : 'border-line bg-surface'
      } ${disabled ? 'cursor-not-allowed opacity-45' : 'cursor-pointer'}`}
    >
      <input
        type="radio"
        name="quality"
        value={option.id}
        checked={checked}
        disabled={disabled}
        onChange={onChange}
        className="mt-0.5 size-[18px] shrink-0 accent-ink"
      />
      <span className="flex min-w-0 flex-col gap-0.5">
        <span className="text-[15px] font-semibold">{name}</span>
        {details && <span className="text-[13px] text-muted">{details}</span>}
      </span>
    </label>
  )
}

/** "$0.02/s" for video qualities, "$0.04/image" for image-edit qualities. */
function priceLabel(option: QualityOption): string | null {
  if (option.usd_per_second !== null) return `$${option.usd_per_second.toFixed(2)}/s`
  if (option.usd_per_image !== null) return `$${option.usd_per_image.toFixed(2)}/image`
  return null
}

interface EditProps {
  caps: ImageEditCapabilities
  open: boolean
  onToggle: (open: boolean) => void
  quality: string | null
  onQualityChange: (quality: string) => void
  seed: string
  onSeedChange: (seed: string) => void
  disabled?: boolean
}

/** Settings for Edit image mode: quality (and its price) and seed, from GET /api/health image_edit. */
export function EditSettingsPanel({
  caps,
  open,
  onToggle,
  quality,
  onQualityChange,
  seed,
  onSeedChange,
  disabled,
}: EditProps) {
  const selected = caps.qualities.find((q) => q.id === quality)
  const price = selected?.usd_per_image ?? null
  const summary = [
    selected ? selected.label.split(' · ')[0] : 'Free',
    price !== null ? `$${price.toFixed(2)}` : null,
    caps.supports_seed && seed ? `seed ${seed}` : null,
  ]

  return (
    <details open={open} onToggle={(e) => onToggle(e.currentTarget.open)} className="rounded-box border border-line">
      <summary className="flex h-[52px] cursor-pointer items-center justify-between gap-3 rounded-box px-3.5 lg:h-12">
        <span className="flex min-w-0 items-baseline gap-2">
          <span className="text-[15px] font-semibold">Settings</span>
          <span className="truncate text-sm text-muted tabular-nums">{summary.filter(Boolean).join(' · ')}</span>
        </span>
        <ChevronIcon up={open} size={20} className="shrink-0 text-muted" />
      </summary>

      <div className="flex flex-col gap-5 border-t border-line px-3.5 py-4">
        {caps.qualities.length > 0 && (
          <fieldset className="min-w-0">
            <legend className="mb-2 text-sm font-semibold">Quality</legend>
            <div className="grid grid-cols-2 gap-2">
              {caps.qualities.map((option) => (
                <QualityCard
                  key={option.id}
                  option={option}
                  checked={quality === option.id}
                  disabled={disabled}
                  onChange={() => onQualityChange(option.id)}
                />
              ))}
            </div>
          </fieldset>
        )}
        <p className="text-sm text-muted">
          <EditCostNote caps={caps} price={price} />
        </p>

        {caps.supports_seed && (
          <SeedField seed={seed} onChange={onSeedChange} disabled={disabled}>
            Keep the photo and seed, and change only the wording to compare prompts. Leave empty for random.
          </SeedField>
        )}
      </div>
    </details>
  )
}

function EditCostNote({ caps, price }: { caps: ImageEditCapabilities; price: number | null }) {
  const amount = 'font-semibold text-ink'
  if (caps.cost_basis === 'usd' && price !== null) {
    return (
      <>
        Costs about <strong className={amount}>${price.toFixed(2)}</strong> per edited image
      </>
    )
  }
  if (caps.cost_basis === 'gpu_quota') {
    return (
      <>
        Reserves about <strong className={amount}>{EDIT_GPU_SECONDS} s</strong> of free GPU quota per edit
      </>
    )
  }
  return <>Free (mock provider returns your image unchanged).</>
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
  const amount = 'font-semibold text-ink'
  if (caps.cost_basis === 'usd' && pricePerSecond !== null) {
    return (
      <>
        Costs about <strong className={amount}>${(pricePerSecond * duration).toFixed(2)}</strong>
        {caps.has_audio && ' · includes sound'}
      </>
    )
  }
  if (caps.cost_basis === 'usd') {
    // No per-second price: your own GPU, billed by the hour while it's on.
    return <>Uses your GPU time{caps.has_audio && ' · includes sound'}</>
  }
  if (caps.cost_basis === 'gpu_quota') {
    const size = imageSize ? outputSize(imageSize.width, imageSize.height) : null
    return (
      <>
        Reserves about <strong className={amount}>{estimateGpuSeconds(duration, imageSize?.width, imageSize?.height)} s</strong>{' '}
        of free GPU quota
        {size && ` · output ${size.width}×${size.height}`}
      </>
    )
  }
  return <>Free (mock provider returns a sample clip).</>
}
