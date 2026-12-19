import { useEffect, useState, type ReactNode, type Ref } from 'react'
import { downloadResult, mediaUrl, resultUrl, type Job, type Provider, type Tools } from '../lib/api'
import { formatBytes, formatClock } from '../lib/format'
import { REPLACE_FIXES } from '../lib/guides'
import { ACTION_LABELS, ACTION_RUNNING } from '../lib/tools'
import { card, cardHeading, primaryButton, secondaryButton } from '../lib/ui'
import { AddToCharacter, type ShotTarget } from './AddToCharacter'
import { CompareVideos } from './CompareVideos'
import { FieldError } from './FieldError'
import { AlertCircleIcon, ChevronIcon, DownloadIcon, GhostMark, Spinner, WifiOffIcon } from './icons'
import { JobManage, type ManageActions } from './JobManage'
import { JobTools } from './JobTools'
import type { Mode } from './ModeSwitch'
import { TipsPanel } from './TipsPanel'

interface Props {
  ref?: Ref<HTMLElement>
  job: Job | null
  submitting: boolean
  /** The file being uploaded, shown while submitting. */
  uploadFile: File | null
  /** Bytes sent so far, for big uploads (Replace, Upscale). */
  uploadProgress?: { sent: number; total: number } | null
  connectionLost: boolean
  /** The providers on offer, to look up what made each job (its quality names, sound, seeds). */
  providers: Provider[]
  /** The form's mode, for the empty placeholder. */
  mode: Mode
  /** Make another video with this job's model and seed. */
  onReuseSeed: (job: Job) => void
  /** Load an edit back into the form (photo, prompt, model) with its seed. */
  onReuseEditSeed: (job: Job) => Promise<void>
  /** Use an edited image as the photo for a new video. */
  onAnimate: (job: Job) => Promise<void>
  /** Star, rename, use again and delete, for finished jobs. */
  manage: ManageActions
  /** Upscale, smooth and extend, for finished jobs. */
  tools: Tools | null
  /** Free Hugging Face GPU seconds left today, when known. */
  gpuLeft: number | null
  onToolStarted: (jobId: string) => void
  /** The character shot last started from the Characters page. */
  shotTarget: ShotTarget | null
}

const WAIT_HINTS: Record<string, string> = {
  mock: 'The mock provider takes a few seconds.',
  hf_space: 'This usually takes 1–5 minutes.',
  xai: 'This can take a few minutes.',
  // Replace character
  wan_animate: 'Replacing a character usually takes 3–8 minutes. The free Space may also queue you first.',
  mock_replace: 'The mock takes a few seconds.',
}

const EDIT_WAIT_HINTS: Record<string, string> = {
  mock: 'The mock provider takes a few seconds.',
  hf_space: 'This usually takes under a minute.',
  xai: 'This usually takes under a minute.',
}

const TOOL_WAIT_HINTS: Record<string, string> = {
  upscale: 'Upscaling usually takes 1–3 minutes.',
  smooth: 'Smoothing runs on this server and usually takes under a minute.',
}

const ERROR_TITLES: Record<string, string> = {
  quota_exceeded: 'Out of quota or credit',
  content_blocked: 'Blocked by the content filter',
}

/** The Result card: placeholder, upload, progress, the finished video, or an error. */
export function JobStage({ ref, ...props }: Props) {
  return (
    <section ref={ref} aria-live="polite" className={`${card} flex scroll-mt-4 flex-col gap-3 lg:gap-4`}>
      <h2 className={cardHeading}>Result</h2>
      <StageContent {...props} />
    </section>
  )
}

