import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { ApiError, extendJob, mediaUrl, smoothJob, upscaleJob, type Job, type Provider, type Tools } from '../lib/api'
import { formatSeconds } from '../lib/format'
import { lengthOptions } from '../lib/tools'
import { secondaryButton } from '../lib/ui'
import { FieldError } from './FieldError'
import { ExpandIcon, ExtendIcon, Spinner, WaveIcon } from './icons'

type Tool = 'upscale' | 'smooth' | 'extend'

interface Props {
  job: Job
  tools: Tools | null
  /** The model that made the job, if it's still on offer (Extend uses it again). */
  provider: Provider | undefined
  /** Free Hugging Face GPU seconds left today, when known. */
  gpuLeft: number | null
  /** A tool job has started: show and follow it. */
  onStarted: (jobId: string) => void
}

const toolButton = `${secondaryButton} h-9 pointer-coarse:h-11`

/** "Improve" row under a finished result: Upscale, Smooth, Extend. Each opens a short panel to confirm. */
export function JobTools({ job, tools, provider, gpuLeft, onStarted }: Props) {
  const [open, setOpen] = useState<Tool | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const videoSize = useVideoSize(job.kind === 'video' ? job.video_url : null)

  if (!tools) return null
  const isVideo = job.kind === 'video'
  // Videos that are already as big as the upscaler makes them (e.g. Grok's 720p and 1080p) get no Upscale.
  const canUpscale =
    tools.upscale !== null &&
    (!isVideo ||
      (videoSize !== 'loading' &&
        (videoSize === null || Math.min(videoSize.width, videoSize.height) < tools.upscale.video_short_side)))
  const offered: Tool[] = [
    ...(canUpscale ? (['upscale'] as const) : []),
    ...(isVideo && tools.smooth ? (['smooth'] as const) : []),
    ...(isVideo && tools.extend && provider ? (['extend'] as const) : []),
  ]
  if (offered.length === 0) return null

  async function start(action: () => Promise<{ job_id: string }>) {
    setBusy(true)
    setError(null)
    try {
      const { job_id } = await action()
      setOpen(null)
      onStarted(job_id)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  function toggle(tool: Tool) {
    setError(null)
    setOpen((current) => (current === tool ? null : tool))
  }

  const labels: Record<Tool, { text: string; icon: ReactNode }> = {
    upscale: { text: 'Upscale', icon: <ExpandIcon size={16} /> },
    smooth: { text: 'Smooth', icon: <WaveIcon size={16} /> },
    extend: { text: 'Extend', icon: <ExtendIcon size={16} /> },
  }

  return (
    <div className="flex flex-col gap-2.5 border-t border-line pt-3 lg:pt-4">
      <div className="flex flex-wrap items-center gap-2" role="toolbar" aria-label="Improve">
        <span className="mr-1 text-sm font-semibold text-muted">Improve</span>
        {offered.map((tool) => (
          <button
            key={tool}
            type="button"
            aria-expanded={open === tool}
            onClick={() => toggle(tool)}
            className={`${toolButton} ${open === tool ? 'border-ink' : ''}`}
          >
            {labels[tool].icon}
            {labels[tool].text}
          </button>
        ))}
      </div>

      {open === 'upscale' && tools.upscale && (
        <UpscalePanel
          job={job}
          upscale={tools.upscale}
          gpuLeft={gpuLeft}
          busy={busy}
          onCancel={() => setOpen(null)}
          onStart={() => start(() => upscaleJob(job.id))}
        />
      )}
      {open === 'smooth' && (
        <Panel
          busy={busy}
          action="Smooth"
          onCancel={() => setOpen(null)}
          onStart={() => start(() => smoothJob(job.id))}
        >
          Doubles the frame rate (up to 60 fps) by drawing in-between frames, so motion looks less choppy. Runs on
          this server: free, no GPU time. Fast motion can show small smears.
        </Panel>
      )}
      {open === 'extend' && provider && (
        <ExtendPanel
          job={job}
          provider={provider}
          maxTotal={tools.max_extended_seconds}
          gpuLeft={gpuLeft}
          busy={busy}
          onCancel={() => setOpen(null)}
          onStart={(prompt, seconds) => start(() => extendJob(job.id, prompt, seconds))}
        />
      )}

      {error && <FieldError>{error}</FieldError>}
    </div>
  )
}

/** A video's size, read from its metadata only. 'loading' until known; null if it can't be read. */
function useVideoSize(url: string | null): { width: number; height: number } | 'loading' | null {
  const [size, setSize] = useState<{ url: string; value: { width: number; height: number } | null } | null>(null)
  useEffect(() => {
    if (!url) return
    const video = document.createElement('video')
    video.preload = 'metadata'
    video.onloadedmetadata = () => setSize({ url, value: { width: video.videoWidth, height: video.videoHeight } })
    video.onerror = () => setSize({ url, value: null })
    video.src = mediaUrl(url)
    return () => {
      video.onloadedmetadata = null
      video.onerror = null
      video.removeAttribute('src')
    }
  }, [url])
  if (!url) return null
  return size?.url === url ? size.value : 'loading'
}

function UpscalePanel({
  job,
  upscale,
  gpuLeft,
  busy,
  onCancel,
  onStart,
}: {
  job: Job
  upscale: NonNullable<Tools['upscale']>
  gpuLeft: number | null
  busy: boolean
  onCancel: () => void
  onStart: () => void
}) {
  const isVideo = job.kind === 'video'
  const tooLong = isVideo && job.duration_seconds > upscale.max_video_seconds + 0.1
  const need = upscale.gpu_seconds
  const shortOfGpu = need !== null && gpuLeft !== null && gpuLeft < need

  let problem: string | null = null
  if (tooLong) {
    problem = `Upscaling works on videos up to ${formatSeconds(upscale.max_video_seconds)}; this one is ${formatSeconds(job.duration_seconds)}. Upscale a clip before you extend it.`
  } else if (shortOfGpu) {
    problem = `Needs ${need} s of free GPU time and ${Math.floor(gpuLeft!)} s are left today. It refills about a day after you first used it.`
  }

  const cost = upscale.uses_gpu
    ? 'Runs on your GPU, which must be on: about 1-3 minutes for a short clip.'
    : need !== null
      ? `Uses ${need} s of free GPU time${gpuLeft !== null ? ` (${Math.floor(gpuLeft)} s left today)` : ''}.`
      : 'Free.'

  return (
    <Panel busy={busy} action="Upscale" disabled={problem !== null} onCancel={onCancel} onStart={onStart} problem={problem}>
      {upscale.label} redraws fine detail and makes the {isVideo ? 'video' : 'image'} bigger (
      {isVideo ? upscale.video_size : upscale.image_size}). {cost} The original stays as it is.
    </Panel>
  )
}

function ExtendPanel({
  job,
  provider,
  maxTotal,
  gpuLeft,
  busy,
  onCancel,
  onStart,
}: {
  job: Job
  provider: Provider
  maxTotal: number
  gpuLeft: number | null
  busy: boolean
  onCancel: () => void
  onStart: (prompt: string, seconds: number) => void
}) {
  const caps = provider.capabilities
  const options = lengthOptions(caps.min_duration, caps.max_duration, caps.duration_step)
  const [prompt, setPrompt] = useState('')
  const [seconds, setSeconds] = useState(caps.default_duration)
  const room = maxTotal - job.duration_seconds
  const tooLong = job.duration_seconds + seconds > maxTotal + 0.5

  const quality = caps.qualities.find((q) => q.id === job.quality) ?? caps.qualities[0]
  let cost = 'Free.'
  if (caps.cost_basis === 'usd' && quality?.usd_per_second) cost = `Costs about $${(quality.usd_per_second * seconds).toFixed(2)}.`
  else if (caps.cost_basis === 'gpu_quota') cost = `Uses free GPU time${gpuLeft !== null ? ` (${Math.floor(gpuLeft)} s left today)` : ''}.`

  function submit(event: FormEvent) {
    event.preventDefault()
    if (prompt.trim()) onStart(prompt.trim(), seconds)
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-3 rounded-box border border-line bg-paper p-3">
      <p className="text-sm leading-[1.45] text-muted">
        A new clip starts on this video's last frame, made with {provider.label}, and is joined on. {cost} Total length up to{' '}
        {maxTotal} s.
      </p>
      <label className="flex flex-col gap-1.5">
        <span className="text-sm font-semibold">What happens next?</span>
        <textarea
          autoFocus
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          maxLength={500}
          rows={2}
          placeholder="The camera keeps moving as she walks out of the door"
          className="min-h-[64px] w-full resize-y rounded-field border border-line-strong bg-surface px-3 py-2 text-base focus:border-ink focus:outline-3 focus:outline-offset-0 focus:outline-line lg:text-sm"
        />
      </label>
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <label className="flex items-center gap-2 text-sm">
          <span className="font-semibold">Add</span>
          <select
            value={seconds}
            onChange={(e) => setSeconds(Number(e.target.value))}
            className="h-9 rounded-field border border-line-strong bg-surface px-2 text-sm pointer-coarse:h-11"
          >
            {options.map((value) => (
              <option key={value} value={value}>
                {formatSeconds(value)}
              </option>
            ))}
          </select>
          <span className="text-muted tabular-nums">
            → {formatSeconds(Math.round((job.duration_seconds + seconds) * 10) / 10)}
          </span>
        </label>
        <Buttons
          busy={busy}
          action="Extend"
          disabled={!prompt.trim() || tooLong}
          onCancel={onCancel}
          submit
        />
      </div>
      {tooLong && (
        <p className="text-sm text-danger-ink">
          {room > 0.5 ? `Only ${formatSeconds(Math.floor(room))} more fits.` : `This video is already at the ${maxTotal} s limit.`}
        </p>
      )}
    </form>
  )
}

function Panel({
  children,
  busy,
  action,
  disabled = false,
  problem = null,
  onCancel,
  onStart,
}: {
  children: ReactNode
  busy: boolean
  action: string
  disabled?: boolean
  problem?: string | null
  onCancel: () => void
  onStart: () => void
}) {
  return (
    <div className="flex flex-col gap-2.5 rounded-box border border-line bg-paper p-3">
      <p className="text-sm leading-[1.45] text-muted">{children}</p>
      {problem && <p className="text-sm leading-[1.45] text-danger-ink">{problem}</p>}
      <div className="flex justify-end">
        <Buttons busy={busy} action={action} disabled={disabled} onCancel={onCancel} onStart={onStart} />
      </div>
    </div>
  )
}

function Buttons({
  busy,
  action,
  disabled,
  onCancel,
  onStart,
  submit = false,
}: {
  busy: boolean
  action: string
  disabled: boolean
  onCancel: () => void
  onStart?: () => void
  submit?: boolean
}) {
  return (
    <div className="flex gap-2">
      <button type="button" onClick={onCancel} className={`${toolButton} flex-1 sm:flex-none`}>
        Cancel
      </button>
      <button
        type={submit ? 'submit' : 'button'}
        onClick={submit ? undefined : onStart}
        disabled={busy || disabled}
        className="inline-flex h-9 flex-1 items-center justify-center gap-1.5 rounded-field bg-ink px-4 text-sm font-semibold text-white hover:bg-ink-hover disabled:cursor-not-allowed disabled:opacity-45 pointer-coarse:h-11 sm:flex-none"
      >
        {busy && <Spinner size={16} />}
        {action}
      </button>
    </div>
  )
}
