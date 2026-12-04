import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { FieldError } from './components/FieldError'
import { Header } from './components/Header'
import { HistoryGrid } from './components/HistoryGrid'
import { Spinner, WifiOffIcon } from './components/icons'
import { ImageDropzone } from './components/ImageDropzone'
import { JobStage } from './components/JobStage'
import { ModeSwitch, type Mode } from './components/ModeSwitch'
import { EditSettingsPanel, SettingsPanel } from './components/SettingsPanel'
import { useJobPolling } from './hooks/useJobPolling'
import { ApiError, createEdit, createJob, fetchResultFile, getHealth, listJobs, type Health, type Job } from './lib/api'
import { card, cardHeading, dangerSecondaryButton } from './lib/ui'

const MAX_PROMPT_LENGTH = 500
const PROMPT_WARN_LENGTH = 450
const MIN_SIDE_PIXELS = 8 // xAI needs each side to be at least 8 px...

/** Words that change between the two modes. */
const COPY = {
  video: {
    heading: 'New video',
    promptLabel: 'Motion prompt',
    placeholder: 'The person smiles and slowly turns their head',
    emptyPrompt: 'Describe the motion you want.',
    action: 'Generate',
    busy: 'Generating…',
    hint: 'Add a photo and a prompt to generate.',
  },
  edit: {
    heading: 'Edit image',
    promptLabel: 'Edit prompt',
    placeholder: 'Make it look like an oil painting',
    emptyPrompt: 'Describe the edit you want.',
    action: 'Edit image',
    busy: 'Editing…',
    hint: 'Add a photo and a prompt to edit.',
  },
}

interface SelectedImage {
  file: File
  previewUrl: string
  width?: number
  height?: number
}

const isDesktop = () => window.matchMedia('(min-width: 1024px)').matches
const scrollBehavior = (): ScrollBehavior =>
  window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'

