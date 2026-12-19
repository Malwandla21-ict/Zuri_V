import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import type { GpuStatus, JobCreated, UploadProgress } from '../lib/api'
import { formatBytes, VIDEO_TYPES } from '../lib/format'
import { card, cardHeading, primaryButton, secondaryButton } from '../lib/ui'
import { ClipRange, type ClipHandle } from './ClipRange'
import { FieldError } from './FieldError'
import { GpuCard } from './GpuCard'
import { PartPlayer } from './PartPlayer'
import { Spinner } from './icons'
import { DropBox } from './ReplaceForm'

type Target = 720 | 1080

/** The longest part one upscale takes (gpu_upscale.MAX_SECONDS). */
const MAX_SECONDS = 30

interface Props {
  modeSwitch: ReactNode
  gpu: { status: GpuStatus | null; error: string | null; pending: boolean; start: () => void; stop: () => void }
  busy: boolean
  hidden: boolean
  /** Starts the job and follows it in the Result card. Returns an error message, or null. */
  onSubmit: (upload: File, start: (onProgress: UploadProgress) => Promise<JobCreated>) => Promise<string | null>
  upscale: (
    video: File,
    target: Target,
    startSeconds: number,
    seconds: number | undefined,
    onProgress: UploadProgress,
  ) => Promise<JobCreated>
}

interface Picked {
  file: File
  url: string
  width: number | null
  height: number | null
  duration: number | null
  /** The part to upscale, in seconds (set once the browser has read the video). */
  start: number
  end: number | null
}

const TARGETS: { id: Target; label: string; detail: string }[] = [
  { id: 720, label: '720p', detail: 'HD · quicker' },
  { id: 1080, label: '1080p', detail: 'Full HD · most detail' },
]

