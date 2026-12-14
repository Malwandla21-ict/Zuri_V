import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import type { ShotTarget } from './components/AddToCharacter'
import { CharactersPage } from './components/CharactersPage'
import { FieldError } from './components/FieldError'
import { Header } from './components/Header'
import { HistoryGrid } from './components/HistoryGrid'
import { Spinner, WifiOffIcon } from './components/icons'
import { ImageDropzone } from './components/ImageDropzone'
import { JobStage } from './components/JobStage'
import { ModelPicker } from './components/ModelPicker'
import { ModeSwitch, type FormMode, type Mode } from './components/ModeSwitch'
import { ReplaceForm, type ReplacePreset } from './components/ReplaceForm'
import { TipsPanel } from './components/TipsPanel'
import { UsageNote } from './components/UsageNote'
import { EditSettingsPanel, SettingsPanel } from './components/SettingsPanel'
import { useJobPolling } from './hooks/useJobPolling'
import { openPage, usePage } from './hooks/usePage'
import {
  ApiError,
  createEdit,
  createJob,
  deleteJob,
  deleteJobs,
  fetchCharacterPhoto,
  fetchResultFile,
  fetchSceneFile,
  fetchSourceFile,
  getHealth,
  getUsage,
  HISTORY_PAGE_SIZE,
  listJobs,
  updateJob,
  type Capabilities,
  type Character,
  type CharacterPhoto,
  type Health,
  type HistoryFilter,
  type Job,
  type JobCreated,
  type Provider,
  type ProviderUsage,
  type Shot,
} from './lib/api'
import { EDIT_GPU_SECONDS, estimateGpuSeconds } from './lib/estimate'
import { ANIMATE_TIPS, EDIT_TIPS } from './lib/guides'
import { modelLabel } from './lib/models'
import { card, cardHeading, dangerSecondaryButton } from './lib/ui'

const MAX_PROMPT_LENGTH = 500
const PROMPT_WARN_LENGTH = 450
const MAX_SEED = 2147483647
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

const MODELS_KEY = 'zuri.models' // remembers the picked model per mode between visits

/** The providers that can do a mode: all of them make videos, only some edit images. */
function providersFor(health: Health | null, mode: Mode): Provider[] {
  const all = health?.providers ?? []
  return mode === 'edit' ? all.filter((p) => p.image_edit) : all
}

/** The wanted provider if it's on offer for this mode, else the default, else the first. */
function pickProvider(health: Health | null, mode: Mode, wanted: string | null): Provider | null {
  const options = providersFor(health, mode)
  return options.find((p) => p.id === wanted) ?? options.find((p) => p.id === health?.provider) ?? options[0] ?? null
}

function loadSavedModels(): Record<Mode, string | null> {
  try {
    const saved = JSON.parse(localStorage.getItem(MODELS_KEY) ?? '{}')
    return { video: saved.video ?? null, edit: saved.edit ?? null }
  } catch {
    return { video: null, edit: null }
  }
}

/** Keep a length the new model allows: inside its range and on its step. */
function fitDuration(seconds: number, caps: Capabilities): number {
  const stepped = caps.min_duration + Math.round((seconds - caps.min_duration) / caps.duration_step) * caps.duration_step
  return Math.min(caps.max_duration, Math.max(caps.min_duration, stepped))
}

/** The seed field's text as a number; null = random, undefined = not a valid seed. */
function parseSeed(text: string): number | null | undefined {
  if (text.trim() === '') return null
  const value = Number(text)
  return Number.isInteger(value) && value >= 0 && value <= MAX_SEED ? value : undefined
}

const isDesktop = () => window.matchMedia('(min-width: 1024px)').matches
const scrollBehavior = (): ScrollBehavior =>
  window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'

