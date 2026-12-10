/**
 * Estimate how much ZeroGPU time a generation reserves.
 *
 * This copies get_duration() and resize_image() from the Wan 2.2 Space's
 * app.py. Hugging Face checks your remaining quota against this number
 * before the job starts, so it's what actually limits how many videos you get.
 */

/** GPU time one Qwen image edit uses on the free Space (measured: about 15–20 s). */
export const EDIT_GPU_SECONDS = 20

const MAX_DIM = 832
const MIN_DIM = 480
const SQUARE_DIM = 640
const MULTIPLE_OF = 16
const FPS = 16
const MIN_FRAMES = 8
const MAX_FRAMES = 80
const STEPS = 6 // fixed in backend/app/providers/hf_space.py

/** The size the Space resizes the image to before generating. */
export function outputSize(width: number, height: number): { width: number; height: number } {
  if (width === height) return { width: SQUARE_DIM, height: SQUARE_DIM }

  const aspect = width / height
  let w: number
  let h: number
  if (aspect > MAX_DIM / MIN_DIM) {
    ;[w, h] = [MAX_DIM, MIN_DIM]
  } else if (aspect < MIN_DIM / MAX_DIM) {
    ;[w, h] = [MIN_DIM, MAX_DIM]
  } else if (width > height) {
    ;[w, h] = [MAX_DIM, Math.round(MAX_DIM / aspect)]
  } else {
    ;[w, h] = [Math.round(MAX_DIM * aspect), MAX_DIM]
  }

  const snap = (n: number) => Math.min(MAX_DIM, Math.max(MIN_DIM, Math.round(n / MULTIPLE_OF) * MULTIPLE_OF))
  return { width: snap(w), height: snap(h) }
}

/** Seconds of GPU time reserved for one video. */
export function estimateGpuSeconds(durationSeconds: number, width = 1664, height = 960): number {
  const size = outputSize(width, height)
  const frames = Math.min(MAX_FRAMES, Math.max(MIN_FRAMES, Math.round(durationSeconds * FPS)))
  const factor = (frames * size.width * size.height) / (81 * 832 * 624)
  return Math.round(10 + STEPS * 15 * factor ** 1.5)
}
