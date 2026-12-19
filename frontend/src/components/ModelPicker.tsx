import type { Provider } from '../lib/api'
import { formatSeconds } from '../lib/format'
import { modelLabel } from '../lib/models'
import { ChevronIcon } from './icons'
import type { Mode } from './ModeSwitch'

interface Props {
  /** The providers that can do the current mode. */
  providers: Provider[]
  selected: Provider
  mode: Mode
  onChange: (id: string) => void
  disabled?: boolean
}

/** The "Model" menu: which AI service makes the video or edit. Only shown when there's a choice. */
export function ModelPicker({ providers, selected, mode, onChange, disabled }: Props) {
  return (
    <div className="flex flex-col gap-2">
      <label htmlFor="model" className="text-sm font-semibold">
        Model
      </label>
      <div className="relative">
        <select
          id="model"
          value={selected.id}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
          className="h-11 w-full cursor-pointer appearance-none rounded-field border border-line-strong bg-surface pr-10 pl-3.5 text-base focus:border-ink focus:outline-3 focus:outline-offset-0 focus:outline-line disabled:cursor-not-allowed disabled:border-line disabled:bg-paper-2 disabled:text-muted lg:text-[15px]"
        >
          {providers.map((provider) => (
            <option key={provider.id} value={provider.id}>
              {modelLabel(provider, mode)}
            </option>
          ))}
        </select>
        <ChevronIcon
          up={false}
          size={20}
          className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 text-muted"
        />
      </div>
      <p className="text-[13px] text-muted">{modelSummary(selected, mode)}</p>
    </div>
  )
}

/** One line on what a model costs and can do, e.g. "From $0.02/s · up to 15 s · with sound". */
function modelSummary(provider: Provider, mode: Mode): string {
  if (mode === 'edit') {
    const edit = provider.image_edit
    const prices = edit?.qualities.map((q) => q.usd_per_image).filter((p): p is number => p !== null) ?? []
    if (edit?.cost_basis === 'usd' && prices.length) return `From $${Math.min(...prices).toFixed(2)} per image`
    if (edit?.cost_basis === 'gpu_quota') return 'Free daily GPU quota · shared with Wan videos'
    return 'Free · returns your image unchanged'
  }

  const caps = provider.capabilities
  const prices = caps.qualities.map((q) => q.usd_per_second).filter((p): p is number => p !== null)
  let cost = 'Free · returns a sample clip'
  if (caps.cost_basis === 'usd' && prices.length) cost = `From $${Math.min(...prices).toFixed(2)}/s`
  else if (caps.cost_basis === 'usd') cost = 'Your rented GPU · billed by the hour'
  else if (caps.cost_basis === 'gpu_quota') cost = 'Free daily GPU quota'
  return [cost, `up to ${formatSeconds(caps.max_duration)}`, caps.has_audio ? 'with sound' : null].filter(Boolean).join(' · ')
}