function StageContent({
  job,
  submitting,
  uploadFile,
  uploadProgress,
  connectionLost,
  providers,
  mode,
  onReuseSeed,
  onReuseEditSeed,
  onAnimate,
  manage,
  tools,
  gpuLeft,
  onToolStarted,
  shotTarget,
}: Omit<Props, 'ref'>) {
  const jobProvider = job ? providers.find((p) => p.id === job.provider) : undefined
  if (submitting) {
    const sentAll = !!uploadProgress && uploadProgress.sent >= uploadProgress.total
    const percent = uploadProgress ? Math.floor((uploadProgress.sent / Math.max(1, uploadProgress.total)) * 100) : null
    return (
      <CenteredBox>
        <Spinner size={24} strokeWidth={2.5} className="text-ink" />
        <p className="text-[15px] font-semibold" role="status">
          {sentAll ? 'Uploaded. Getting it ready…' : percent !== null ? `Uploading… ${percent}%` : 'Uploading…'}
        </p>
        {uploadFile && (
          <p className="max-w-full truncate text-sm text-muted">
            {uploadFile.name} ·{' '}
            {uploadProgress && !sentAll
              ? `${formatBytes(uploadProgress.sent)} of ${formatBytes(uploadProgress.total)}`
              : formatBytes(uploadFile.size)}
          </p>
        )}
        {percent !== null && !sentAll && (
          <div className="h-1.5 w-full max-w-[280px] overflow-hidden rounded-full bg-line" aria-hidden="true">
            <div className="h-full rounded-full bg-ink transition-[width]" style={{ width: `${percent}%` }} />
          </div>
        )}
        <p className="text-[13px] text-muted">Keep this page open until the job starts.</p>
      </CenteredBox>
    )
  }
  if (!job) {
    return (
      <CenteredBox>
        <GhostMark className="size-9 lg:size-12" />
        <p className="text-[15px] text-muted lg:text-base">
          {mode === 'edit' ? 'The edited image will appear here.' : 'The video will appear here.'}
        </p>
      </CenteredBox>
    )
  }
  if (job.status === 'done' && job.kind === 'image') {
    return (
      <>
        <ImageResult
          job={job}
          qualityLabel={
            jobProvider?.image_edit?.qualities.find((q) => q.id === job.quality)?.label.split(' · ')[0] ?? job.quality
          }
          canReuseSeed={!!jobProvider?.image_edit?.supports_seed}
          onReuseSeed={onReuseEditSeed}
          onAnimate={onAnimate}
        />
        <AddToCharacter key={`character-${job.id}`} job={job} target={shotTarget} />
        <JobTools key={`tools-${job.id}`} job={job} tools={tools} provider={jobProvider} gpuLeft={gpuLeft} onStarted={onToolStarted} />
        <JobManage key={job.id} job={job} {...manage} />
      </>
    )
  }
  if (job.status === 'done') {
    // A provider that's no longer on offer: play the video, but no seed reuse.
    const caps = jobProvider?.capabilities
    const replaced = job.action === 'replace'
    const qualityLabel = replaced
      ? `${tools?.replace?.qualities.find((q) => q.id === job.quality)?.label ?? job.quality} quality`
      : (caps?.qualities.find((q) => q.id === job.quality)?.label ?? job.quality)
    return (
      <>
        <Result
          job={job}
          qualityLabel={qualityLabel}
          // Replace character and Upscale keep the clip's own sound.
          hasAudio={replaced || job.action === 'upscale' || !!caps?.has_audio}
          canReuseSeed={!!caps?.supports_seed}
          onReuseSeed={() => onReuseSeed(job)}
        />
        {replaced && <ReplaceFollowUp key={`replace-${job.id}`} job={job} />}
        {job.action === 'upscale' && job.scene_video_url && job.video_url && (
          <details open className="group rounded-box border border-line">
            <summary className="flex h-11 cursor-pointer items-center justify-between gap-3 px-3.5 text-sm font-semibold">
              Compare before and after
              <ChevronIcon size={18} className="shrink-0 text-muted group-open:rotate-180" />
            </summary>
            <div className="border-t border-line p-3">
              <CompareVideos key={job.id} before={mediaUrl(job.scene_video_url)} after={mediaUrl(job.video_url)} />
            </div>
          </details>
        )}
        <JobTools key={`tools-${job.id}`} job={job} tools={tools} provider={jobProvider} gpuLeft={gpuLeft} onStarted={onToolStarted} />
        <JobManage key={job.id} job={job} {...manage} />
      </>
    )
  }
  if (job.status === 'failed') {
    return (
      <>
        <div
          role="alert"
          className="flex min-h-[183px] flex-col justify-center gap-2 rounded-box border border-danger-line bg-danger-bg p-[18px] lg:aspect-video lg:px-16 lg:py-12"
        >
          <AlertCircleIcon size={24} className="text-danger" />
          <p className="text-[17px] font-semibold text-danger-ink">{ERROR_TITLES[job.error_code ?? ''] ?? (job.kind === 'image' ? 'Edit failed' : 'Generation failed')}</p>
          {job.error_message && <p className="text-sm leading-[1.45] text-danger-ink">{job.error_message}</p>}
        </div>
        <SourceRow job={job} />
        {job.action === 'replace' && job.error_code !== 'quota_exceeded' && (
          <TipsPanel title="How to make it work next time" tips={REPLACE_FIXES} defaultOpen />
        )}
        <JobManage key={job.id} job={job} {...manage} />
      </>
    )
  }
  return (
    <>
      <InProgress job={job} />
      {connectionLost && (
        <p role="status" className="flex items-center gap-2 rounded-field bg-warn-bg px-3 py-2.5 text-sm text-warn-ink">
          <WifiOffIcon size={18} className="shrink-0" />
          Lost connection to the server, retrying…
        </p>
      )}
      <SourceRow job={job} />
    </>
  )
}

