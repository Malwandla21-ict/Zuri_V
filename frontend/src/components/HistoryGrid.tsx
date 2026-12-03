import { mediaUrl, type Job } from '../lib/api'
import { timeAgo } from '../lib/format'

interface Props {
  jobs: Job[]
  selectedId: string | null
  loading: boolean
  onSelect: (job: Job) => void
  onRefresh: () => void
}

export function HistoryGrid({ jobs, selectedId, loading, onSelect, onRefresh }: Props) {
  return (
    <section>
      <div className="mb-3 flex items-baseline justify-between">
        <h2 className="font-semibold">History</h2>
        <button type="button" onClick={onRefresh} className="text-sm underline">
          {loading ? 'Loading…' : 'Refresh'}
        </button>
      </div>

      {jobs.length === 0 ? (
        <p className="text-sm text-zinc-500">{loading ? 'Loading…' : 'No videos yet.'}</p>
      ) : (
        <ul className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4">
          {jobs.map((job) => (
            <li key={job.id}>
              <button
                type="button"
                onClick={() => onSelect(job)}
                className={`w-full text-left ${job.id === selectedId ? 'outline-2 outline-offset-2 outline-zinc-900' : ''}`}
              >
                <img
                  src={mediaUrl(job.image_url)}
                  alt=""
                  loading="lazy"
                  className={`aspect-video w-full rounded-md bg-zinc-100 object-cover ${job.status === 'failed' ? 'opacity-50' : ''}`}
                />
                <p className="mt-1.5 truncate text-sm" title={job.prompt}>
                  {job.prompt}
                </p>
                <p className="text-xs text-zinc-500">
                  {job.status === 'done' ? timeAgo(job.created_at) : <span className="capitalize">{job.status}</span>}
                </p>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
