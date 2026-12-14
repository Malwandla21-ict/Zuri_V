/**
 * Everything that talks to the backend lives here, so components never
 * build URLs or parse responses themselves.
 */

// In development, API calls go to the page's own address and the Vite dev server
// forwards them to the backend (see vite.config.ts). That's what lets a phone on
// the same network use the app. A production build calls VITE_API_URL directly.
const API_URL = import.meta.env.DEV ? '' : (import.meta.env.VITE_API_URL ?? '').replace(/\/+$/, '')

export type JobStatus = 'queued' | 'running' | 'done' | 'failed'
/** "image" is an image edit; "video" is image-to-video. */
export type JobKind = 'video' | 'image'
/**
 * Made from another job's result: bigger and sharper, smoother motion, or longer.
 * "replace" is Replace character, made from a scene video (it has no parent job).
 */
export type JobAction = 'upscale' | 'smooth' | 'extend' | 'replace'
/** Replace character: into the clip's scene, or the photo copies the clip's moves. */
export type ReplaceMode = 'swap' | 'motion'
export type ErrorCode = 'quota_exceeded' | 'content_blocked' | 'provider_error' | 'internal_error'

// Mirrors JobOut in backend/app/schemas.py
export interface Job {
  id: string
  status: JobStatus
  kind: JobKind
  prompt: string
  /** A name the user gave it in History, or null. */
  title: string | null
  starred: boolean
  /** Made from another job's result (null for a normal generation or edit). */
  action: JobAction | null
  parent_id: string | null
  provider: string
  duration_seconds: number
  seed: number | null
  quality: string | null
  progress: number | null
  cost_usd: number | null
  error_code: ErrorCode | null
  error_message: string | null
  image_url: string
  video_url: string | null
  edited_image_url: string | null
  /** Replace character only: the scene clip it started from. */
  scene_video_url: string | null
  replace_mode: ReplaceMode | null
  created_at: string
  updated_at: string
}

export interface QualityOption {
  id: string
  label: string
  usd_per_second: number | null
  usd_per_image: number | null
}

/** What a provider supports for videos. Mirrors CapabilitiesOut in backend/app/schemas.py */
export interface Capabilities {
  min_duration: number
  max_duration: number
  duration_step: number
  default_duration: number
  supports_seed: boolean
  has_audio: boolean
  cost_basis: 'free' | 'gpu_quota' | 'usd'
  qualities: QualityOption[]
}

/** What a provider's image editor supports. Mirrors ImageEditCapabilitiesOut. */
export interface ImageEditCapabilities {
  /** The editing model's name; it can differ from the provider's video model (Wan videos, Qwen edits). */
  label: string
  cost_basis: 'free' | 'gpu_quota' | 'usd'
  qualities: QualityOption[]
  /** Smallest input image the service accepts, as width × height. */
  min_pixels: number
  supports_seed: boolean
}

/** One AI service the user can pick in the Model menu. Mirrors ProviderOut. */
export interface Provider {
  id: string
  label: string
  capabilities: Capabilities
  /** null when this provider can't edit images. */
  image_edit: ImageEditCapabilities | null
}

export interface Health {
  status: 'ok'
  /** The provider selected by default (AI_PROVIDER in .env). */
  provider: string
  /** Every provider on offer, the default first. */
  providers: Provider[]
  tools: Tools
}

/** What you can do to a finished result. Mirrors ToolsOut in backend/app/schemas.py */
export interface Tools {
  /** null when no upscaler is set up. */
  upscale: {
    label: string
    cost_basis: 'free' | 'gpu_quota'
    /** Free GPU time one run needs: you must have this much left. */
    gpu_seconds: number | null
    max_video_seconds: number
    /** Videos whose short side is already this big (720 = 720p) can't be made bigger. */
    video_short_side: number
    image_size: string
    video_size: string
  } | null
  smooth: boolean
  extend: boolean
  max_extended_seconds: number
  /** Replace character; null when it isn't set up. */
  replace: Replacer | null
}

