import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Header } from './components/Header'
import { HistoryGrid } from './components/HistoryGrid'
import { ImageDropzone } from './components/ImageDropzone'
import { JobStage } from './components/JobStage'
import { PromptInput } from './components/PromptInput'
import { AlertIcon, SparklesIcon } from './components/icons'
import { useJobPolling } from './hooks/useJobPolling'
import { ApiError, createJob, getHealth, listJobs, type Health, type Job } from './lib/api'

export default function App() {
  // --- form state
  // The file and its preview URL change together, so they live together.
  const [image, setImageState] = useState<{ file: File; previewUrl: string } | null>(null)
  const [prompt, setPrompt] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  // --- server state
  const [health, setHealth] = useState<Health | null>(null)
  const [offline, setOffline] = useState(false)
  const [history, setHistory] = useState<Job[]>([])
  const [historyLoading, setHistoryLoading] = useState(true)

  // The job shown on the stage: a fresh one we're polling, or one picked from history.
  const [activeJobId, setActiveJobId] = useState<string | null>(null)
  const [pickedJob, setPickedJob] = useState<Job | null>(null)

  // Fetch history. State is only set after the request returns.
  const loadHistory = useCallback(async () => {
    try {
      setHistory(await listJobs())
      setOffline(false)
    } catch {
      setOffline(true)
    } finally {
      setHistoryLoading(false)
    }
  }, [])

  function handleRefresh() {
    setHistoryLoading(true)
    loadHistory()
  }

  // Runs once on page load (historyLoading already starts as true).
  useEffect(() => {
    getHealth()
      .then((h) => {
        setHealth(h)
        setOffline(false)
      })
      .catch(() => setOffline(true))
    listJobs()
      .then(setHistory)
      .catch(() => setOffline(true))
      .finally(() => setHistoryLoading(false))
  }, [])

  const { job: polledJob, connectionLost } = useJobPolling(activeJobId, loadHistory)
  const stageJob = pickedJob ?? polledJob
  // "Generating" = uploading, or our job hasn't finished yet. One video at a time.
  const jobInFlight =
    activeJobId !== null && (polledJob === null || polledJob.status === 'queued' || polledJob.status === 'running')
  const generating = submitting || jobInFlight

  // An object URL lets <img> show a file that's only in memory.
  // Release the old one whenever the image changes, or it leaks memory.
  function setImage(file: File | null) {
    setImageState((previous) => {
      if (previous) URL.revokeObjectURL(previous.previewUrl)
      return file ? { file, previewUrl: URL.createObjectURL(file) } : null
    })
  }
  const file = image?.file ?? null

  async function handleSubmit(event?: FormEvent) {
    event?.preventDefault()
    if (!file) return setFormError('Please add an image first.')
    if (!prompt.trim()) return setFormError('Please describe the motion you want.')
    if (generating) return

    setFormError(null)
    setSubmitting(true)
    setPickedJob(null)
    try {
      const { job_id } = await createJob(file, prompt.trim())
      setActiveJobId(job_id)
      loadHistory()
    } catch (error) {
      setFormError(error instanceof ApiError ? error.message : 'Something went wrong. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  function handlePick(job: Job) {
    // Picking the job that's currently being polled just shows the live version.
    setPickedJob(job.id === activeJobId ? null : job)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  return (
    <div className="relative isolate overflow-hidden">
      {/* Soft glow behind the page */}
      <div className="pointer-events-none absolute -top-40 left-1/2 -z-10 h-[32rem] w-[56rem] -translate-x-1/2 rounded-full bg-gradient-to-r from-violet-600/20 via-fuchsia-500/10 to-sky-500/20 blur-3xl" />

      <div className="mx-auto max-w-6xl px-5 py-8 sm:px-8">
        <Header health={health} offline={offline} />

        <section className="mt-12 mb-10 max-w-2xl">
          <h2 className="text-4xl font-semibold tracking-tight sm:text-5xl">
            Bring a still image{' '}
            <span className="bg-gradient-to-r from-violet-400 via-fuchsia-400 to-pink-400 bg-clip-text text-transparent">
              to life
            </span>
          </h2>
          <p className="mt-4 text-zinc-400">
            Upload a photo, describe the motion, and Zuri_V generates a short video with the open-source Wan 2.2 model.
          </p>
        </section>

        {offline && (
          <div className="mb-6 flex items-center gap-3 rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-red-200" role="alert">
            <AlertIcon className="size-5 shrink-0" />
            Can't reach the API. If you're running locally, start the backend on port 7860. A free server may also take a minute to wake up.
          </div>
        )}

        <div className="grid gap-6 lg:grid-cols-2">
          <form onSubmit={handleSubmit} className="flex flex-col gap-5">
            <ImageDropzone
              file={file}
              previewUrl={image?.previewUrl ?? null}
              disabled={generating}
              onSelect={(f) => {
                setImage(f)
                setFormError(null)
              }}
              onClear={() => setImage(null)}
              onError={setFormError}
            />
            <PromptInput value={prompt} disabled={generating} onChange={setPrompt} onSubmitShortcut={() => handleSubmit()} />

            {formError && (
              <p className="flex items-center gap-2 text-sm text-red-300" role="alert">
                <AlertIcon className="size-4 shrink-0" /> {formError}
              </p>
            )}

            <button
              type="submit"
              disabled={generating || !file || !prompt.trim()}
              className="flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-violet-500 to-pink-500 px-5 py-3.5 font-semibold text-white shadow-lg shadow-violet-500/20 transition hover:brightness-110 active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-40 disabled:shadow-none"
            >
              <SparklesIcon className="size-5" />
              {generating ? 'Generating…' : 'Generate video'}
            </button>
            <p className="-mt-2 text-center text-xs text-zinc-500">Tip: Ctrl + Enter in the prompt box also generates.</p>
          </form>

          <JobStage
            job={stageJob}
            submitting={!pickedJob && (submitting || (activeJobId !== null && polledJob === null))}
            connectionLost={!pickedJob && connectionLost}
            isMock={health?.provider === 'mock'}
          />
        </div>

        <div className="mt-16">
          <HistoryGrid
            jobs={history}
            selectedId={stageJob?.id ?? null}
            loading={historyLoading}
            onSelect={handlePick}
            onRefresh={handleRefresh}
          />
        </div>

        <footer className="mt-16 border-t border-zinc-900 pt-6 text-xs text-zinc-500">
          Built with React, FastAPI and Wan 2.2 on Hugging Face. Free-tier demo: history may reset when the server restarts.
        </footer>
      </div>
    </div>
  )
}
