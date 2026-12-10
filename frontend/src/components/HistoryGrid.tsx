import { useEffect, useState } from 'react'
import { mediaUrl, resultUrl, type HistoryFilter, type Job } from '../lib/api'
import { capitalize, formatSeconds, timeAgo } from '../lib/format'
import { ACTION_LABELS } from '../lib/tools'
import { card, cardHeading, secondaryButton } from '../lib/ui'
import { FieldError } from './FieldError'
import { CheckIcon, RefreshIcon, SearchIcon, Spinner, StarIcon, TrashIcon } from './icons'

interface Props {
  jobs: Job[]
  selectedId: string | null
  loading: boolean
  offline: boolean
  filter: HistoryFilter
  onFilterChange: (filter: HistoryFilter) => void
  hasMore: boolean
  loadingMore: boolean
  onLoadMore: () => void
  onSelect: (job: Job) => void
  onRefresh: () => void
  /** Delete several jobs; resolves with what was skipped (still running). */
  onDeleteMany: (ids: string[]) => Promise<{ deleted: string[]; skipped: string[] }>
}

const VIEWS: { id: HistoryFilter['view']; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'video', label: 'Videos' },
  { id: 'image', label: 'Images' },
  { id: 'starred', label: 'Starred' },
]

const GRID = 'grid grid-cols-2 gap-x-3 gap-y-4 sm:grid-cols-3 lg:grid-cols-4 lg:gap-x-5 lg:gap-y-6'
const isFinished = (job: Job) => job.status === 'done' || job.status === 'failed'