/** Replace character: what the service takes and what a run costs. Mirrors ReplacerOut. */
export interface Replacer {
  label: string
  cost_basis: 'free' | 'gpu_quota'
  min_seconds: number
  max_seconds: number
  default_seconds: number
  /** size is for a landscape clip; portrait clips come out the same size turned upright. */
  qualities: { id: string; label: string; size: string }[]
  /** GPU quota one run needs, per quality id: item 0 is min_seconds long, item 1 a second longer... */
  gpu_seconds: Record<string, (number | null)[]> | null
  /** The scene video's upload limit; only the chosen seconds are kept. */
  max_upload_mb: number
}

/** What's left to spend for one provider. Mirrors ProviderUsageOut in backend/app/schemas.py */
export interface ProviderUsage {
  id: string
  /** hf_space: free GPU time left today. */
  gpu_quota: { remaining_seconds: number; total_seconds: number; resets_at: string | null } | null
  /** Paid providers: what finished jobs cost, from the history. */
  spending: { today_usd: number; month_usd: number } | null
  /** xai: prepaid credit left, when XAI_MANAGEMENT_KEY is set. */
  credit_usd: number | null
  /** Why something couldn't be checked. */
  note: string | null
}

/** An error with a message that is safe to show to the user. */
export class ApiError extends Error {
  readonly status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

/** The backend returns relative media paths; turn them into full URLs. */
export function mediaUrl(path: string): string {
  return `${API_URL}${path}`
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_URL}${path}`, init)
  } catch {
    // fetch only throws when the server can't be reached at all.
    throw new ApiError("Can't reach the server. Is the backend running?", 0)
  }

  if (!response.ok) {
    throw new ApiError(await readErrorMessage(response), response.status)
  }
  if (response.status === 204) return undefined as T // e.g. DELETE: no body
  return (await response.json()) as T
}

/** FastAPI errors look like {"detail": "..."} or {"detail": [{msg: "..."}]}. */
async function readErrorMessage(response: Response): Promise<string> {
  try {
    const body = await response.json()
    if (typeof body.detail === 'string') return body.detail
    if (Array.isArray(body.detail) && body.detail[0]?.msg) return body.detail[0].msg
  } catch {
    /* body wasn't JSON */
  }
  return `Request failed (${response.status}). Please try again.`
}

export function getHealth(): Promise<Health> {
  return request<Health>('/api/health')
}

/** Quota, spending and credit left per provider (mock has nothing to track). */
export function getUsage(): Promise<{ providers: ProviderUsage[] }> {
  return request('/api/usage')
}

export interface JobSettings {
  provider: string
  durationSeconds: number
  seed: number | null // null = random (or not supported)
  quality: string | null
}

export function createJob(
  image: File,
  prompt: string,
  settings: JobSettings,
): Promise<JobCreated> {
  const form = new FormData()
  form.append('image', image)
  form.append('prompt', prompt)
  form.append('provider', settings.provider)
  form.append('duration_seconds', String(settings.durationSeconds))
  if (settings.seed !== null) form.append('seed', String(settings.seed))
  if (settings.quality !== null) form.append('quality', settings.quality)
  // Don't set Content-Type yourself: the browser adds the multipart boundary.
  return request('/api/jobs', { method: 'POST', body: form })
}

/** Start an image edit. Poll it with getJob() like a video job. */
export function createEdit(
  image: File,
  prompt: string,
  provider: string,
  quality: string | null,
  seed: number | null, // null = random (or not supported)
): Promise<JobCreated> {
  const form = new FormData()
  form.append('image', image)
  form.append('prompt', prompt)
  form.append('provider', provider)
  if (quality !== null) form.append('quality', quality)
  if (seed !== null) form.append('seed', String(seed))
  return request('/api/edits', { method: 'POST', body: form })
}

export interface ReplaceSettings {
  mode: ReplaceMode
  startSeconds: number
  durationSeconds: number
  quality: string
  /** The saved character the photo belongs to (its consent was given when it was added). */
  characterId: string | null
  /** For any other photo: it's you, an adult who agreed, or an invented character. */
  consent: boolean
}

/** Start Replace character. Poll it with getJob() like any job. */
export function createReplacement(scene: File, photo: File, settings: ReplaceSettings): Promise<JobCreated> {
  const form = new FormData()
  form.append('video', scene)
  form.append('image', photo)
  form.append('mode', settings.mode)
  form.append('start_seconds', settings.startSeconds.toFixed(2))
  form.append('duration_seconds', String(settings.durationSeconds))
  form.append('quality', settings.quality)
  if (settings.characterId) form.append('character_id', settings.characterId)
  form.append('consent', String(settings.consent))
  return request('/api/replacements', { method: 'POST', body: form })
}

/** A Replace character job's scene clip as a File, to use it again. */
export async function fetchSceneFile(job: Job): Promise<File> {
  const response = job.scene_video_url ? await fetch(mediaUrl(job.scene_video_url)).catch(() => null) : null
  if (!response?.ok) throw new ApiError("Couldn't load the scene clip. Please try again.", response?.status ?? 0)
  const blob = await response.blob()
  return new File([blob], `zuri-scene-${job.id.slice(0, 8)}.mp4`, { type: 'video/mp4' })
}

export function getJob(id: string): Promise<Job> {
  return request<Job>(`/api/jobs/${encodeURIComponent(id)}`)
}

/** Which jobs the History card shows. */
export interface HistoryFilter {
  view: 'all' | 'video' | 'image' | 'starred'
  search: string
}

export const HISTORY_PAGE_SIZE = 24

/** One page of history, newest first. Pass the last job's created_at as `before` for the next page. */
export function listJobs(filter?: HistoryFilter, before?: string): Promise<Job[]> {
  const params = new URLSearchParams({ limit: String(HISTORY_PAGE_SIZE) })
  if (filter?.view === 'video' || filter?.view === 'image') params.set('kind', filter.view)
  if (filter?.view === 'starred') params.set('starred', 'true')
  if (filter?.search.trim()) params.set('q', filter.search.trim())
  if (before) params.set('before', before)
  return request<Job[]>(`/api/jobs?${params}`)
}

/** Rename (a blank title removes it) or star a job. Send only what changes. */
export function updateJob(id: string, changes: { title?: string | null; starred?: boolean }): Promise<Job> {
  return request<Job>(`/api/jobs/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(changes),
  })
}

