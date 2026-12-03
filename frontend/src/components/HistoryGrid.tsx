import { mediaUrl, type Job } from '../lib/api'
import { timeAgo } from '../lib/format'
import { RefreshIcon } from './icons'

interface Props {
  jobs: Job[]
  selectedId: string | null
  loading: boolean
  onSelect: (job: Job) => void
  onRefresh: () => void
}

export function HistoryGrid({ jobs, selectedId, loading, onSelect, onRefresh }: Props) {
  return (
    <section aria-labelledby="history-heading">
      <div className="mb-4 flex items-center justify-between">
        <h2 id="history-heading" className="text-lg font-semibold tracking-tight">
          History
        </h2>
        <button
          type="button"
          onClick={onRefresh}
          className="flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm text-zinc-400 transition hover:bg-zinc-900 hover:text-zinc-100"
        >
          <RefreshIcon className={`size-4 ${loading ? 'animate-spin' : ''}`} /> Refresh
        </button>
      </div>

      {jobs.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-zinc-800 px-6 py-10 text-center text-sm text-zinc-500">
          {loading ? 'Loading…' : 'No videos yet. Your generations will show up here.'}
        </p>
      ) : (
        <ul className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
          {jobs.map((job) => (
            <li key={job.id}>
              <HistoryCard job={job} selected={job.id === selectedId} onSelect={() => onSelect(job)} />
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

const STATUS_STYLES: Record<Job['status'], string> = {
  queued: 'bg-zinc-800/90 text-zinc-300',
  running: 'bg-violet-500/90 text-white',
  done: 'bg-emerald-500/90 text-white',
  failed: 'bg-red-500/90 text-white',
}

function HistoryCard({ job, selected, onSelect }: { job: Job; selected: boolean; onSelect: () => void }) {
  return (
    <button
      type="button"
      onClick={onSelect}
      className={`group w-full overflow-hidden rounded-xl border text-left transition hover:-translate-y-0.5 hover:border-zinc-600 focus-visible:ring-2 focus-visible:ring-violet-500 focus-visible:outline-none ${
        selected ? 'border-violet-500 ring-1 ring-violet-500' : 'border-zinc-800'
      }`}
    >
      <div className="relative aspect-video bg-zinc-900">
        {job.status === 'done' && job.video_url ? (
          // Plays on hover, like a video site preview.
          <video
            src={mediaUrl(job.video_url)}
            poster={mediaUrl(job.image_url)}
            muted
            loop
            playsInline
            preload="none"
            onMouseEnter={(e) => void e.currentTarget.play().catch(() => {})}
            onMouseLeave={(e) => {
              e.currentTarget.pause()
              e.currentTarget.currentTime = 0
            }}
            className="size-full object-cover"
          />
        ) : (
          <img
            src={mediaUrl(job.image_url)}
            alt=""
            loading="lazy"
            className={`size-full object-cover ${job.status === 'failed' ? 'opacity-40 grayscale' : 'opacity-70'}`}
          />
        )}
        {job.status !== 'done' && (
          <span className={`absolute top-2 left-2 rounded-md px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${STATUS_STYLES[job.status]}`}>
            {job.status}
          </span>
        )}
      </div>
      <div className="bg-zinc-900/60 px-3 py-2.5">
        <p className="truncate text-sm text-zinc-200" title={job.prompt}>
          {job.prompt}
        </p>
        <p className="mt-0.5 text-xs text-zinc-500">{timeAgo(job.created_at)}</p>
      </div>
    </button>
  )
}
