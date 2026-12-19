import { useRef, useState } from 'react'

/**
 * Before / after: the two videos on top of each other, playing in step. Drag the line (or use
 * the arrow keys) to show more of one or the other.
 */
export function CompareVideos({ before, after }: { before: string; after: string }) {
  const [position, setPosition] = useState(50)
  const [playing, setPlaying] = useState(true)
  const [aspect, setAspect] = useState<number | null>(null)
  const beforeRef = useRef<HTMLVideoElement>(null)
  const afterRef = useRef<HTMLVideoElement>(null)

  /** Keep the "before" clip on the same frame as the "after" one. */
  function sync() {
    const a = afterRef.current
    const b = beforeRef.current
    if (a && b && Math.abs(a.currentTime - b.currentTime) > 0.12) b.currentTime = a.currentTime
  }

  function togglePlay() {
    const videos = [afterRef.current, beforeRef.current]
    if (playing) videos.forEach((v) => v?.pause())
    else {
      sync()
      videos.forEach((v) => void v?.play().catch(() => {}))
    }
    setPlaying(!playing)
  }

  const videoClass = 'absolute inset-0 block h-full w-full object-contain'
  return (
    <div className="flex flex-col gap-2">
      <div
        className="relative w-full overflow-hidden rounded-box bg-black"
        style={{ aspectRatio: aspect ?? 16 / 9, maxHeight: '70vh' }}
      >
        <video
          ref={afterRef}
          src={after}
          autoPlay
          muted
          loop
          playsInline
          onLoadedMetadata={(e) => setAspect(e.currentTarget.videoWidth / e.currentTarget.videoHeight || null)}
          onTimeUpdate={sync}
          onSeeked={sync}
          className={videoClass}
        />
        <video
          ref={beforeRef}
          src={before}
          autoPlay
          muted
          loop
          playsInline
          className={videoClass}
          style={{ clipPath: `inset(0 ${100 - position}% 0 0)` }}
        />
        <div className="pointer-events-none absolute inset-y-0 w-0.5 -translate-x-1/2 bg-white/90" style={{ left: `${position}%` }}>
          <span className="absolute top-1/2 left-1/2 flex size-8 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full bg-white text-sm font-bold text-ink shadow">
            ⇆
          </span>
        </div>
        <span className="pointer-events-none absolute top-2 left-2 rounded bg-black/60 px-2 py-0.5 text-xs font-semibold text-white">
          Before
        </span>
        <span className="pointer-events-none absolute top-2 right-2 rounded bg-black/60 px-2 py-0.5 text-xs font-semibold text-white">
          After
        </span>
        <input
          type="range"
          min={0}
          max={100}
          step={0.5}
          value={position}
          onChange={(e) => setPosition(Number(e.target.value))}
          aria-label="Compare: drag left for more of the upscaled video, right for more of the original"
          className="absolute inset-0 h-full w-full cursor-ew-resize opacity-0"
        />
      </div>
      <div className="flex items-center justify-between gap-3">
        <button
          type="button"
          onClick={togglePlay}
          className="h-9 rounded-field border border-line-strong px-3 text-sm font-semibold hover:bg-paper-2"
        >
          {playing ? 'Pause' : 'Play'}
        </button>
        <span className="text-[13px] text-muted">Drag across the video to compare. Full screen shows the detail best.</span>
      </div>
    </div>
  )
}
