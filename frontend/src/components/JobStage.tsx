import { useState, type ReactNode } from 'react'
import { downloadVideo, mediaUrl, type Job } from '../lib/api'
import { formatDuration, useElapsed } from '../hooks/useElapsed'
import { AlertIcon, DownloadIcon, FilmIcon, HourglassIcon } from './icons'

interface Props {
  job: Job | null
  submitting: boolean
  connectionLost: boolean
  isMock: boolean
}

/** The right-hand "stage": empty state → progress → video (or a friendly error). */
export function JobStage({ job, submitting, connectionLost, isMock }: Props) {
  if (submitting) return <Progress step={0} job={null} connectionLost={false} isMock={isMock} />
  if (!job) return <EmptyState />
  if (job.status === 'done') return <VideoResult job={job} />
  if (job.status === 'failed') return <FailedState job={job} />
  return <Progress step={job.status === 'queued' ? 1 : 2} job={job} connectionLost={connectionLost} isMock={isMock} />
}

function Panel({ children }: { children: ReactNode }) {
  return (
    <div className="flex h-full min-h-[22rem] flex-col overflow-hidden rounded-2xl border border-zinc-800 bg-zinc-900/60">
      {children}
    </div>
  )
}

function EmptyState() {
  return (
    <Panel>
      <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
        <div className="rounded-2xl bg-zinc-800/60 p-4 ring-1 ring-white/5">
          <FilmIcon className="size-8 text-zinc-500" />
        </div>
        <p className="font-medium text-zinc-300">Your video will appear here</p>
        <p className="max-w-xs text-sm text-zinc-500">
          Upload an image, describe how it should move, and press Generate.
        </p>
      </div>
    </Panel>
  )
}

const STEPS = ['Uploading', 'Waiting in queue', 'Generating video']

function Progress({
  step,
  job,
  connectionLost,
  isMock,
}: {
  step: number
  job: Job | null
  connectionLost: boolean
  isMock: boolean
}) {
  const elapsed = useElapsed(job?.created_at ?? null, true)

  return (
    <Panel>
      <div className="relative aspect-video w-full overflow-hidden bg-zinc-950">
        {job && <img src={mediaUrl(job.image_url)} alt="" className="size-full object-contain opacity-40 blur-[1px]" />}
        {/* Shimmer sweep: there's no real % progress, so we show "working" motion instead. */}
        <div className="absolute inset-0 overflow-hidden">
          <div className="animate-shimmer h-full w-1/2 bg-gradient-to-r from-transparent via-violet-400/15 to-transparent" />
        </div>
        <div className="absolute inset-0 flex items-center justify-center">
          <div className="size-12 animate-spin rounded-full border-2 border-white/15 border-t-violet-400" />
        </div>
      </div>

      <div className="flex flex-1 flex-col gap-4 p-5" aria-live="polite">
        <ol className="space-y-2.5">
          {STEPS.map((label, index) => {
            const state = index < step ? 'done' : index === step ? 'active' : 'todo'
            return (
              <li key={label} className="flex items-center gap-3 text-sm">
                <span
                  className={`flex size-5 items-center justify-center rounded-full text-[10px] font-bold ${
                    state === 'done'
                      ? 'bg-violet-500 text-white'
                      : state === 'active'
                        ? 'bg-violet-500/20 text-violet-300 ring-1 ring-violet-400'
                        : 'bg-zinc-800 text-zinc-500'
                  }`}
                >
                  {state === 'done' ? '✓' : index + 1}
                </span>
                <span className={state === 'todo' ? 'text-zinc-500' : 'text-zinc-200'}>
                  {label}
                  {state === 'active' && <span className="animate-pulse">…</span>}
                </span>
              </li>
            )
          })}
        </ol>

        <div className="mt-auto flex items-center justify-between text-xs text-zinc-500">
          <span>{isMock ? 'Demo mode: about 8 seconds' : 'Usually 1–5 minutes, plus queue time'}</span>
          {job && <span className="tabular-nums">{formatDuration(elapsed)}</span>}
        </div>
        {connectionLost && (
          <p className="rounded-lg bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
            Lost connection to the server. Still retrying…
          </p>
        )}
      </div>
    </Panel>
  )
}

function FailedState({ job }: { job: Job }) {
  const isQuota = job.error_code === 'quota_exceeded'
  return (
    <Panel>
      <div className="flex flex-1 flex-col items-center justify-center gap-4 p-8 text-center" role="alert">
        <div className={`rounded-2xl p-4 ring-1 ${isQuota ? 'bg-amber-500/10 ring-amber-500/20' : 'bg-red-500/10 ring-red-500/20'}`}>
          {isQuota ? <HourglassIcon className="size-8 text-amber-300" /> : <AlertIcon className="size-8 text-red-300" />}
        </div>
        <div>
          <p className="font-semibold text-zinc-100">{isQuota ? 'Out of free GPU time' : "This video couldn't be made"}</p>
          <p className="mt-2 max-w-sm text-sm text-zinc-400">{job.error_message}</p>
        </div>
        {isQuota && (
          <p className="max-w-sm text-xs text-zinc-500">
            Zuri_V runs on Hugging Face's free GPUs, which allow only a few videos a day.
          </p>
        )}
      </div>
    </Panel>
  )
}

function VideoResult({ job }: { job: Job }) {
  const [downloading, setDownloading] = useState(false)
  const [downloadError, setDownloadError] = useState<string | null>(null)

  async function handleDownload() {
    setDownloading(true)
    setDownloadError(null)
    try {
      await downloadVideo(job)
    } catch (error) {
      setDownloadError(error instanceof Error ? error.message : 'Download failed.')
    } finally {
      setDownloading(false)
    }
  }

  return (
    <Panel>
      <video
        key={job.id}
        src={mediaUrl(job.video_url!)}
        poster={mediaUrl(job.image_url)}
        controls
        autoPlay
        loop
        muted
        playsInline
        className="aspect-video w-full bg-black object-contain"
      />
      <div className="flex flex-1 flex-col gap-4 p-5">
        <p className="text-sm text-zinc-300">
          <span className="text-zinc-500">Prompt: </span>
          {job.prompt}
        </p>
        <div className="mt-auto flex items-center gap-3">
          <button
            type="button"
            onClick={handleDownload}
            disabled={downloading}
            className="flex items-center gap-2 rounded-xl bg-white px-4 py-2.5 text-sm font-semibold text-zinc-900 transition hover:bg-zinc-200 disabled:opacity-60"
          >
            <DownloadIcon className="size-4" />
            {downloading ? 'Downloading…' : 'Download MP4'}
          </button>
          {downloadError && <span className="text-xs text-red-300">{downloadError}</span>}
        </div>
      </div>
    </Panel>
  )
}
