import { useState, type FormEvent } from 'react'
import type { Capabilities, CharacterVideoSettings, GpuStatus, VideoAspect } from '../lib/api'
import { primaryButton } from '../lib/ui'
import { FieldError } from './FieldError'
import { GpuCard } from './GpuCard'
import { TakesPicker } from './TakesPicker'
import { Spinner } from './icons'

export interface CharacterVideoProps {
  /** MiniMax H3's video settings (length range, qualities). */
  caps: Capabilities
  gpu: { status: GpuStatus | null; error: string | null; pending: boolean; start: () => void; stop: () => void }
  /** Starts the job and follows it on the Create page. Returns an error message, or null. */
  onStart: (settings: CharacterVideoSettings) => Promise<string | null>
}

const ASPECTS: { id: VideoAspect; label: string }[] = [
  { id: 'portrait', label: 'Portrait 9:16' },
  { id: 'portrait_3_4', label: 'Portrait 3:4' },
  { id: 'square', label: 'Square 1:1' },
  { id: 'landscape', label: 'Landscape 16:9' },
]
const MAX_PROMPT = 2000

const field = 'flex flex-col gap-2'
const label = 'text-sm font-semibold'
const select =
  'h-11 rounded-field border border-line-strong bg-surface px-3 text-base focus:border-ink focus:outline-3 focus:outline-offset-0 focus:outline-line lg:h-10 lg:text-sm'

/**
 * Reference to Video: type a scene and H3 makes it with this character in it,
 * using the character's photos instead of one starting picture.
 */
export function CharacterVideoPanel({ caps, gpu, onStart, photoCount }: CharacterVideoProps & { photoCount: number }) {
  const [prompt, setPrompt] = useState('')
  const [aspect, setAspect] = useState<VideoAspect>('portrait')
  const [duration, setDuration] = useState(caps.default_duration)
  const [quality, setQuality] = useState<string | null>(caps.qualities[0]?.id ?? null)
  const [photos, setPhotos] = useState(Math.min(4, photoCount))
  const [takes, setTakes] = useState(1)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const ready = gpu.status?.state === 'ready'
  const lengths: number[] = []
  for (let s = caps.min_duration; s <= caps.max_duration; s += caps.duration_step || 1) lengths.push(s)

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!prompt.trim()) {
      setError('Describe what happens in the video.')
      return
    }
    setBusy(true)
    setError(await onStart({ prompt: prompt.trim(), durationSeconds: duration, quality, aspect, photos, takes }))
    setBusy(false)
  }

  return (
    <details className="group rounded-box border border-line">
      <summary className="flex min-h-12 cursor-pointer items-center justify-between gap-3 px-3.5 py-2 text-[15px] font-semibold">
        Make a new scene with H3
        <span className="text-sm font-normal text-muted group-open:hidden">from this character's photos</span>
      </summary>
      <form noValidate onSubmit={submit} className="flex flex-col gap-4 border-t border-line px-3.5 py-4">
        <p className="text-sm text-muted">
          H3 builds the whole scene from your words and keeps the character looking like their photos. No starting
          picture needed.
        </p>

        <GpuCard status={gpu.status} error={gpu.error} pending={gpu.pending} onStart={gpu.start} onStop={gpu.stop} />

        <div className={field}>
          <div className="flex items-baseline justify-between">
            <label htmlFor="scene-prompt" className={label}>
              What happens
            </label>
            <span className="text-[13px] text-muted tabular-nums">
              {prompt.length} / {MAX_PROMPT}
            </span>
          </div>
          <textarea
            id="scene-prompt"
            value={prompt}
            maxLength={MAX_PROMPT}
            disabled={busy}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder={'She sits in a café by the window, laughs, then sips her coffee. The camera slowly moves closer.\nSound: quiet café chatter'}
            className="block min-h-28 w-full resize-y rounded-field border border-line-strong bg-surface px-3.5 py-3 text-base leading-[1.45] focus:border-ink focus:outline-3 focus:outline-offset-0 focus:outline-line disabled:bg-paper-2 lg:text-[15px]"
          />
          <p className="text-[13px] text-muted">
            Write it like you'd tell a friend. Add a "Sound:" or "Music:" line to choose the audio.
          </p>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div className={field}>
            <label htmlFor="scene-aspect" className={label}>
              Shape
            </label>
            <select id="scene-aspect" value={aspect} onChange={(e) => setAspect(e.target.value as VideoAspect)} className={select}>
              {ASPECTS.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.label}
                </option>
              ))}
            </select>
          </div>
          <div className={field}>
            <label htmlFor="scene-length" className={label}>
              Length
            </label>
            <select id="scene-length" value={duration} onChange={(e) => setDuration(Number(e.target.value))} className={select}>
              {lengths.map((s) => (
                <option key={s} value={s}>
                  {s} s
                </option>
              ))}
            </select>
          </div>
          {caps.qualities.length > 0 && (
            <div className={field}>
              <label htmlFor="scene-quality" className={label}>
                Quality
              </label>
              <select id="scene-quality" value={quality ?? ''} onChange={(e) => setQuality(e.target.value)} className={select}>
                {caps.qualities.map((q) => (
                  <option key={q.id} value={q.id}>
                    {q.label.split(' · ')[0]}
                  </option>
                ))}
              </select>
            </div>
          )}
          <div className={field}>
            <label htmlFor="scene-photos" className={label}>
              Photos to use
            </label>
            <select id="scene-photos" value={photos} onChange={(e) => setPhotos(Number(e.target.value))} className={select}>
              {Array.from({ length: Math.min(9, photoCount) }, (_, i) => i + 1).map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </div>
        </div>
        <p className="-mt-2 text-[13px] text-muted">
          Zuri picks the main photo first, then different views. More photos keep the look closer but take longer.
        </p>

        <TakesPicker value={takes} onChange={setTakes} disabled={busy} />

        {error && <FieldError>{error}</FieldError>}

        <button
          type="submit"
          disabled={busy || !ready}
          className={`${primaryButton} h-12 text-base disabled:cursor-not-allowed disabled:bg-line disabled:text-faint`}
        >
          {busy && <Spinner size={18} />}
          Make the video
        </button>
        {!ready && <p className="-mt-2 text-center text-[13px] text-muted">Start the GPU and wait until it says ready.</p>}
      </form>
    </details>
  )
}