/** Under a finished Replace character video: compare with the original clip, and what to change if it's off. */
function ReplaceFollowUp({ job }: { job: Job }) {
  return (
    <div className="flex flex-col gap-2">
      {job.scene_video_url && (
        <details className="group rounded-box border border-line">
          <summary className="flex h-11 cursor-pointer items-center justify-between gap-3 px-3.5 text-sm font-semibold">
            Compare with the original clip
            <ChevronIcon size={18} className="shrink-0 text-muted group-open:rotate-180" />
          </summary>
          <div className="flex gap-3 border-t border-line p-3">
            <video
              src={mediaUrl(job.scene_video_url)}
              controls
              muted
              loop
              playsInline
              className="block max-h-[220px] w-auto max-w-[60%] rounded-field bg-black"
            />
            <div className="flex flex-col gap-1.5">
              <span className="text-[13px] text-muted">Character photo</span>
              <img src={mediaUrl(job.image_url)} alt="" className="max-h-[180px] w-auto rounded-field bg-sunken object-contain" />
            </div>
          </div>
        </details>
      )}
      <TipsPanel title="Not quite right? What to change" tips={REPLACE_FIXES} />
    </div>
  )
}

function CenteredBox({ children }: { children: ReactNode }) {
  return (
    <div className="flex aspect-video flex-col items-center justify-center gap-2.5 rounded-box bg-paper px-6 text-center lg:gap-3">
      {children}
    </div>
  )
}

/** Thumbnail of the source photo and the prompt, under progress and failure boxes. */
function SourceRow({ job }: { job: Job }) {
  return (
    <div className="flex items-center gap-3">
      <img src={mediaUrl(job.image_url)} alt="" className="size-12 shrink-0 rounded-lg bg-sunken object-cover" />
      <p className="line-clamp-2 text-sm text-muted lg:line-clamp-none">{job.prompt}</p>
    </div>
  )
}

