import { useEffect, useState, type ReactNode } from 'react'
import { downloadVideo, mediaUrl, type Job } from '../lib/api'

interface Props {
  job: Job | null
  submitting: boolean
  connectionLost: boolean
  isMock: boolean
  onReuseSeed: (seed: number) => void
}

/** Right-hand column: placeholder, progress, the finished video, or an error. */
export function JobStage({ job, submitting, connectionLost, isMock, onReuseSeed }: Props) {
  if (submitting) return <Box>Uploading…</Box>
  if (!job) return <Box muted>The video will appear here.</Box>
  if (job.status === 'done') return <Result job={job} onReuseSeed={onReuseSeed} />
  if (job.status === 'failed') return <Failed job={job} />
  return <InProgress job={job} connectionLost={connectionLost} isMock={isMock} />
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

function InProgress({ job, connectionLost, isMock }: { job: Job; connectionLost: boolean; isMock: boolean }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [])

  const elapsed = Math.max(0, Math.floor((now - new Date(job.created_at).getTime()) / 1000))
  const clock = `${Math.floor(elapsed / 60)}:${String(elapsed % 60).padStart(2, '0')}`

  return (
    <Box>
      <p>
        {job.status === 'queued' ? 'Waiting in queue' : 'Generating'} · <span className="tabular-nums">{clock}</span>
      </p>
      <p className="text-zinc-500">{isMock ? 'The mock provider takes a few seconds.' : 'This usually takes 1–5 minutes.'}</p>
      {connectionLost && <p className="text-amber-700">Lost connection to the server, retrying…</p>}
    </Box>
  )
}

function Failed({ job }: { job: Job }) {
  const title = job.error_code === 'quota_exceeded' ? 'Out of GPU quota' : 'Generation failed'
  return (
    <div role="alert" className="flex aspect-video flex-col justify-center gap-1 rounded-md border border-red-300 bg-red-50 px-6 text-sm">
      <p className="font-medium text-red-800">{title}</p>
      <p className="text-red-700">{job.error_message}</p>
    </div>
  )
}

function Result({ job, onReuseSeed }: { job: Job; onReuseSeed: (seed: number) => void }) {
  const [downloadError, setDownloadError] = useState<string | null>(null)

  return (
    <div>
      <video
        key={job.id}
        src={mediaUrl(job.video_url!)}
        poster={mediaUrl(job.image_url)}
        controls
        autoPlay
        loop
        muted
        playsInline
        className="aspect-video w-full rounded-md bg-black"
      />
      <p className="mt-3 text-sm">{job.prompt}</p>
      <p className="mt-1 text-sm text-zinc-500">
        {job.duration_seconds.toFixed(1)} s{job.seed !== null && ` · seed ${job.seed}`}
      </p>
      <div className="mt-3 flex items-center gap-4 text-sm">
        <button
          type="button"
          onClick={() => downloadVideo(job).catch((e: Error) => setDownloadError(e.message))}
          className="rounded-md bg-zinc-900 px-3 py-1.5 text-white hover:bg-zinc-700"
        >
          Download MP4
        </button>
        {job.seed !== null && (
          <button type="button" onClick={() => onReuseSeed(job.seed!)} className="underline">
            Reuse seed
          </button>
        )}
        {downloadError && <span className="text-red-700">{downloadError}</span>}
      </div>
    </div>
  )
}
