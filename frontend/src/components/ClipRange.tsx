import type { CSSProperties } from 'react'

export type ClipHandle = 'start' | 'end'

interface Props {
  id: string
  /** The whole video, in seconds. */
  duration: number
  start: number
  end: number
  /** Shortest and longest part allowed, in seconds. */
  minLength: number
  maxLength: number
  /** Keep the length a whole number of seconds (for services that take whole seconds). */
  wholeSeconds?: boolean
  disabled?: boolean
  /** Where the preview is playing, shown as a line on the track. */
  playhead?: number | null
  onChange: (start: number, end: number, moved: ClipHandle) => void
}

const STEP = 0.1

/**
 * Pick the part of a video to use: one track with a Start and an End handle. Dragging one
 * handle past the longest length pulls the other along, so the part always fits.
 */
export function ClipRange({
  id,
  duration,
  start,
  end,
  minLength,
  maxLength,
  wholeSeconds,
  disabled,
  playhead,
  onChange,
}: Props) {
  const total = Math.max(duration, STEP)
  const longest = Math.min(maxLength, duration)
  const shortest = Math.min(minLength, longest)
  const round = (value: number) => Math.round(value * 10) / 10
  /** Whole seconds round the way the handle moved: growing rounds up, shrinking rounds down. */
  const wholeLength = (length: number, growing: boolean) =>
    wholeSeconds ? (growing ? Math.ceil(length - 0.001) : Math.floor(length + 0.001)) : length

  function moveStart(value: number) {
    const newStart = round(Math.min(Math.max(0, value), duration - shortest))
    const length = end - newStart
    if (length > longest) {
      // Too long: End comes along.
      onChange(newStart, round(Math.min(duration, newStart + longest)), 'start')
    } else if (length < shortest) {
      // Too short: End is pushed ahead.
      const newEnd = Math.min(duration, newStart + shortest)
      onChange(round(newEnd - shortest), round(newEnd), 'start')
    } else {
      // End stays where it is.
      const fitted = Math.min(longest, Math.max(shortest, wholeLength(length, newStart < start)))
      onChange(round(Math.max(0, end - fitted)), end, 'start')
    }
  }

  function moveEnd(value: number) {
    const newEnd = round(Math.max(Math.min(duration, value), shortest))
    const length = newEnd - start
    if (length > longest) {
      // Too long: Start comes along.
      onChange(round(Math.max(0, newEnd - longest)), newEnd, 'end')
    } else if (length < shortest) {
      // Too short: Start is pushed back.
      const newStart = Math.max(0, newEnd - shortest)
      onChange(round(newStart), round(newStart + shortest), 'end')
    } else {
      // Start stays where it is.
      const fitted = Math.min(longest, Math.max(shortest, wholeLength(length, newEnd > end)))
      onChange(start, round(Math.min(duration, start + fitted)), 'end')
    }
  }

  const left = (start / total) * 100
  const width = ((end - start) / total) * 100
  // When the handles meet, the one that can still move must be on top.
  const startOnTop = start > total / 2

  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-baseline justify-between gap-3">
        <span id={`${id}-label`} className="text-sm font-semibold">
          Part to use
        </span>
        <span className="text-[15px] font-semibold tabular-nums">
          {clock(start)}–{clock(end)} · {formatLength(end - start)}
        </span>
      </div>
      <div className={`relative h-6 ${disabled ? 'opacity-45' : ''}`}>
        <div className="absolute inset-x-0 top-[10px] h-1 rounded-full bg-line" />
        <div className="absolute top-[10px] h-1 rounded-full bg-ink" style={{ left: `${left}%`, width: `${width}%` }} />
        {playhead != null && playhead >= start - 0.05 && playhead <= end + 0.05 && (
          <div
            aria-hidden="true"
            className="pointer-events-none absolute top-[3px] h-[18px] w-0.5 -translate-x-1/2 rounded-full bg-accent"
            style={{ left: `calc(11px + (100% - 22px) * ${playhead / total})` }}
          />
        )}
        <input
          id={`${id}-start`}
          type="range"
          aria-label="Start"
          aria-valuetext={clock(start)}
          min={0}
          max={total}
          step={STEP}
          value={start}
          disabled={disabled}
          onChange={(e) => moveStart(Number(e.target.value))}
          className="zv-dual"
          style={{ zIndex: startOnTop ? 2 : 1 } as CSSProperties}
        />
        <input
          id={`${id}-end`}
          type="range"
          aria-label="End"
          aria-valuetext={clock(end)}
          min={0}
          max={total}
          step={STEP}
          value={end}
          disabled={disabled}
          onChange={(e) => moveEnd(Number(e.target.value))}
          className="zv-dual"
          style={{ zIndex: startOnTop ? 1 : 2 } as CSSProperties}
        />
      </div>
      <div className="flex justify-between text-[13px] text-muted tabular-nums">
        <span>Start {clock(start)}</span>
        <span>
          {longest < duration ? `Up to ${formatLength(longest)} · ` : ''}End {clock(end)}
        </span>
      </div>
    </div>
  )
}

/** 75.5 → "1:15.5" */
function clock(seconds: number): string {
  const whole = Math.floor(seconds / 60)
  return `${whole}:${(seconds - whole * 60).toFixed(1).padStart(4, '0')}`
}

function formatLength(seconds: number): string {
  const rounded = Math.round(seconds * 10) / 10
  return `${Number.isInteger(rounded) ? rounded : rounded.toFixed(1)} s`
}