function InProgress({ job }: { job: Job }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [])

  const elapsed = Math.max(0, Math.floor((now - new Date(job.created_at).getTime()) / 1000))
  const queued = job.status === 'queued'
  const progress = queued ? 0 : job.progress
  const indeterminate = progress === null

  return (
    <div className="flex min-h-[183px] flex-col justify-center gap-3 rounded-box bg-paper p-[18px] lg:aspect-video lg:gap-[18px] lg:px-16 lg:py-12">
      <div className="flex items-center justify-between gap-3">
        <span className="inline-flex items-center gap-2 text-[15px] font-semibold lg:text-[17px]">
          <span aria-hidden="true" className={`size-2 rounded-full lg:size-[9px] ${queued ? 'bg-faint' : 'bg-accent'}`} />
          {queued
            ? 'Waiting in queue'
            : job.action
              ? ACTION_RUNNING[job.action]
              : job.kind === 'image'
                ? 'Editing'
                : 'Generating'}
        </span>
        <span className="text-[15px] font-semibold tabular-nums lg:text-[17px]">{formatClock(elapsed)}</span>
      </div>
      {!indeterminate && (
        <span
          className={`text-[44px] leading-none font-extrabold tracking-[-0.035em] tabular-nums lg:text-[80px] lg:tracking-[-0.04em] ${
            queued ? 'text-[#B5AFA5]' : 'text-ink'
          }`}
        >
          {progress}%
        </span>
      )}
      <div
        role="progressbar"
        aria-label="Progress"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={indeterminate ? undefined : progress}
        className="h-1.5 overflow-hidden rounded-full bg-line lg:h-2"
      >
        {indeterminate ? (
          <div className="h-full w-[30%] rounded-full bg-accent motion-safe:animate-indeterminate" />
        ) : (
          <div className="h-full rounded-full bg-accent transition-[width] duration-500" style={{ width: `${progress}%` }} />
        )}
      </div>
      <p className="text-sm text-muted lg:text-[15px]">
        {(job.action && TOOL_WAIT_HINTS[job.action]) ??
          (job.kind === 'image' ? EDIT_WAIT_HINTS : WAIT_HINTS)[job.provider] ??
          'This can take a few minutes.'}
      </p>
    </div>
  )
}

function Result({
  job,
  qualityLabel,
  hasAudio,
  canReuseSeed,
  onReuseSeed,
}: {
  job: Job
  qualityLabel: string | null
  hasAudio: boolean
  canReuseSeed: boolean
  onReuseSeed: (seed: number) => void
}) {
  const [downloadError, setDownloadError] = useState<string | null>(null)

  const details = [
    job.action ? ACTION_LABELS[job.action] : null,
    `${job.duration_seconds} s`,
    qualityLabel,
    job.cost_usd !== null ? `$${job.cost_usd.toFixed(2)}` : null,
    job.seed !== null ? `seed ${job.seed}` : null,
  ].filter(Boolean)

  const showReuseSeed = canReuseSeed && job.seed !== null

  return (
    <>
      <div className="flex justify-center overflow-hidden rounded-box bg-black">
        <video
          key={job.id}
          src={mediaUrl(job.video_url!)}
          poster={mediaUrl(job.image_url)}
          controls
          autoPlay
          loop
          // Browsers only autoplay muted video; videos with sound start paused if autoplay is blocked.
          muted={!hasAudio}
          playsInline
          // The clip's own aspect ratio, so portrait videos fill a phone screen.
          className="block max-h-[70svh] w-auto max-w-full object-contain"
        />
      </div>
      <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between lg:gap-6">
        <div className="flex min-w-0 flex-col gap-1">
          {job.title && <p className="text-base font-semibold leading-[1.45]">{job.title}</p>}
          <p className="text-base leading-[1.45]">{job.prompt}</p>
          <p className="text-sm text-muted tabular-nums">{details.join(' · ')}</p>
        </div>
        <div className={`grid shrink-0 gap-2 ${showReuseSeed ? 'grid-cols-2' : 'grid-cols-1'} lg:flex`}>
          {showReuseSeed && (
            <button
              type="button"
              onClick={() => onReuseSeed(job.seed!)}
              className={`${secondaryButton} order-2 h-12 rounded-box px-2 text-[15px] whitespace-nowrap lg:order-1 lg:h-11 lg:px-[18px]`}
            >
              Reuse seed
            </button>
          )}
          <button
            type="button"
            onClick={() =>
              downloadResult(job)
                .then(() => setDownloadError(null))
                .catch((e: Error) => setDownloadError(e.message))
            }
            className={`${primaryButton} order-1 h-12 px-2 text-[15px] whitespace-nowrap lg:order-2 lg:h-11 lg:px-[18px]`}
          >
            <DownloadIcon size={18} />
            Download MP4
          </button>
        </div>
      </div>
      {downloadError && <FieldError>{downloadError}</FieldError>}
    </>
  )
}