/** Delete a finished job and its files. */
export function deleteJob(id: string): Promise<void> {
  return request<void>(`/api/jobs/${encodeURIComponent(id)}`, { method: 'DELETE' })
}

/** Delete several finished jobs. Unfinished ones come back in `skipped`. */
export function deleteJobs(ids: string[]): Promise<{ deleted: string[]; skipped: string[] }> {
  return request('/api/jobs/delete', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ids }),
  })
}

/** The answer when a job starts. Mirrors JobCreated. */
export interface JobCreated {
  job_id: string
  status: JobStatus
}

/** Make a finished image or video bigger and sharper. Starts a new job. */
export function upscaleJob(id: string): Promise<JobCreated> {
  return request<JobCreated>(`/api/jobs/${encodeURIComponent(id)}/upscale`, { method: 'POST' })
}

/** Smoother motion (double the frame rate). Starts a new job. */
export function smoothJob(id: string): Promise<JobCreated> {
  return request<JobCreated>(`/api/jobs/${encodeURIComponent(id)}/smooth`, { method: 'POST' })
}

/** Add a clip that starts on the video's last frame. Starts a new job. */
export function extendJob(id: string, prompt: string, durationSeconds: number): Promise<JobCreated> {
  return request<JobCreated>(`/api/jobs/${encodeURIComponent(id)}/extend`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ prompt, duration_seconds: durationSeconds }),
  })
}

/** Fetch a job's original photo as a File, e.g. to use it again. */
export async function fetchSourceFile(job: Job): Promise<File> {
  const response = await fetch(mediaUrl(job.image_url)).catch(() => null)
  if (!response?.ok) throw new ApiError("Couldn't load the original photo. Please try again.", response?.status ?? 0)
  const blob = await response.blob()
  return new File([blob], `zuri-${job.id.slice(0, 8)}${extensionOf(job.image_url)}`, { type: blob.type })
}

/** The finished file of a job: the video, or the edited image. */
export function resultUrl(job: Job): string | null {
  const path = job.kind === 'image' ? job.edited_image_url : job.video_url
  return path ? mediaUrl(path) : null
}

