import type { JobAction } from './api'

/** History and the Result card show what a tool made: "Upscaled · 2 hours ago". */
export const ACTION_LABELS: Record<JobAction, string> = {
  upscale: 'Upscaled',
  smooth: 'Smoothed',
  extend: 'Extended',
  replace: 'Replace character',
  reference: 'From character photos',
}

/** The progress box's heading while a tool runs. */
export const ACTION_RUNNING: Record<JobAction, string> = {
  upscale: 'Upscaling',
  smooth: 'Smoothing',
  extend: 'Extending',
  replace: 'Replacing the character',
  reference: 'Making the scene',
}

/** Lengths the user can pick for the next clip, from the model's min/max/step. */
export function lengthOptions(min: number, max: number, step: number): number[] {
  const options: number[] = []
  for (let value = min; value <= max + 1e-9 && options.length < 40; value += step || 1) {
    options.push(Math.round(value * 10) / 10)
  }
  return options
}
