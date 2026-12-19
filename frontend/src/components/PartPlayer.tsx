import { useEffect, useRef, useState, type SyntheticEvent } from 'react'

interface Props {
  src: string
  /** The chosen part, in seconds. Until the video's length is known, end is null. */
  start: number
  end: number | null
  /** Jump here (a handle was moved). A new object each time, so the same spot can be asked again. */
  seek?: { at: number } | null
  onLoadedMetadata: (event: SyntheticEvent<HTMLVideoElement>) => void
  onError?: () => void
  /** Where the preview is, so the Start/End track can show it. */
  onTime?: (seconds: number) => void
}

/**
 * The preview of the part you picked: "Play the part" plays from Start to End and round
 * again, so what you see is exactly what gets used. No full-video timeline (that's what the
 * Start/End handles are for), and the sound can be turned on.
 */
export function PartPlayer({ src, start, end, seek, onLoadedMetadata, onError, onTime }: Props) {
  const own = useRef<HTMLVideoElement | null>(null)
  const [playing, setPlaying] = useState(false)
  const [muted, setMuted] = useState(true)
  const [now, setNow] = useState(start)
  const part = useRef({ start, end })
  useEffect(() => {
    part.current = { start, end }
  }, [start, end])

  // While playing, check every frame so the loop turns exactly at End.
  useEffect(() => {
    if (!playing) return
    let frame = 0
    const tick = () => {
      const video = own.current
      if (video) {
        const { start: from, end: to } = part.current
        if (to !== null && (video.currentTime >= to || video.currentTime < from - 0.05)) video.currentTime = from
        setNow(video.currentTime)
        onTime?.(video.currentTime)
      }
      frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [playing, onTime])

  useEffect(() => {
    if (seek && own.current) own.current.currentTime = seek.at
  }, [seek])

  function toggle() {
    const video = own.current
    if (!video) return
    if (!video.paused) return video.pause()
    if (end !== null && (video.currentTime >= end - 0.05 || video.currentTime < start - 0.05)) video.currentTime = start
    void video.play().catch(() => {})
  }

  const shown = Math.min(Math.max(now, start), end ?? now)
  return (
    <div className="flex flex-col bg-black">
      <video
        ref={own}
        key={src}
        src={src}
        muted={muted}
        playsInline
        preload="auto"
        onLoadedMetadata={onLoadedMetadata}
        onError={onError}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={(e) => {
          // End is the video's own end: go round again from Start.
          const video = e.currentTarget
          video.currentTime = part.current.start
          void video.play().catch(() => {})
        }}
        onSeeked={(e) => {
          setNow(e.currentTarget.currentTime)
          onTime?.(e.currentTarget.currentTime)
        }}
        onClick={toggle}
        className="mx-auto block max-h-[260px] w-auto max-w-full cursor-pointer"
      />
      <div className="flex items-center gap-2 bg-ink px-2.5 py-2 text-white">
        <button
          type="button"
          onClick={toggle}
          disabled={end === null}
          className="inline-flex h-9 shrink-0 items-center justify-center gap-1.5 rounded-field bg-white px-3 text-sm font-semibold whitespace-nowrap text-ink disabled:opacity-50"
        >
          <span aria-hidden="true">{playing ? '❚❚' : '▶'}</span>
          {playing ? 'Pause' : 'Play the part'}
        </button>
        <button
          type="button"
          onClick={() => setMuted((m) => !m)}
          aria-pressed={!muted}
          className="h-9 shrink-0 rounded-field border border-white/30 px-2.5 text-sm font-semibold whitespace-nowrap hover:bg-white/10"
        >
          {muted ? 'Sound off' : 'Sound on'}
        </button>
        <span className="ml-auto text-[13px] whitespace-nowrap text-white/80 tabular-nums">
          {end === null ? '' : `${clock(shown - start)} / ${clock(end - start)}`}
        </span>
      </div>
    </div>
  )
}

/** 75.5 → "1:15.5" */
function clock(seconds: number): string {
  const safe = Math.max(0, seconds)
  const whole = Math.floor(safe / 60)
  return `${whole}:${(safe - whole * 60).toFixed(1).padStart(4, '0')}`
}