/** Fetch a job's result as a File, e.g. to animate an edited image. */
export async function fetchResultFile(job: Job): Promise<File> {
  const url = resultUrl(job)
  const response = url ? await fetch(url) : null
  if (!response?.ok) throw new ApiError("Couldn't load the image. Please try again.", response?.status ?? 0)
  const blob = await response.blob()
  return new File([blob], `zuri-${job.id.slice(0, 8)}${extensionOf(url!)}`, { type: blob.type })
}

/**
 * Download a job's result. A plain <a download> link is ignored by browsers when
 * the file lives on another domain (our API), so we fetch it and save the bytes.
 */
export async function downloadResult(job: Job): Promise<void> {
  const url = resultUrl(job)
  if (!url) return
  const response = await fetch(url)
  if (!response.ok) throw new ApiError('Download failed. Please try again.', response.status)
  const blobUrl = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = blobUrl
  link.download = `zuri-${job.id.slice(0, 8)}${extensionOf(url)}`
  link.click()
  URL.revokeObjectURL(blobUrl)
}

function extensionOf(url: string): string {
  return url.match(/\.[a-z0-9]+$/i)?.[0] ?? ''
}

// ---------------------------------------------------------------------------
// Characters. Mirrors backend/app/characters.py
// ---------------------------------------------------------------------------

export type CharacterKind = 'original' | 'person'

/** One kind of photo a full training set needs. */
export interface Shot {
  id: string
  label: string
  target: number
  tip: string
  /** Asks an image editor for this shot (used for invented characters). */
  edit_prompt: string
}

export interface CharacterPhoto {
  id: string
  shot: string
  note: string
  image_url: string
  width: number
  height: number
  /** Too small to teach fine detail. */
  small: boolean
  caption: string
}

export interface Character {
  id: string
  name: string
  kind: CharacterKind
  /** The made-up word that will call this character in prompts once it's trained. */
  trigger: string
  main_photo_id: string | null
  photos: CharacterPhoto[]
  created_at: string
}

export function listCharacters(): Promise<{ shots: Shot[]; characters: Character[] }> {
  return request('/api/characters')
}

export function createCharacter(name: string, kind: CharacterKind, consent: boolean): Promise<Character> {
  return request('/api/characters', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, kind, consent }),
  })
}

export function updateCharacter(id: string, changes: { name?: string; main_photo_id?: string }): Promise<Character> {
  return request(`/api/characters/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(changes),
  })
}

export function deleteCharacter(id: string): Promise<void> {
  return request(`/api/characters/${encodeURIComponent(id)}`, { method: 'DELETE' })
}

export function addCharacterPhoto(id: string, image: File, shot: string): Promise<Character> {
  const form = new FormData()
  form.append('image', image)
  form.append('shot', shot)
  return request(`/api/characters/${encodeURIComponent(id)}/photos`, { method: 'POST', body: form })
}

export function updateCharacterPhoto(
  id: string,
  photoId: string,
  changes: { shot?: string; note?: string },
): Promise<Character> {
  return request(`/api/characters/${encodeURIComponent(id)}/photos/${encodeURIComponent(photoId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(changes),
  })
}

export function deleteCharacterPhoto(id: string, photoId: string): Promise<Character> {
  return request(`/api/characters/${encodeURIComponent(id)}/photos/${encodeURIComponent(photoId)}`, { method: 'DELETE' })
}

/** The ZIP of photos and captions. The server marks it as a download, so a plain link works. */
export function trainingSetUrl(id: string): string {
  return `${API_URL}/api/characters/${encodeURIComponent(id)}/training-set`
}

/** Fetch a character's photo as a File, e.g. to edit it into a new shot. */
export async function fetchCharacterPhoto(character: Character, photo: CharacterPhoto): Promise<File> {
  const response = await fetch(mediaUrl(photo.image_url)).catch(() => null)
  if (!response?.ok) throw new ApiError("Couldn't load the photo. Please try again.", response?.status ?? 0)
  const blob = await response.blob()
  return new File([blob], `${character.trigger}${extensionOf(photo.image_url)}`, { type: blob.type })
}