function ImageResult({
  job,
  qualityLabel,
  canReuseSeed,
  onReuseSeed,
  onAnimate,
}: {
  job: Job
  qualityLabel: string | null
  canReuseSeed: boolean
  onReuseSeed: (job: Job) => Promise<void>
  onAnimate: (job: Job) => Promise<void>
}) {
  const [error, setError] = useState<string | null>(null)
  const [loadingAnimate, setLoadingAnimate] = useState(false)
  const [loadingSeed, setLoadingSeed] = useState(false)
  const showReuseSeed = canReuseSeed && job.seed !== null

  const url = resultUrl(job)!
  const format = url.split('.').pop()?.toUpperCase().replace('JPEG', 'JPG') ?? ''
  const details = [
    job.action ? ACTION_LABELS[job.action] : null,
    qualityLabel,
    job.cost_usd !== null ? `$${job.cost_usd.toFixed(2)}` : null,
    job.seed !== null ? `seed ${job.seed}` : null,
  ].filter(Boolean)

  return (
    <>
      <div className="flex justify-center overflow-hidden rounded-box bg-sunken">
        <img key={job.id} src={url} alt={`Edited image: ${job.prompt}`} className="block max-h-[70svh] w-auto max-w-full object-contain" />
      </div>
      {/* Three buttons don't fit next to the prompt, so with a seed they go below it. */}
      <div className={`flex flex-col gap-3 ${showReuseSeed ? '' : 'lg:flex-row lg:items-start lg:justify-between lg:gap-6'}`}>
        <div className="flex min-w-0 items-start gap-3">
          <img
            src={mediaUrl(job.image_url)}
            alt="Original"
            title="Original"
            className="size-12 shrink-0 rounded-lg bg-sunken object-cover"
          />
          <div className="flex min-w-0 flex-col gap-1">
            {job.title && <p className="text-base font-semibold leading-[1.45]">{job.title}</p>}
            <p className="text-base leading-[1.45]">{job.prompt}</p>
            {details.length > 0 && <p className="text-sm text-muted tabular-nums">{details.join(' · ')}</p>}
          </div>
        </div>
        <div className="grid shrink-0 grid-cols-2 gap-2 lg:flex lg:justify-end">
          {showReuseSeed && (
            <button
              type="button"
              disabled={loadingSeed}
              onClick={() => {
                setLoadingSeed(true)
                onReuseSeed(job)
                  .then(() => setError(null))
                  .catch((e: Error) => setError(e.message))
                  .finally(() => setLoadingSeed(false))
              }}
              className={`${secondaryButton} order-3 h-12 rounded-box px-2 text-[15px] whitespace-nowrap lg:order-none lg:h-11 lg:px-[18px]`}
            >
              {loadingSeed && <Spinner size={16} />}
              Reuse seed
            </button>
          )}
          <button
            type="button"
            disabled={loadingAnimate}
            onClick={() => {
              setLoadingAnimate(true)
              onAnimate(job)
                .then(() => setError(null))
                .catch((e: Error) => setError(e.message))
                .finally(() => setLoadingAnimate(false))
            }}
            className={`${secondaryButton} order-2 h-12 rounded-box px-2 text-[15px] whitespace-nowrap lg:order-1 lg:h-11 lg:px-[18px]`}
          >
            {loadingAnimate && <Spinner size={16} />}
            Animate this
          </button>
          <button
            type="button"
            onClick={() =>
              downloadResult(job)
                .then(() => setError(null))
                .catch((e: Error) => setError(e.message))
            }
            className={`${primaryButton} order-1 ${showReuseSeed ? 'col-span-2' : ''} h-12 px-2 text-[15px] whitespace-nowrap lg:order-2 lg:h-11 lg:px-[18px]`}
          >
            <DownloadIcon size={18} />
            Download {format}
          </button>
        </div>
      </div>
      {error && <FieldError>{error}</FieldError>}
    </>
  )
}