export function HistoryGrid({
  jobs,
  selectedId,
  loading,
  offline,
  filter,
  onFilterChange,
  hasMore,
  loadingMore,
  onLoadMore,
  onSelect,
  onRefresh,
  onDeleteMany,
}: Props) {
  // Select mode: tap items to tick them, then delete them together.
  const [selecting, setSelecting] = useState(false)
  const [ticked, setTicked] = useState<Set<string>>(new Set())
  const [confirming, setConfirming] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [message, setMessage] = useState<string | null>(null)

  // The search box waits until typing pauses before asking the server.
  const [search, setSearch] = useState(filter.search)
  useEffect(() => {
    if (search === filter.search) return
    const id = setTimeout(() => onFilterChange({ ...filter, search }), 300)
    return () => clearTimeout(id)
  }, [search, filter, onFilterChange])

  function stopSelecting() {
    setSelecting(false)
    setTicked(new Set())
    setConfirming(false)
  }

  function toggle(job: Job) {
    setConfirming(false)
    setTicked((current) => {
      const next = new Set(current)
      if (next.has(job.id)) next.delete(job.id)
      else next.add(job.id)
      return next
    })
  }

  async function deleteTicked() {
    setDeleting(true)
    try {
      const { skipped } = await onDeleteMany([...ticked])
      setMessage(skipped.length ? `${skipped.length} still running, so not deleted.` : null)
      stopSelecting()
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Delete failed. Please try again.')
    } finally {
      setDeleting(false)
    }
  }

  const filtered = filter.view !== 'all' || filter.search.trim() !== ''
  let body
  if (jobs.length > 0) {
    body = (
      <ul className={GRID}>
        {jobs.map((job) => (
          <li key={job.id} className="min-w-0">
            <HistoryItem
              job={job}
              selected={!selecting && job.id === selectedId}
              selecting={selecting}
              ticked={ticked.has(job.id)}
              onClick={() => (selecting ? toggle(job) : onSelect(job))}
            />
          </li>
        ))}
      </ul>
    )
  } else if (loading) {
    body = (
      <ul aria-label="Loading history" className={GRID}>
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
    let empty = 'Nothing yet. Your first video or edit will show up here.'
    if (offline) empty = "Couldn't load history. Refresh once the API is back."
    else if (filtered) empty = 'Nothing matches. Try another filter or search.'
    body = (
      <div className="flex h-[140px] items-center justify-center rounded-box bg-paper px-6 text-center">
        <p className="text-[15px] text-muted">{empty}</p>
      </div>
    )
  }

  const button = `${secondaryButton} h-9 pointer-coarse:h-11`
  const count = ticked.size

  return (
    <section className={`${card} flex flex-col gap-3 lg:gap-4`}>
      <div className="flex items-center justify-between gap-3">
        <h2 className={cardHeading}>History</h2>
        {selecting ? (
          <div className="flex items-center gap-2">
            <span className="text-sm text-muted tabular-nums" aria-live="polite">
              {count} selected
            </span>
            <button type="button" onClick={stopSelecting} className={button}>
              Cancel
            </button>
          </div>
        ) : (
          <div className="flex items-center gap-2">
            <button type="button" onClick={() => setSelecting(true)} disabled={jobs.length === 0} className={button}>
              Select
            </button>
            <button type="button" onClick={onRefresh} className={button}>
              <RefreshIcon size={16} />
              {/* Both labels share one grid cell, so the button keeps its width. */}
              <span className="grid">
                <span className={`col-start-1 row-start-1 ${loading ? 'invisible' : ''}`}>Refresh</span>
                <span className={`col-start-1 row-start-1 ${loading ? '' : 'invisible'}`}>Loading…</span>
              </span>
            </button>
          </div>
        )}
      </div>

      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <fieldset className="flex gap-1 rounded-box border border-line bg-paper-2 p-1">
          <legend className="sr-only">Show</legend>
          {VIEWS.map((view) => {
            const checked = filter.view === view.id
            return (
              <label
                key={view.id}
                className={`flex h-8 flex-1 cursor-pointer items-center justify-center rounded-field px-3 text-sm has-focus-visible:outline-2 has-focus-visible:outline-ink pointer-coarse:h-10 sm:flex-none ${
                  checked ? 'border border-line-strong bg-surface font-semibold text-ink' : 'font-medium text-muted hover:text-ink'
                }`}
              >
                <input
                  type="radio"
                  name="history-view"
                  value={view.id}
                  checked={checked}
                  onChange={() => onFilterChange({ ...filter, view: view.id })}
                  className="sr-only"
                />
                {view.label}
              </label>
            )
          })}
        </fieldset>
        <label className="relative block sm:w-64">
          <span className="sr-only">Search history</span>
          <SearchIcon size={18} className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-muted" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search prompts and names"
            maxLength={100}
            className="h-10 w-full rounded-field border border-line-strong bg-surface pr-3 pl-9 text-base focus:border-ink focus:outline-3 focus:outline-offset-0 focus:outline-line lg:text-sm"
          />
        </label>
      </div>

      {selecting && count > 0 && (
        <div className="flex flex-col gap-2.5 rounded-box border border-danger-line bg-danger-bg p-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-sm text-danger-ink">
            {confirming
              ? `Delete ${count} ${count === 1 ? 'item' : 'items'} and their files? This can't be undone.`
              : `${count} ${count === 1 ? 'item' : 'items'} selected.`}
          </p>
          <div className="flex gap-2">
            {confirming && (
              <button type="button" onClick={() => setConfirming(false)} className={button}>
                Keep
              </button>
            )}
            <button
              type="button"
              disabled={deleting}
              onClick={() => (confirming ? deleteTicked() : setConfirming(true))}
              className="inline-flex h-9 items-center justify-center gap-1.5 rounded-field bg-danger px-3 text-sm font-semibold text-white hover:bg-danger-ink disabled:opacity-60 pointer-coarse:h-11"
            >
              {deleting ? <Spinner size={16} /> : <TrashIcon size={16} />}
              {confirming ? 'Delete' : `Delete ${count}`}
            </button>
          </div>
        </div>
      )}

      {message && <FieldError>{message}</FieldError>}

      {body}

      {hasMore && jobs.length > 0 && (
        <button type="button" onClick={onLoadMore} disabled={loadingMore} className={`${button} self-center px-5`}>
          {loadingMore && <Spinner size={16} />}
          {loadingMore ? 'Loading…' : 'Load more'}
        </button>
      )}
    </section>
  )
}

function HistoryItem({
  job,
  selected,
  selecting,
  ticked,
  onClick,
}: {
  job: Job
  selected: boolean
  selecting: boolean
  ticked: boolean
  onClick: () => void
}) {
  // Jobs still running can't be deleted, so they can't be ticked either.
  const disabled = selecting && !isFinished(job)
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-current={selected ? 'true' : undefined}
      aria-pressed={selecting ? ticked : undefined}
      className={`flex w-full cursor-pointer flex-col gap-2 rounded-field text-left disabled:cursor-not-allowed disabled:opacity-45 lg:gap-2.5 ${
        selected || ticked ? 'outline-2 outline-offset-4 outline-ink' : ''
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
        {selecting && (
          <span
            aria-hidden="true"
            className={`absolute top-1.5 left-1.5 flex size-6 items-center justify-center rounded-md border-2 lg:top-2 lg:left-2 ${
              ticked ? 'border-ink bg-ink text-white' : 'border-white bg-black/25'
            }`}
          >
            {ticked && <CheckIcon size={16} />}
          </span>
        )}
        {!selecting && job.starred && (
          <span className="absolute top-1.5 left-1.5 rounded-md bg-surface/90 p-1 text-accent lg:top-2 lg:left-2">
            <StarIcon size={14} filled />
            <span className="sr-only">Starred</span>
          </span>
        )}
        {job.status === 'done' && (
          <span className="absolute right-1.5 bottom-1.5 rounded-md bg-ink px-1.5 py-0.5 text-xs font-semibold text-white tabular-nums lg:right-2 lg:bottom-2">
            {job.kind === 'image' ? 'Image' : formatSeconds(job.duration_seconds)}
          </span>
        )}
      </span>
      <span className="flex w-full min-w-0 flex-col gap-0.5">
        <span className="truncate text-sm font-medium" title={job.title ? `${job.title}: ${job.prompt}` : job.prompt}>
          {job.title ?? job.prompt}
        </span>
        <Meta job={job} />
      </span>
    </button>
  )
}

function Meta({ job }: { job: Job }) {
  switch (job.status) {
    case 'done':
      return (
        <span className="text-[13px] text-muted">
          {job.action ? `${ACTION_LABELS[job.action]} · ${timeAgo(job.created_at)}` : capitalize(timeAgo(job.created_at))}
        </span>
      )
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