export default function App() {
  const page = usePage()

  // Form
  const [mode, setMode] = useState<FormMode>('video')
  // The model (provider id) picked for each mode.
  const [models, setModels] = useState<Record<Mode, string | null>>(loadSavedModels)
  const [image, setImageState] = useState<SelectedImage | null>(null)
  // Each mode keeps its own prompt: a motion prompt makes a poor edit instruction.
  const [prompts, setPrompts] = useState<Record<Mode, string>>({ video: '', edit: '' })
  const [duration, setDuration] = useState(2)
  const [quality, setQuality] = useState<string | null>(null)
  const [seed, setSeed] = useState('')
  const [editQuality, setEditQuality] = useState<string | null>(null)
  const [editSeed, setEditSeed] = useState('')
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  // Server
  const [health, setHealth] = useState<Health | null>(null)
  const [offline, setOffline] = useState(false)
  const [history, setHistory] = useState<Job[]>([])
  // Quota, spending and credit left per provider, refreshed after every job.
  const [usage, setUsage] = useState<ProviderUsage[]>([])
  const [historyLoading, setHistoryLoading] = useState(true)
  const [historyFilter, setHistoryFilter] = useState<HistoryFilter>({ view: 'all', search: '' })
  const [historyHasMore, setHistoryHasMore] = useState(false)
  const [loadingMore, setLoadingMore] = useState(false)
  // loadHistory reads the filter from here, so it stays the same function for the polling hook.
  const historyFilterRef = useRef(historyFilter)
  // Only the newest history request may fill the list (an old, slower answer must not win).
  const historyRequest = useRef(0)

  // The job in the result card: the one we're polling, or one picked from history.
  const [activeJobId, setActiveJobId] = useState<string | null>(null)
  const [pickedJob, setPickedJob] = useState<Job | null>(null)

  // The character shot being made with "Make with AI", so its result knows where it belongs.
  const [shotTarget, setShotTarget] = useState<ShotTarget | null>(null)

  // Replace character: what to load into its form, and the clip being uploaded.
  const [replacePreset, setReplacePreset] = useState<ReplacePreset | null>(null)
  // A new key starts the Replace form afresh, for "Use again" (which replaces everything in it).
  const [replaceFormKey, setReplaceFormKey] = useState(0)
  const [replaceUpload, setReplaceUpload] = useState<File | null>(null)

  const resultRef = useRef<HTMLElement>(null)
  const defaultsApplied = useRef(false)

  const loadHistory = useCallback(() => {
    const request = ++historyRequest.current
    return listJobs(historyFilterRef.current)
      .then((jobs) => {
        if (request !== historyRequest.current) return
        setHistory(jobs)
        setHistoryHasMore(jobs.length === HISTORY_PAGE_SIZE)
        setOffline(false)
      })
      .catch(() => setOffline(true))
      .finally(() => {
        if (request === historyRequest.current) setHistoryLoading(false)
      })
  }, [])

  const changeHistoryFilter = useCallback(
    (filter: HistoryFilter) => {
      historyFilterRef.current = filter
      setHistoryFilter(filter)
      setHistoryLoading(true)
      loadHistory()
    },
    [loadHistory],
  )

  /** "Load more": the next page, after the oldest job shown. */
  function loadMoreHistory() {
    const last = history[history.length - 1]
    if (!last) return
    const request = historyRequest.current
    setLoadingMore(true)
    listJobs(historyFilterRef.current, last.created_at)
      .then((jobs) => {
        if (request !== historyRequest.current) return // the filter changed meanwhile
        setHistory((current) => [...current, ...jobs.filter((job) => !current.some((c) => c.id === job.id))])
        setHistoryHasMore(jobs.length === HISTORY_PAGE_SIZE)
      })
      .catch(() => setOffline(true))
      .finally(() => setLoadingMore(false))
  }

  const loadHealth = useCallback(
    () =>
      getHealth()
        .then((h) => {
          setHealth(h)
          setOffline(false)
          // Start from the picked model's own defaults (once, so a retry keeps the user's choices).
          if (!defaultsApplied.current) {
            defaultsApplied.current = true
            const saved = loadSavedModels()
            const video = pickProvider(h, 'video', saved.video)
            const edit = pickProvider(h, 'edit', saved.edit)
            setModels({ video: video?.id ?? null, edit: edit?.id ?? null })
            if (video) {
              setDuration(video.capabilities.default_duration)
              setQuality(video.capabilities.qualities[0]?.id ?? null)
            }
            setEditQuality(edit?.image_edit?.qualities[0]?.id ?? null)
          }
        })
        .catch(() => setOffline(true)),
    [],
  )

  // A failed check just leaves the usage line out; the rest of the page doesn't depend on it.
  const loadUsage = useCallback(
    () =>
      getUsage()
        .then((u) => setUsage(u.providers))
        .catch(() => {}),
    [],
  )

  /** When a job finishes: refresh the history and what's left to spend. */
  const handleJobFinished = useCallback(() => {
    loadHistory()
    loadUsage()
  }, [loadHistory, loadUsage])

  useEffect(() => {
    loadHealth()
    loadHistory()
    loadUsage()
  }, [loadHealth, loadHistory, loadUsage])

  function retryConnection() {
    setHistoryLoading(true)
    loadHealth()
    loadHistory()
    loadUsage()
  }

  // Edit mode only exists when some provider can edit images (hf_space can't).
  const videoProvider = pickProvider(health, 'video', models.video)
  const editProvider = pickProvider(health, 'edit', models.edit)
  const videoCaps = videoProvider?.capabilities ?? null
  const editCaps = editProvider?.image_edit ?? null
  const activeMode: Mode = mode === 'edit' && editCaps ? 'edit' : 'video'
  // Replace character has its own form; the result card and history are shared.
  const replacer = health?.tools.replace ?? null
  const replacing = mode === 'replace' && !!replacer
  const availableModes: FormMode[] = ['video', ...(editCaps ? (['edit'] as const) : []), ...(replacer ? (['replace'] as const) : [])]
  const activeProvider = activeMode === 'edit' ? editProvider : videoProvider
  const modelChoices = providersFor(health, activeMode)
  const copy = COPY[activeMode]
  const prompt = prompts[activeMode]
  const setPrompt = (text: string) => setPrompts((current) => ({ ...current, [activeMode]: text }))

  const { job: polledJob, connectionLost } = useJobPolling(activeJobId, handleJobFinished)
  const stageJob = pickedJob ?? polledJob
  const jobInFlight =
    activeJobId !== null && (polledJob === null || polledJob.status === 'queued' || polledJob.status === 'running')
  const generating = submitting || jobInFlight

  // Show live progress for the active job in history too (once it's finished, the history has the latest).
  const historyView =
    polledJob && (polledJob.status === 'queued' || polledJob.status === 'running')
      ? history.map((job) => (job.id === polledJob.id ? polledJob : job))
      : history

  /** Bring the result into view: on phones it sits below the form. */
  function revealResult() {
    if (isDesktop()) return
    resultRef.current?.scrollIntoView({ behavior: scrollBehavior(), block: 'start' })
  }

  /** Switch a mode's model, keeping the settings that the new one also allows. */
  function selectModel(forMode: Mode, id: string) {
    const provider = pickProvider(health, forMode, id)
    if (!provider) return
    const next = { ...models, [forMode]: provider.id }
    setModels(next)
    localStorage.setItem(MODELS_KEY, JSON.stringify(next))
    setFormError(null)

    if (forMode === 'edit') {
      const qualities = provider.image_edit?.qualities ?? []
      if (!qualities.some((q) => q.id === editQuality)) setEditQuality(qualities[0]?.id ?? null)
      return
    }
    const caps = provider.capabilities
    setDuration((current) => fitDuration(current, caps))
    if (!caps.qualities.some((q) => q.id === quality)) setQuality(caps.qualities[0]?.id ?? null)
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

    if (!videoProvider || !videoCaps) return
    const seedNumber = videoCaps.supports_seed ? parseSeed(seed) : null
    if (seedNumber === undefined) return rejectSeed()

    setFormError(null)
    setSubmitting(true)
    setPickedJob(null)
    revealResult()
    try {
      const { job_id } = await createJob(image.file, prompt.trim(), {
        provider: videoProvider.id,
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

  function rejectSeed() {
    setSettingsOpen(true)
    setFormError(`Seed must be a whole number between 0 and ${MAX_SEED}.`)
  }

  async function submitEdit(image: SelectedImage) {
    if (!editProvider) return
    // xAI refuses tiny images; catch that here instead of after an upload.
    const minPixels = editCaps?.min_pixels ?? 0
    if (image.width && image.height && (image.width * image.height < minPixels || Math.min(image.width, image.height) < MIN_SIDE_PIXELS)) {
      return setFormError(
        `This image is too small to edit (${image.width} × ${image.height}). It needs at least ${minPixels} pixels, e.g. 23 × 23.`,
      )
    }
    const seedNumber = editCaps?.supports_seed ? parseSeed(editSeed) : null
    if (seedNumber === undefined) return rejectSeed()

    setFormError(null)
    setSubmitting(true)
    setPickedJob(null)
    revealResult()
    try {
      const { job_id } = await createEdit(image.file, prompt.trim(), editProvider.id, editQuality, seedNumber)
      setActiveJobId(job_id)
      loadHistory()
    } catch (error) {
      setFormError(error instanceof ApiError ? error.message : 'Something went wrong. Try again.')
    } finally {
      setSubmitting(false)
    }
  }

  /** Replace character's form starts its job here, so the Result card follows it like any other. */
  async function runReplacement(upload: File, start: () => Promise<JobCreated>): Promise<string | null> {
    if (generating) return 'Wait for the current job to finish first.'
    setSubmitting(true)
    setReplaceUpload(upload)
    setPickedJob(null)
    revealResult()
    try {
      const { job_id } = await start()
      setActiveJobId(job_id)
      loadHistory()
      return null
    } catch (error) {
      return error instanceof ApiError ? error.message : 'Something went wrong. Try again.'
    } finally {
      setSubmitting(false)
    }
  }

  /** "Use in Replace character" on the Characters page: open Replace with this character's photo. */
  function handleUseInReplace(character: Character, photo: CharacterPhoto) {
    setReplacePreset({ key: Date.now(), characterId: character.id, photoId: photo.id })
    setMode('replace')
    openPage('create')
  }

  /** "Animate this": load an edited image into the form as the photo for a new video. */
  async function handleAnimate(job: Job) {
    const file = await fetchResultFile(job)
    setImage(file)
    setMode('video')
    setFormError(null)
    window.scrollTo({ top: 0, behavior: scrollBehavior() })
  }

  /** "Make with AI" on the Characters page: edit the main photo into another shot. */
  async function handleMakeShot(character: Character, photo: CharacterPhoto, shot: Shot) {
    if (generating) throw new Error('Wait for the current job to finish first.')
    if (!editCaps) throw new Error('No image editor is available right now.')
    setImage(await fetchCharacterPhoto(character, photo))
    setMode('edit')
    setPrompts((current) => ({ ...current, edit: shot.edit_prompt }))
    setEditSeed('')
    setFormError(null)
    setShotTarget({ characterId: character.id, shotId: shot.id })
    openPage('create')
  }

  function handlePick(job: Job) {
    setPickedJob(job.id === activeJobId ? null : job)
    if (isDesktop()) window.scrollTo({ top: 0, behavior: scrollBehavior() })
    else revealResult()
  }

  /** "Use again" / "Try again": put a job's photo, prompt, model and settings back into the form. */
  async function handleUseAgain(job: Job) {
    if (job.action === 'replace') {
      const [scene, photo] = await Promise.all([fetchSceneFile(job), fetchSourceFile(job)])
      setReplacePreset({
        key: Date.now(),
        scene,
        photo,
        mode: job.replace_mode ?? undefined,
        quality: job.quality ?? undefined,
        seconds: job.duration_seconds,
      })
      setReplaceFormKey((key) => key + 1)
      setMode('replace')
      window.scrollTo({ top: 0, behavior: scrollBehavior() })
      return
    }
    const file = await fetchSourceFile(job)
    const forMode: Mode = job.kind === 'image' ? 'edit' : 'video'
    const provider = pickProvider(health, forMode, job.provider)

    setImage(file)
    setMode(forMode)
    setPrompts((current) => ({ ...current, [forMode]: job.prompt }))
    setFormError(null)
    if (provider) {
      const next = { ...models, [forMode]: provider.id }
      setModels(next)
      localStorage.setItem(MODELS_KEY, JSON.stringify(next))
      if (forMode === 'video') {
        const caps = provider.capabilities
        setDuration(fitDuration(job.duration_seconds, caps))
        setQuality(caps.qualities.some((q) => q.id === job.quality) ? job.quality : (caps.qualities[0]?.id ?? null))
        setSeed('') // a new take; "Reuse seed" is there for an exact repeat
      } else {
        const qualities = provider.image_edit?.qualities ?? []
        setEditQuality(qualities.some((q) => q.id === job.quality) ? job.quality : (qualities[0]?.id ?? null))
        setEditSeed('')
      }
    }
    window.scrollTo({ top: 0, behavior: scrollBehavior() })
  }

  /** Upscale, smooth or extend started: follow the new job in the Result card. */
  function handleToolStarted(jobId: string) {
    setPickedJob(null)
    setActiveJobId(jobId)
    loadHistory()
    revealResult()
  }

  /** Rename or star: update the job everywhere it's shown. */
  async function handleUpdateJob(job: Job, changes: { title?: string | null; starred?: boolean }) {
    const updated = await updateJob(job.id, changes)
    setHistory((current) => current.map((j) => (j.id === updated.id ? updated : j)))
    if (stageJob?.id === updated.id) setPickedJob(updated)
  }

  /** Take deleted jobs off the page, including the result card if it showed one. */
  function forgetJobs(ids: string[]) {
    setHistory((current) => current.filter((j) => !ids.includes(j.id)))
    if (stageJob && ids.includes(stageJob.id)) setPickedJob(null)
    if (activeJobId && ids.includes(activeJobId)) setActiveJobId(null)
  }

  async function handleDeleteJob(job: Job) {
    await deleteJob(job.id)
    forgetJobs([job.id])
  }

  async function handleDeleteJobs(ids: string[]) {
    const result = await deleteJobs(ids)
    forgetJobs(result.deleted)
    return result
  }

  /**
   * "Reuse seed" on an edited image: load the whole edit again, seed included, so only
   * the wording needs changing. A seed means nothing without the photo it was used on.
   */
  async function handleReuseEditSeed(job: Job) {
    if (job.seed === null) return
    await handleUseAgain(job)
    setEditSeed(String(job.seed))
    setSettingsOpen(true)
  }

  /** "Reuse seed": switch to the model that made the video and fill in its seed. */
  function handleReuseSeed(job: Job) {
    if (job.seed === null) return
    selectModel('video', job.provider)
    setMode('video')
    setSeed(String(job.seed))
    setSettingsOpen(true)
    window.scrollTo({ top: 0, behavior: scrollBehavior() })
  }

  const modeSwitch =
    availableModes.length > 1 ? (
      <ModeSwitch
        mode={replacing ? 'replace' : activeMode}
        available={availableModes}
        disabled={generating}
        onChange={(next) => {
          setMode(next)
          setFormError(null)
        }}
      />
    ) : null

  const imageSize = image?.width && image.height ? { width: image.width, height: image.height } : null

  // What the next job will probably use, for the usage line's "not enough left" warning.
  const activeUsage = usage.find((u) => u.id === activeProvider?.id) ?? null
  let needGpuSeconds: number | null = null
  let needUsd: number | null = null
  if (activeMode === 'video' && videoCaps) {
    if (videoCaps.cost_basis === 'gpu_quota') needGpuSeconds = estimateGpuSeconds(duration, imageSize?.width, imageSize?.height)
    const perSecond = videoCaps.qualities.find((q) => q.id === quality)?.usd_per_second
    if (videoCaps.cost_basis === 'usd' && perSecond != null) needUsd = perSecond * duration
  } else if (activeMode === 'edit' && editCaps) {
    if (editCaps.cost_basis === 'gpu_quota') needGpuSeconds = EDIT_GPU_SECONDS
    const perImage = editCaps.qualities.find((q) => q.id === editQuality)?.usd_per_image
    if (editCaps.cost_basis === 'usd' && perImage != null) needUsd = perImage
  }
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
      <Header
        page={page}
        modelLabel={replacing ? replacer.label : activeProvider ? modelLabel(activeProvider, activeMode) : null}
        offline={offline}
      />

      {page === 'characters' && (
        <main className="mx-auto w-full max-w-6xl px-4 pt-4 pb-8 md:px-6 lg:pt-8 lg:pb-16">
          <div className="mx-auto w-full max-w-2xl lg:max-w-none">
            <CharactersPage
              onMakeShot={handleMakeShot}
              onUseInReplace={replacer ? handleUseInReplace : null}
            />
          </div>
        </main>
      )}

      {/* Hidden rather than removed, so the form and a running job are still there when you come back. */}
      <main hidden={page !== 'create'} className="mx-auto w-full max-w-6xl px-4 pt-4 pb-8 md:px-6 lg:pt-8 lg:pb-16">
        <div className="mx-auto flex w-full max-w-2xl flex-col gap-4 lg:max-w-none lg:gap-6">
          {offline && <OfflineBanner onRetry={retryConnection} />}

          <div className="flex flex-col gap-4 lg:grid lg:grid-cols-[minmax(0,380px)_minmax(0,1fr)] lg:items-start lg:gap-6 xl:grid-cols-[420px_minmax(0,1fr)]">
            {/* noValidate: our own messages instead of the browser's, which can't show inside closed Settings. */}
            <form
              noValidate
              hidden={replacing}
              onSubmit={handleSubmit}
              aria-busy={generating}
              className={`${card} flex flex-col gap-5 lg:sticky lg:top-6`}
            >
              <h2 className={cardHeading}>{copy.heading}</h2>

              {!replacing && modeSwitch}

              {activeProvider && modelChoices.length > 1 && (
                <ModelPicker
                  providers={modelChoices}
                  selected={activeProvider}
                  mode={activeMode}
                  disabled={generating}
                  onChange={(id) => selectModel(activeMode, id)}
                />
              )}

              {activeUsage && <UsageNote usage={activeUsage} needGpuSeconds={needGpuSeconds} needUsd={needUsd} />}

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

              <TipsPanel
                key={activeMode}
                title={activeMode === 'edit' ? 'How to write a good edit' : 'How to get a good video'}
                tips={activeMode === 'edit' ? EDIT_TIPS : ANIMATE_TIPS}
              />

              {health && activeMode === 'edit' && editCaps && (
                <EditSettingsPanel
                  caps={editCaps}
                  open={settingsOpen}
                  onToggle={setSettingsOpen}
                  quality={editQuality}
                  onQualityChange={setEditQuality}
                  seed={editSeed}
                  onSeedChange={setEditSeed}
                  disabled={generating}
                />
              )}

              {videoCaps && activeMode === 'video' && (
                <SettingsPanel
                  caps={videoCaps}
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

            {replacer && (
              <ReplaceForm
                key={replaceFormKey}
                replacer={replacer}
                modeSwitch={replacing ? modeSwitch : null}
                usage={replacer.cost_basis === 'gpu_quota' ? (usage.find((u) => u.id === 'hf_space') ?? null) : null}
                busy={generating}
                hidden={!replacing}
                preset={replacePreset}
                onSubmit={runReplacement}
              />
            )}

            <JobStage
              ref={resultRef}
              job={stageJob}
              submitting={!pickedJob && (submitting || (activeJobId !== null && polledJob === null))}
              uploadFile={replacing ? replaceUpload : (image?.file ?? null)}
              connectionLost={!pickedJob && connectionLost}
              providers={health?.providers ?? []}
              mode={activeMode}
              onReuseSeed={handleReuseSeed}
              onReuseEditSeed={handleReuseEditSeed}
              onAnimate={handleAnimate}
              manage={{ onUpdate: handleUpdateJob, onDelete: handleDeleteJob, onUseAgain: handleUseAgain }}
              tools={health?.tools ?? null}
              gpuLeft={usage.find((u) => u.id === 'hf_space')?.gpu_quota?.remaining_seconds ?? null}
              onToolStarted={handleToolStarted}
              shotTarget={shotTarget}
            />
          </div>

          <HistoryGrid
            jobs={historyView}
            selectedId={stageJob?.id ?? null}
            loading={historyLoading}
            offline={offline}
            filter={historyFilter}
            onFilterChange={changeHistoryFilter}
            hasMore={historyHasMore}
            loadingMore={loadingMore}
            onLoadMore={loadMoreHistory}
            onDeleteMany={handleDeleteJobs}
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
