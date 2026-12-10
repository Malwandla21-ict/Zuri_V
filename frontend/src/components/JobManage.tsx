import { useState, type FormEvent } from 'react'
import type { Job } from '../lib/api'
import { secondaryButton } from '../lib/ui'
import { FieldError } from './FieldError'
import { PencilIcon, ReuseIcon, Spinner, StarIcon, TrashIcon } from './icons'

export interface ManageActions {
  /** Rename (a blank title removes it) or star the job. */
  onUpdate: (job: Job, changes: { title?: string | null; starred?: boolean }) => Promise<void>
  onDelete: (job: Job) => Promise<void>
  /** Load the job's photo, prompt, model and settings back into the form. */
  onUseAgain: (job: Job) => Promise<void>
}

type Panel = 'none' | 'rename' | 'delete'

const iconButton = `${secondaryButton} size-9 px-0 pointer-coarse:size-11`

/** The Result card's tools for a finished job: star, rename, use again, delete. */
export function JobManage({ job, onUpdate, onDelete, onUseAgain }: { job: Job } & ManageActions) {
  const [panel, setPanel] = useState<Panel>('none')
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [title, setTitle] = useState(job.title ?? '')

  async function run(name: string, action: () => Promise<void>) {
    setBusy(name)
    setError(null)
    try {
      await action()
      setPanel('none')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Something went wrong. Please try again.')
    } finally {
      setBusy(null)
    }
  }

  function openPanel(next: Panel) {
    setError(null)
    setTitle(job.title ?? '')
    setPanel((current) => (current === next ? 'none' : next))
  }

  function saveTitle(event: FormEvent) {
    event.preventDefault()
    run('rename', () => onUpdate(job, { title: title.trim() || null }))
  }

  const what = job.kind === 'image' ? 'image' : 'video'

  return (
    <div className="flex flex-col gap-2.5">
      <div className="flex items-center gap-2" role="toolbar" aria-label={`Manage this ${what}`}>
        <button
          type="button"
          aria-pressed={job.starred}
          aria-label={job.starred ? 'Unstar' : 'Star'}
          title={job.starred ? 'Unstar' : 'Star'}
          disabled={busy === 'star'}
          onClick={() => run('star', () => onUpdate(job, { starred: !job.starred }))}
          className={`${iconButton} ${job.starred ? 'text-accent!' : ''}`}
        >
          <StarIcon size={18} filled={job.starred} />
        </button>
        <button
          type="button"
          aria-label="Rename"
          title="Rename"
          aria-expanded={panel === 'rename'}
          onClick={() => openPanel('rename')}
          className={iconButton}
        >
          <PencilIcon size={18} />
        </button>
        <button
          type="button"
          title="Put this photo, prompt, model and settings back in the form"
          disabled={busy === 'reuse'}
          onClick={() => run('reuse', () => onUseAgain(job))}
          className={`${secondaryButton} h-9 pointer-coarse:h-11`}
        >
          {busy === 'reuse' ? <Spinner size={16} /> : <ReuseIcon size={16} />}
          {job.status === 'failed' ? 'Try again' : 'Use again'}
        </button>
        <button
          type="button"
          aria-label="Delete"
          title="Delete"
          aria-expanded={panel === 'delete'}
          onClick={() => openPanel('delete')}
          className={`${iconButton} hover:text-danger`}
        >
          <TrashIcon size={18} />
        </button>
      </div>

      {panel === 'rename' && (
        <form onSubmit={saveTitle} className="flex flex-col gap-2 sm:flex-row">
          <label htmlFor="job-title" className="sr-only">
            Name
          </label>
          <input
            id="job-title"
            autoFocus
            value={title}
            maxLength={100}
            placeholder="Give it a name"
            onChange={(e) => setTitle(e.target.value)}
            onKeyDown={(e) => e.key === 'Escape' && setPanel('none')}
            className="h-10 min-w-0 flex-1 rounded-field border border-line-strong bg-surface px-3 text-base focus:border-ink focus:outline-3 focus:outline-offset-0 focus:outline-line lg:text-sm"
          />
          <div className="flex gap-2">
            <button type="button" onClick={() => setPanel('none')} className={`${secondaryButton} h-10 flex-1 sm:flex-none`}>
              Cancel
            </button>
            <button
              type="submit"
              disabled={busy === 'rename'}
              className="inline-flex h-10 flex-1 items-center justify-center gap-1.5 rounded-field bg-ink px-4 text-sm font-semibold text-white hover:bg-ink-hover sm:flex-none"
            >
              {busy === 'rename' && <Spinner size={16} />}
              Save
            </button>
          </div>
        </form>
      )}

      {panel === 'delete' && (
        <div className="flex flex-col gap-2.5 rounded-box border border-danger-line bg-danger-bg p-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-sm text-danger-ink">Delete this {what} and its files? This can't be undone.</p>
          <div className="flex gap-2">
            <button type="button" onClick={() => setPanel('none')} className={`${secondaryButton} h-9 flex-1 pointer-coarse:h-11 sm:flex-none`}>
              Keep
            </button>
            <button
              type="button"
              disabled={busy === 'delete'}
              onClick={() => run('delete', () => onDelete(job))}
              className="inline-flex h-9 flex-1 items-center justify-center gap-1.5 rounded-field bg-danger px-3 text-sm font-semibold text-white hover:bg-danger-ink disabled:opacity-60 pointer-coarse:h-11 sm:flex-none"
            >
              {busy === 'delete' ? <Spinner size={16} /> : <TrashIcon size={16} />}
              Delete
            </button>
          </div>
        </div>
      )}

      {error && <FieldError>{error}</FieldError>}
    </div>
  )
}
