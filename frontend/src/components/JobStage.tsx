import { useEffect, useState, type ReactNode } from 'react'
import { downloadVideo, mediaUrl, type Capabilities, type Job } from '../lib/api'

interface Props {
  job: Job | null
  submitting: boolean
  connectionLost: boolean
  caps: Capabilities | null
  providerName: string | null
  onReuseSeed: (seed: number) => void
}

const WAIT_HINTS: Record<string, string> = {
  mock: 'The mock provider takes a few seconds.',
  hf_space: 'This usually takes 1–5 minutes.',
  xai: 'This can take a few minutes.',
}

const ERROR_TITLES: Record<string, string> = {
  quota_exceeded: 'Out of quota or credit',
  content_blocked: 'Blocked by the content filter',
}

/** Right-hand column: placeholder, progress, the finished video, or an error. */
export function JobStage({ job, submitting, connectionLost, caps, providerName, onReuseSeed }: Props) {
  if (submitting) return <Box>Uploading…</Box>
  if (!job) return <Box muted>The video will appear here.</Box>
  if (job.status === 'done') {
    // Seeds and sound only apply to videos made by the provider that's active now.
    const sameProvider = job.provider === providerName
    return (
      <Result
        job={job}
        qualityLabel={caps?.qualities.find((q) => q.id === job.quality)?.label ?? job.quality}
        hasAudio={sameProvider && !!caps?.has_audio}
        canReuseSeed={sameProvider && !!caps?.supports_seed}
        onReuseSeed={onReuseSeed}
      />
    )
  }
  if (job.status === 'failed') return <Failed job={job} />
  return <InProgress job={job} connectionLost={connectionLost} />
}

function Box({ children, muted }: { children: ReactNode; muted?: boolean }) {
  return (
    <div
      className={`flex aspect-video flex-col items-center justify-center gap-1 rounded-md border border-zinc-300 bg-zinc-50 px-6 text-center text-sm ${
        muted ? 'text-zinc-500' : ''
      }`}
    >
      {children}
    </div>
  )
}

function InProgress({ job, connectionLost }: { job: Job; connectionLost: boolean }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [])

  const elapsed = Math.max(0, Math.floor((now - new Date(job.created_at).getTime()) / 1000))
  const clock = `${Math.floor(elapsed / 60)}:${String(elapsed % 60).padStart(2, '0')}`
  const showProgress = job.status === 'running' && job.progress !== null

  return (
    <Box>
      <p>
        {job.status === 'queued' ? 'Waiting in queue' : 'Generating'}
        {showProgress && ` · ${job.progress}%`} · <span className="tabular-nums">{clock}</span>
      </p>
      {showProgress && (
        <div className="mt-1 h-1 w-48 overflow-hidden rounded bg-zinc-200">
          <div className="h-full bg-zinc-900 transition-[width]" style={{ width: `${job.progress}%` }} />
        </div>
      )}
      <p className="text-zinc-500">{WAIT_HINTS[job.provider] ?? 'This can take a few minutes.'}</p>
      {connectionLost && <p className="text-amber-700">Lost connection to the server, retrying…</p>}
    </Box>
  )
}

function Failed({ job }: { job: Job }) {
  return (
    <div role="alert" className="flex aspect-video flex-col justify-center gap-1 rounded-md border border-red-300 bg-red-50 px-6 text-sm">
      <p className="font-medium text-red-800">{ERROR_TITLES[job.error_code ?? ''] ?? 'Generation failed'}</p>
      <p className="text-red-700">{job.error_message}</p>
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
    `${job.duration_seconds} s`,
    qualityLabel,
    job.cost_usd !== null ? `$${job.cost_usd.toFixed(2)}` : null,
    job.seed !== null ? `seed ${job.seed}` : null,
  ].filter(Boolean)

  return (
    <div>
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
        className="aspect-video w-full rounded-md bg-black"
      />
      <p className="mt-3 text-sm">{job.prompt}</p>
      <p className="mt-1 text-sm text-zinc-500">{details.join(' · ')}</p>
      <div className="mt-3 flex items-center gap-4 text-sm">
        <button
          type="button"
          onClick={() => downloadVideo(job).catch((e: Error) => setDownloadError(e.message))}
          className="rounded-md bg-zinc-900 px-3 py-1.5 text-white hover:bg-zinc-700"
        >
          Download MP4
        </button>
        {canReuseSeed && job.seed !== null && (
          <button type="button" onClick={() => onReuseSeed(job.seed!)} className="underline">
            Reuse seed
          </button>
        )}
        {downloadError && <span className="text-red-700">{downloadError}</span>}
      </div>
    </div>
  )
}