export default function App() {
  // Form
  const [mode, setMode] = useState<Mode>('video')
  const [image, setImageState] = useState<SelectedImage | null>(null)
  // Each mode keeps its own prompt: a motion prompt makes a poor edit instruction.
  const [prompts, setPrompts] = useState<Record<Mode, string>>({ video: '', edit: '' })
  const [duration, setDuration] = useState(2)
  const [quality, setQuality] = useState<string | null>(null)
  const [seed, setSeed] = useState('')
  const [editQuality, setEditQuality] = useState<string | null>(null)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  // Server
  const [health, setHealth] = useState<Health | null>(null)
  const [offline, setOffline] = useState(false)
  const [history, setHistory] = useState<Job[]>([])
  const [historyLoading, setHistoryLoading] = useState(true)

  // The job in the result card: the one we're polling, or one picked from history.
  const [activeJobId, setActiveJobId] = useState<string | null>(null)
  const [pickedJob, setPickedJob] = useState<Job | null>(null)

  const resultRef = useRef<HTMLElement>(null)
  const defaultsApplied = useRef(false)

  const loadHistory = useCallback(
    () =>
      listJobs()
        .then((jobs) => {
          setHistory(jobs)
          setOffline(false)
        })
        .catch(() => setOffline(true))
        .finally(() => setHistoryLoading(false)),
    [],
  )

  const loadHealth = useCallback(
    () =>
      getHealth()
        .then((h) => {
          setHealth(h)
          setOffline(false)
          // Start from the provider's own defaults (once, so a retry keeps the user's choices).
          if (!defaultsApplied.current) {
            defaultsApplied.current = true
            setDuration(h.capabilities.default_duration)
            setQuality(h.capabilities.qualities[0]?.id ?? null)
            setEditQuality(h.image_edit?.qualities[0]?.id ?? null)
          }
        })
        .catch(() => setOffline(true)),
    [],
  )

  useEffect(() => {
    loadHealth()
    loadHistory()
  }, [loadHealth, loadHistory])

  function retryConnection() {
    setHistoryLoading(true)
    loadHealth()
    loadHistory()
  }

  // Edit mode only exists when the provider can edit images (not on hf_space).
  const editCaps = health?.image_edit ?? null
  const activeMode: Mode = editCaps ? mode : 'video'
  const copy = COPY[activeMode]
  const prompt = prompts[activeMode]
  const setPrompt = (text: string) => setPrompts((current) => ({ ...current, [activeMode]: text }))

  const { job: polledJob, connectionLost } = useJobPolling(activeJobId, loadHistory)
  const stageJob = pickedJob ?? polledJob
  const jobInFlight =
    activeJobId !== null && (polledJob === null || polledJob.status === 'queued' || polledJob.status === 'running')
  const generating = submitting || jobInFlight

  // Show live progress for the active job in history too.
  const historyView = polledJob ? history.map((job) => (job.id === polledJob.id ? polledJob : job)) : history

  /** Bring the result into view: on phones it sits below the form. */
  function revealResult() {
    if (isDesktop()) return
    resultRef.current?.scrollIntoView({ behavior: scrollBehavior(), block: 'start' })
  }

  function setImage(file: File | null) {
    // Object URLs keep the file in memory until revoked.
    if (image) URL.revokeObjectURL(image.previewUrl)
    if (!file) return setImageState(null)

    const previewUrl = URL.createObjectURL(file)
    setImageState({ file, previewUrl })

    // Read the pixel size for the preview footer and the output-size and quota estimate.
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
    if (!prompt.trim()) return setFormError(copy.emptyPrompt)

    if (activeMode === 'edit') return submitEdit(image)

    const supportsSeed = health?.capabilities.supports_seed ?? false
    const seedNumber = !supportsSeed || seed.trim() === '' ? null : Number(seed)
    if (seedNumber !== null && (!Number.isInteger(seedNumber) || seedNumber < 0 || seedNumber > 2147483647)) {
      setSettingsOpen(true)
      return setFormError('Seed must be a whole number between 0 and 2147483647.')
    }

    setFormError(null)
    setSubmitting(true)
    setPickedJob(null)
    revealResult()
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

  async function submitEdit(image: SelectedImage) {
    // xAI refuses tiny images; catch that here instead of after an upload.
    const minPixels = editCaps?.min_pixels ?? 0
    if (image.width && image.height && (image.width * image.height < minPixels || Math.min(image.width, image.height) < MIN_SIDE_PIXELS)) {
      return setFormError(
        `This image is too small to edit (${image.width} × ${image.height}). It needs at least ${minPixels} pixels, e.g. 23 × 23.`,
      )
    }

    setFormError(null)
    setSubmitting(true)
    setPickedJob(null)
    revealResult()
    try {
      const { job_id } = await createEdit(image.file, prompt.trim(), editQuality)
      setActiveJobId(job_id)
      loadHistory()
    } catch (error) {
      setFormError(error instanceof ApiError ? error.message : 'Something went wrong. Try again.')
    } finally {
      setSubmitting(false)
    }
  }

  /** "Animate this": load an edited image into the form as the photo for a new video. */
  async function handleAnimate(job: Job) {
    const file = await fetchResultFile(job)
    setImage(file)
    setMode('video')
    setFormError(null)
    window.scrollTo({ top: 0, behavior: scrollBehavior() })
  }

  function handlePick(job: Job) {
    setPickedJob(job.id === activeJobId ? null : job)
    if (isDesktop()) window.scrollTo({ top: 0, behavior: scrollBehavior() })
    else revealResult()
  }

  function handleReuseSeed(value: number) {
    setSeed(String(value))
    setSettingsOpen(true)
  }

  const imageSize = image?.width && image.height ? { width: image.width, height: image.height } : null
  const waitingForApi = offline && !health
  const canGenerate = !generating && !!image && !!prompt.trim() && !waitingForApi

  let generateHint: string | null = null
  if (!generating) {
    if (waitingForApi) generateHint = 'Settings appear once the API is back.'
    else if (!image || !prompt.trim()) generateHint = copy.hint
  }

  let generateClass = 'bg-line text-faint cursor-not-allowed'
  if (generating) generateClass = 'bg-ink-hover text-white cursor-progress'
  else if (canGenerate) generateClass = 'bg-ink text-white hover:bg-ink-hover cursor-pointer'

  return (
    <>
      <Header health={health} offline={offline} />

      <main className="mx-auto w-full max-w-6xl px-4 pt-4 pb-8 md:px-6 lg:pt-8 lg:pb-16">
        <div className="mx-auto flex w-full max-w-2xl flex-col gap-4 lg:max-w-none lg:gap-6">
          {offline && <OfflineBanner onRetry={retryConnection} />}

          <div className="flex flex-col gap-4 lg:grid lg:grid-cols-[minmax(0,380px)_minmax(0,1fr)] lg:items-start lg:gap-6 xl:grid-cols-[420px_minmax(0,1fr)]">
            <form onSubmit={handleSubmit} aria-busy={generating} className={`${card} flex flex-col gap-5 lg:sticky lg:top-6`}>
              <h2 className={cardHeading}>{copy.heading}</h2>

              {editCaps && (
                <ModeSwitch
                  mode={activeMode}
                  disabled={generating}
                  onChange={(next) => {
                    setMode(next)
                    setFormError(null)
                  }}
                />
              )}

              <ImageDropzone
                file={image?.file ?? null}
                previewUrl={image?.previewUrl ?? null}
                dimensions={imageSize}
                disabled={generating}
                onSelect={(file) => {
                  setImage(file)
                  setFormError(null)
                }}
                onClear={() => setImage(null)}
              />

              <div className="flex flex-col gap-2">
                <div className="flex items-baseline justify-between">
                  <label htmlFor="prompt" className="text-sm font-semibold">
                    {copy.promptLabel}
                  </label>
                  <span
                    className={`text-[13px] tabular-nums ${
                      prompt.length >= PROMPT_WARN_LENGTH ? 'font-semibold text-[#8A4B00]' : 'text-muted'
                    }`}
                  >
                    {prompt.length} / {MAX_PROMPT_LENGTH}
                  </span>
                </div>
                <textarea
                  id="prompt"
                  rows={4}
                  maxLength={MAX_PROMPT_LENGTH}
                  value={prompt}
                  disabled={generating}
                  onChange={(e) => setPrompt(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) handleSubmit()
                  }}
                  placeholder={copy.placeholder}
                  className="block min-h-28 w-full resize-y rounded-field border border-line-strong bg-surface px-3.5 py-3 text-base leading-[1.45] focus:border-ink focus:outline-3 focus:outline-offset-0 focus:outline-line disabled:resize-none disabled:border-line disabled:bg-paper-2 disabled:text-muted lg:text-[15px]"
                />
              </div>

              {health && activeMode === 'edit' && editCaps && (
                <EditSettingsPanel
                  caps={editCaps}
                  open={settingsOpen}
                  onToggle={setSettingsOpen}
                  quality={editQuality}
                  onQualityChange={setEditQuality}
                  disabled={generating}
                />
              )}

              {health && activeMode === 'video' && (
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

              {formError && <FieldError>{formError}</FieldError>}

              <div className="flex flex-col gap-2">
                <button
                  type="submit"
                  disabled={!canGenerate}
                  className={`inline-flex h-[52px] w-full items-center justify-center gap-2.5 rounded-box text-base font-semibold lg:h-12 ${generateClass}`}
                >
                  {generating ? (
                    <>
                      <Spinner size={18} />
                      {copy.busy}
                    </>
                  ) : (
                    copy.action
                  )}
                </button>
                {generateHint ? (
                  <p className="text-center text-[13px] text-muted">{generateHint}</p>
                ) : (
                  !generating && (
                    <p className="hidden text-center text-[13px] text-muted pointer-fine:block">
                      or press Ctrl + Enter in the prompt
                    </p>
                  )
                )}
              </div>
            </form>

            <JobStage
              ref={resultRef}
              job={stageJob}
              submitting={!pickedJob && (submitting || (activeJobId !== null && polledJob === null))}
              uploadFile={image?.file ?? null}
              connectionLost={!pickedJob && connectionLost}
              caps={health?.capabilities ?? null}
              editCaps={editCaps}
              providerName={health?.provider ?? null}
              mode={activeMode}
              onReuseSeed={handleReuseSeed}
              onAnimate={handleAnimate}
            />
          </div>

          <HistoryGrid
            jobs={historyView}
            selectedId={stageJob?.id ?? null}
            loading={historyLoading}
            offline={offline}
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

function OfflineBanner({ onRetry }: { onRetry: () => void }) {
  return (
    <div
      role="alert"
      className="flex items-start gap-3 rounded-box border border-danger-line bg-danger-bg p-3.5 lg:items-center lg:gap-3.5 lg:px-5 lg:py-4"
    >
      <WifiOffIcon size={22} className="mt-px shrink-0 text-danger lg:mt-0" />
      <div className="flex flex-1 flex-col items-start gap-2.5 lg:flex-row lg:items-center lg:gap-3.5">
        <div className="flex flex-col gap-1.5 lg:flex-1 lg:gap-0.5">
          <p className="text-[15px] font-semibold text-danger-ink">Can't reach the API</p>
          <p className="text-sm leading-[1.45] text-danger-ink">
            Locally, start the backend on port 7860. A sleeping free server can take a minute to wake up.
          </p>
        </div>
        <button type="button" onClick={onRetry} className={`${dangerSecondaryButton} h-9 pointer-coarse:h-11`}>
          Try again
        </button>
      </div>
    </div>
  )
}