/** Upscale tab: any video, made bigger and sharper by SeedVR2 7B on your GPU. */
export function UpscaleForm({ modeSwitch, gpu, busy, hidden, onSubmit, upscale }: Props) {
  const [video, setVideo] = useState<Picked | null>(null)
  const [target, setTarget] = useState<Target>(1080)
  const [error, setError] = useState<string | null>(null)
  const [seek, setSeek] = useState<{ at: number } | null>(null)
  const [playhead, setPlayhead] = useState<number | null>(null)

  useEffect(() => () => {
    if (video) URL.revokeObjectURL(video.url)
  }, [video])

  const ready = gpu.status?.state === 'ready'
  const short = video?.width && video.height ? Math.min(video.width, video.height) : null
  const alreadyBig = short !== null && short >= target

  function pick(file: File | undefined) {
    setError(null)
    if (!file) return
    if (!VIDEO_TYPES.includes(file.type)) return setError('Use an MP4, MOV, WebM or MKV video.')
    setVideo({ file, url: URL.createObjectURL(file), width: null, height: null, duration: null, start: 0, end: null })
  }

  /** Move the part; the preview jumps to the handle you moved (the last second, for End). */
  function movePart(start: number, end: number, moved: ClipHandle) {
    setVideo((v) => (v ? { ...v, start, end } : v))
    setSeek({ at: moved === 'start' ? start : Math.max(start, end - 1) })
  }

  const partLength = video?.end != null ? video.end - video.start : null

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!video) return setError('Choose a video first.')
    setError(await onSubmit(video.file, (onProgress) => upscale(video.file, target, video.start, partLength ?? undefined, onProgress)))
  }

  return (
    <form noValidate hidden={hidden} onSubmit={submit} aria-busy={busy} className={`${card} flex flex-col gap-5 lg:sticky lg:top-6`}>
      <h2 className={cardHeading}>Upscale a video</h2>
      {modeSwitch}

      <GpuCard status={gpu.status} error={gpu.error} pending={gpu.pending} onStart={gpu.start} onStop={gpu.stop} />

      <div className="flex flex-col gap-2">
        <span className="text-sm font-semibold">Video</span>
        {video ? (
          <div className="overflow-hidden rounded-box border border-line">
            <PartPlayer
              src={video.url}
              start={video.start}
              end={video.end}
              seek={seek}
              onTime={setPlayhead}
              onLoadedMetadata={(e) => {
                const el = e.currentTarget
                const duration = Number.isFinite(el.duration) ? el.duration : null
                setVideo((v) =>
                  v
                    ? {
                        ...v,
                        width: el.videoWidth,
                        height: el.videoHeight,
                        duration,
                        start: 0,
                        end: duration === null ? null : Math.round(Math.min(duration, MAX_SECONDS) * 10) / 10,
                      }
                    : v,
                )
              }}
            />
            <div className="flex items-center justify-between gap-3 border-t border-line px-3 py-2.5">
              <span className="flex min-w-0 flex-col gap-0.5">
                <span className="truncate text-sm font-medium" title={video.file.name}>
                  {video.file.name}
                </span>
                <span className="truncate text-[13px] text-muted tabular-nums">
                  {short !== null && `${short}p · `}
                  {video.duration !== null && `${video.duration.toFixed(1)} s · `}
                  {formatBytes(video.file.size)}
                </span>
              </span>
              <button type="button" disabled={busy} onClick={() => setVideo(null)} className={`${secondaryButton} h-10 pointer-coarse:h-11`}>
                Remove
              </button>
            </div>
          </div>
        ) : (
          <DropBox
            id="upscale-video"
            accept={VIDEO_TYPES.join(',')}
            disabled={busy}
            onFile={pick}
            title="Drop a video here or choose a file"
            touchTitle="Tap to choose a video"
            detail="MP4, MOV, WebM or MKV · any length: you pick up to 30 s of it"
          />
        )}
        {video && video.duration !== null && video.end !== null && (
          <ClipRange
            id="upscale-part"
            duration={video.duration}
            start={video.start}
            end={video.end}
            minLength={Math.min(1, video.duration)}
            maxLength={MAX_SECONDS}
            disabled={busy}
            playhead={playhead}
            onChange={movePart}
          />
        )}
      </div>

      <fieldset className="flex flex-col gap-2" disabled={busy}>
        <legend className="mb-2 text-sm font-semibold">Make it</legend>
        <div className="grid grid-cols-2 gap-2">
          {TARGETS.map((option) => (
            <label
              key={option.id}
              className="flex cursor-pointer flex-col gap-0.5 rounded-box border border-line-strong px-3.5 py-3 has-checked:border-ink has-checked:bg-paper-2 has-checked:outline-1 has-checked:outline-ink"
            >
              <input
                type="radio"
                name="upscale-target"
                value={option.id}
                checked={target === option.id}
                onChange={() => setTarget(option.id)}
                className="sr-only"
              />
              <span className="text-[15px] font-semibold">{option.label}</span>
              <span className="text-[13px] text-muted">{option.detail}</span>
            </label>
          ))}
        </div>
        {alreadyBig && <p className="text-[13px] text-muted">This video is already {short}p. Pick a bigger size.</p>}
      </fieldset>

      <p className="text-[13px] text-muted">
        SeedVR2 7B redraws fine detail (skin, hair, fabric) instead of just enlarging the picture. The sound and frame rate
        stay the same (above 30 fps it comes down to 30). A 10 s part takes about 2-4 minutes.
      </p>

      {error && <FieldError>{error}</FieldError>}

      <button
        type="submit"
        disabled={busy || !ready || !video || alreadyBig}
        className={`${primaryButton} h-12 text-base disabled:cursor-not-allowed disabled:bg-line disabled:text-faint`}
      >
        {busy && <Spinner size={18} />}
        Upscale
      </button>
      {!ready && <p className="-mt-2 text-center text-[13px] text-muted">Start the GPU and wait until it says ready.</p>}
    </form>
  )
}
