import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Header } from './components/Header'
import { HistoryGrid } from './components/HistoryGrid'
import { ImageDropzone } from './components/ImageDropzone'
import { JobStage } from './components/JobStage'
import { SettingsPanel } from './components/SettingsPanel'
import { useJobPolling } from './hooks/useJobPolling'
import { ApiError, createJob, getHealth, listJobs, type Health, type Job } from './lib/api'

const MAX_PROMPT_LENGTH = 500

interface SelectedImage {
  file: File
  previewUrl: string
  width?: number
  height?: number
}

export default function App() {
  // Form
  const [image, setImageState] = useState<SelectedImage | null>(null)
  const [prompt, setPrompt] = useState('')
  const [duration, setDuration] = useState(2)
  const [quality, setQuality] = useState<string | null>(null)
  const [seed, setSeed] = useState('')
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  // Server
  const [health, setHealth] = useState<Health | null>(null)
  const [offline, setOffline] = useState(false)
  const [history, setHistory] = useState<Job[]>([])
  const [historyLoading, setHistoryLoading] = useState(true)

  // The job on the right: the one we're polling, or one clicked in history.
  const [activeJobId, setActiveJobId] = useState<string | null>(null)
  const [pickedJob, setPickedJob] = useState<Job | null>(null)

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

  useEffect(() => {
    getHealth()
      .then((h) => {
        setHealth(h)
        setOffline(false)
        // Start from the provider's own defaults.
        setDuration(h.capabilities.default_duration)
        setQuality(h.capabilities.qualities[0]?.id ?? null)
      })
      .catch(() => setOffline(true))
    listJobs()
      .then(setHistory)
      .catch(() => setOffline(true))
      .finally(() => setHistoryLoading(false))
  }, [])

  const { job: polledJob, connectionLost } = useJobPolling(activeJobId, loadHistory)
  const stageJob = pickedJob ?? polledJob
  const jobInFlight =
    activeJobId !== null && (polledJob === null || polledJob.status === 'queued' || polledJob.status === 'running')
  const generating = submitting || jobInFlight

  function setImage(file: File | null) {
    // Object URLs keep the file in memory until revoked.
    if (image) URL.revokeObjectURL(image.previewUrl)
    if (!file) return setImageState(null)

    const previewUrl = URL.createObjectURL(file)
    setImageState({ file, previewUrl })

    // Read the pixel size for the output-size and quota estimate.
    const probe = new Image()
    probe.onload = () =>
      setImageState((current) =>
        current?.previewUrl === previewUrl ? { ...current, width: probe.naturalWidth, height: probe.naturalHeight } : current,
      )
    probe.src = previewUrl
  }

  async function handleSubmit(event?: FormEvent) {
    event?.preventDefault()
    if (generating) return
    if (!image) return setFormError('Add an image first.')
    if (!prompt.trim()) return setFormError('Describe the motion you want.')

    const supportsSeed = health?.capabilities.supports_seed ?? false
    const seedNumber = !supportsSeed || seed.trim() === '' ? null : Number(seed)
    if (seedNumber !== null && (!Number.isInteger(seedNumber) || seedNumber < 0 || seedNumber > 2147483647)) {
      setSettingsOpen(true)
      return setFormError('Seed must be a whole number between 0 and 2147483647.')
    }

    setFormError(null)
    setSubmitting(true)
    setPickedJob(null)
    try {
      const { job_id } = await createJob(image.file, prompt.trim(), {
        durationSeconds: duration,
        seed: seedNumber,
        quality,
      })
      setActiveJobId(job_id)
      loadHistory()
    } catch (error) {
      setFormError(error instanceof ApiError ? error.message : 'Something went wrong. Try again.')
    } finally {
      setSubmitting(false)
    }
  }

  function handlePick(job: Job) {
    setPickedJob(job.id === activeJobId ? null : job)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  function handleReuseSeed(value: number) {
    setSeed(String(value))
    setSettingsOpen(true)
  }

  const imageSize = image?.width && image.height ? { width: image.width, height: image.height } : null

  return (
    <>
      <Header health={health} offline={offline} />

      <main className="mx-auto max-w-5xl px-5 py-8">
        {offline && (
          <p role="alert" className="mb-6 rounded-md border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-800">
            Can't reach the API. Locally, start the backend on port 7860. A sleeping free server can take a minute to
            wake up.
          </p>
        )}

        <div className="grid gap-8 md:grid-cols-2">
          <form onSubmit={handleSubmit} className="space-y-4">
            <ImageDropzone
              previewUrl={image?.previewUrl ?? null}
              fileName={image?.file.name ?? null}
              disabled={generating}
              onSelect={(file) => {
                setImage(file)
                setFormError(null)
              }}
              onClear={() => setImage(null)}
              onError={setFormError}
            />

            <div>
              <label htmlFor="prompt" className="flex justify-between text-sm">
                <span>Motion prompt</span>
                <span className="text-zinc-500 tabular-nums">
                  {prompt.length}/{MAX_PROMPT_LENGTH}
                </span>
              </label>
              <textarea
                id="prompt"
                rows={3}
                maxLength={MAX_PROMPT_LENGTH}
                value={prompt}
                disabled={generating}
                onChange={(e) => setPrompt(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) handleSubmit()
                }}
                placeholder="The person smiles and slowly turns their head"
                className="mt-1 block w-full resize-y rounded-md border border-zinc-300 px-3 py-2 placeholder:text-zinc-400 disabled:bg-zinc-50"
              />
            </div>

            {health && (
              <SettingsPanel
                caps={health.capabilities}
                open={settingsOpen}
                onToggle={setSettingsOpen}
                duration={duration}
                onDurationChange={setDuration}
                quality={quality}
                onQualityChange={setQuality}
                seed={seed}
                onSeedChange={setSeed}
                imageSize={imageSize}
                disabled={generating}
              />
            )}

            {formError && (
              <p role="alert" className="text-sm text-red-700">
                {formError}
              </p>
            )}

            <button
              type="submit"
              disabled={generating || !image || !prompt.trim()}
              className="w-full rounded-md bg-zinc-900 px-4 py-2.5 font-medium text-white hover:bg-zinc-700 disabled:cursor-not-allowed disabled:opacity-40"
            >
              {generating ? 'Generating…' : 'Generate'}
            </button>
          </form>

          <JobStage
            job={stageJob}
            submitting={!pickedJob && (submitting || (activeJobId !== null && polledJob === null))}
            connectionLost={!pickedJob && connectionLost}
            caps={health?.capabilities ?? null}
            providerName={health?.provider ?? null}
            onReuseSeed={handleReuseSeed}
          />
        </div>

        <div className="mt-12 border-t border-zinc-200 pt-8">
          <HistoryGrid
            jobs={history}
            selectedId={stageJob?.id ?? null}
            loading={historyLoading}
            onSelect={handlePick}
            onRefresh={() => {
              setHistoryLoading(true)
              loadHistory()
            }}
          />
        </div>
      </main>
    </>
  )
}
