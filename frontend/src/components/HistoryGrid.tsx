import { mediaUrl, resultUrl, type Job } from '../lib/api'
import { capitalize, formatSeconds, timeAgo } from '../lib/format'
import { card, cardHeading, secondaryButton } from '../lib/ui'
import { RefreshIcon } from './icons'

interface Props {
  jobs: Job[]
  selectedId: string | null
  loading: boolean
  offline: boolean
  onSelect: (job: Job) => void
  onRefresh: () => void
}

export function HistoryGrid({ jobs, selectedId, loading, offline, onSelect, onRefresh }: Props) {
  let body
  if (jobs.length > 0) {
    body = (
      <ul className="grid grid-cols-2 gap-x-3 gap-y-4 sm:grid-cols-3 lg:grid-cols-4 lg:gap-x-5 lg:gap-y-6">
        {jobs.map((job) => (
          <li key={job.id} className="min-w-0">
            <HistoryItem job={job} selected={job.id === selectedId} onSelect={onSelect} />
          </li>
        ))}
      </ul>
    )
  } else if (loading) {
    body = (
      <ul aria-label="Loading history" className="grid grid-cols-2 gap-x-3 gap-y-4 sm:grid-cols-3 lg:grid-cols-4 lg:gap-x-5 lg:gap-y-6">
        {[80, 70, 75, 65].map((width, i) => (
          <li key={i} className={`flex flex-col gap-2 ${i >= 2 ? 'hidden lg:flex' : ''}`}>
            <div className="aspect-video rounded-field bg-sunken" />
            <div className="h-3 rounded-md bg-sunken" style={{ width: `${width}%` }} />
            <div className="h-2.5 w-2/5 rounded-md bg-sunken" />
          </li>
        ))}
      </ul>
    )
  } else {
    body = (
      <div className="flex h-[140px] items-center justify-center rounded-box bg-paper px-6 text-center">
        <p className="text-[15px] text-muted">
          {offline ? "Couldn't load history. Refresh once the API is back." : 'Nothing yet. Your first video or edit will show up here.'}
        </p>
      </div>
    )
  }

  return (
    <section className={`${card} flex flex-col gap-3 lg:gap-4`}>
      <div className="flex items-center justify-between gap-3">
        <h2 className={cardHeading}>History</h2>
        <button type="button" onClick={onRefresh} className={`${secondaryButton} h-9 pointer-coarse:h-11`}>
          <RefreshIcon size={16} />
          {/* Both labels share one grid cell, so the button keeps its width. */}
          <span className="grid">
            <span className={`col-start-1 row-start-1 ${loading ? 'invisible' : ''}`}>Refresh</span>
            <span className={`col-start-1 row-start-1 ${loading ? '' : 'invisible'}`}>Loading…</span>
          </span>
        </button>
      </div>
      {body}
    </section>
  )
}

function HistoryItem({ job, selected, onSelect }: { job: Job; selected: boolean; onSelect: (job: Job) => void }) {
  return (
    <button
      type="button"
      onClick={() => onSelect(job)}
      aria-current={selected ? 'true' : undefined}
      className={`flex w-full cursor-pointer flex-col gap-2 rounded-field text-left lg:gap-2.5 ${
        selected ? 'outline-2 outline-offset-4 outline-ink' : ''
      }`}
    >
      <span className="relative block w-full">
        <img
          // Finished edits show the edited image; everything else the uploaded photo.
          src={(job.kind === 'image' && resultUrl(job)) || mediaUrl(job.image_url)}
          alt=""
          loading="lazy"
          className={`block aspect-video w-full rounded-field bg-sunken object-cover ${job.status === 'failed' ? 'opacity-45' : ''}`}
        />
        {job.status === 'done' && (
          <span className="absolute right-1.5 bottom-1.5 rounded-md bg-ink px-1.5 py-0.5 text-xs font-semibold text-white tabular-nums lg:right-2 lg:bottom-2">
            {job.kind === 'image' ? 'Image' : formatSeconds(job.duration_seconds)}
          </span>
        )}
      </span>
      <span className="flex w-full min-w-0 flex-col gap-0.5">
        <span className="truncate text-sm font-medium" title={job.prompt}>
          {job.prompt}
        </span>
        <Meta job={job} />
      </span>
    </button>
  )
}

function Meta({ job }: { job: Job }) {
  switch (job.status) {
    case 'done':
      return <span className="text-[13px] text-muted">{capitalize(timeAgo(job.created_at))}</span>
    case 'failed':
      return <span className="text-[13px] font-medium text-danger">Failed</span>
    case 'queued':
      return (
        <span className="inline-flex items-center gap-1.5 text-[13px] font-medium text-muted">
          <span aria-hidden="true" className="size-[7px] rounded-full bg-faint" />
          Queued
        </span>
      )
    case 'running':
      return (
        <span className="inline-flex items-center gap-1.5 text-[13px] font-medium text-ink tabular-nums">
          <span aria-hidden="true" className="size-[7px] rounded-full bg-accent" />
          {job.progress !== null ? `Running · ${job.progress}%` : 'Running'}
        </span>
      )
  }
}
