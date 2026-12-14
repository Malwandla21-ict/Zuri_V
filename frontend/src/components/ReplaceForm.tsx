import { useEffect, useRef, useState, type CSSProperties, type DragEvent, type FormEvent, type ReactNode } from 'react'
import {
  createReplacement,
  fetchCharacterPhoto,
  listCharacters,
  mediaUrl,
  type Character,
  type JobCreated,
  type ProviderUsage,
  type Replacer,
  type ReplaceMode,
  type Shot,
} from '../lib/api'
import { replacePhoto, replacePhotos } from '../lib/characters'
import { formatBytes, formatClock, formatSeconds } from '../lib/format'
import {
  GOOD_PHOTO_SHORT_SIDE,
  MIN_SCENE_SHORT_SIDE,
  PHOTO_TIPS,
  REPLACE_MODES,
  SCENE_TIPS,
  STEADY_SECONDS,
} from '../lib/guides'
import { card, cardHeading, secondaryButton } from '../lib/ui'
import { FieldError } from './FieldError'
import { AlertCircleIcon, CheckIcon, GhostMark, Spinner, UploadIcon } from './icons'
import { TipsPanel } from './TipsPanel'
import { UsageNote } from './UsageNote'

const VIDEO_TYPES = ['video/mp4', 'video/quicktime', 'video/webm', 'video/x-matroska']
const PHOTO_TYPES = ['image/jpeg', 'image/png', 'image/webp']
const MAX_PHOTO_MB = 10

/**
 * What to load into the form: from "Use again" or a character's "Use in Replace character".
 * A character is loaded into the form as it is (a clip you added stays). The rest is only
 * read when the form starts, so change the form's `key` to load a whole job again.
 */
export interface ReplacePreset {
  /** Changes every time, so the same preset can be applied twice. */
  key: number
  scene?: File
  photo?: File
  characterId?: string
  photoId?: string
  mode?: ReplaceMode
  quality?: string
  seconds?: number
}

interface Props {
  replacer: Replacer
  /** The Animate / Edit / Replace switch, shown at the top like in the other modes. */
  modeSwitch: ReactNode
  /** Free GPU left, when the replacer runs on the Hugging Face quota. */
  usage: ProviderUsage | null
  /** A job is uploading or running: the form waits. */
  busy: boolean
  hidden: boolean
  preset: ReplacePreset | null
  /** Starts the job and follows it in the Result card. Returns an error message, or null. */
  onSubmit: (upload: File, start: () => Promise<JobCreated>) => Promise<string | null>
}

interface Scene {
  file: File
  url: string
  /** null until the browser has read it (or when it can't). */
  duration: number | null
  width: number | null
  height: number | null
  unplayable: boolean
}

interface Photo {
  file: File
  url: string
  width: number | null
  height: number | null
  /** Set when the photo comes from a saved character. */
  characterId: string | null
  photoId: string | null
  shot: string | null
}

type Level = 'ok' | 'warn' | 'error'

/** Replace character: a scene clip, ONE photo of your character, then quality. Each step checks what it can and says why. */
export function ReplaceForm({ replacer, modeSwitch, usage, busy, hidden, preset, onSubmit }: Props) {
  const [mode, setMode] = useState<ReplaceMode>(preset?.mode ?? 'swap')
  const [scene, setSceneState] = useState<Scene | null>(() => (preset?.scene ? newScene(preset.scene) : null))
  const [start, setStart] = useState(0)
  const [seconds, setSeconds] = useState(() =>
    clamp(Math.round(preset?.seconds ?? replacer.default_seconds), replacer.min_seconds, replacer.max_seconds),
  )
  const [photo, setPhotoState] = useState<Photo | null>(() =>
    preset?.photo ? newPhoto({ file: preset.photo, characterId: null, photoId: null, shot: null }) : null,
  )
  const [quality, setQuality] = useState(
    replacer.qualities.find((q) => q.id === preset?.quality)?.id ?? replacer.qualities[0]?.id ?? 'low',
  )
  const [consent, setConsent] = useState(false)
  const [characters, setCharacters] = useState<Character[] | null>(null)
  const [shots, setShots] = useState<Shot[]>([])
  const [loadingPhoto, setLoadingPhoto] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [sceneRejection, setSceneRejection] = useState<string | null>(null)
  const [photoRejection, setPhotoRejection] = useState<string | null>(null)
  const videoRef = useRef<HTMLVideoElement>(null)

  // Fresh characters each time the form shows: some may have been added on the Characters page.
  useEffect(() => {
    if (hidden) return
    listCharacters()
      .then((result) => {
        setCharacters(result.characters)
        setShots(result.shots)
      })
      .catch(() => setCharacters([]))
  }, [hidden])

  // A character from the Characters page: load its photo, keeping whatever clip is already here.
  const presetKey = preset?.key
  const presetCharacterId = preset?.characterId
  const presetPhotoId = preset?.photoId
  useEffect(() => {
    if (!presetCharacterId) return
    listCharacters()
      .then((result) => {
        const character = result.characters.find((c) => c.id === presetCharacterId)
        if (character) return chooseCharacter(character, presetPhotoId)
      })
      .catch(() => setError("Couldn't load that character. Please pick it again."))
    // Once per preset; chooseCharacter only uses setters.
  }, [presetKey, presetCharacterId, presetPhotoId]) // oxlint-disable-line react-hooks/exhaustive-deps

  function setScene(file: File | null) {
    if (scene) URL.revokeObjectURL(scene.url)
    setSceneRejection(null)
    setError(null)
    setStart(0)
    setSceneState(file ? newScene(file) : null)
  }

  function setPhoto(next: Omit<Photo, 'url' | 'width' | 'height'> | null) {
    if (photo) URL.revokeObjectURL(photo.url)
    setPhotoRejection(null)
    setError(null)
    setPhotoState(next ? newPhoto(next) : null)
  }

  /** The preview has loaded: now we know the photo's size, for the checks. */
  function photoLoaded(image: HTMLImageElement) {
    const url = image.currentSrc || image.src
    setPhotoState((current) =>
      current && current.url === url ? { ...current, width: image.naturalWidth, height: image.naturalHeight } : current,
    )
  }

  async function chooseCharacter(character: Character, photoId?: string) {
    const picked = character.photos.find((p) => p.id === photoId) ?? replacePhoto(character)?.photo
    if (!picked) {
      setError(`${character.name} has no photos yet. Add a Full body photo on the Characters page first.`)
      return
    }
    setLoadingPhoto(true)
    try {
      const file = await fetchCharacterPhoto(character, picked)
      setPhoto({ file, characterId: character.id, photoId: picked.id, shot: picked.shot })
    } catch {
      setError("Couldn't load that photo. Please try again.")
    } finally {
      setLoadingPhoto(false)
    }
  }

  function pickScene(file: File | undefined) {
    if (!file) return
    if (!VIDEO_TYPES.includes(file.type)) return setSceneRejection('Use an MP4, MOV or WebM video.')
    if (file.size > replacer.max_upload_mb * 1024 * 1024)
      return setSceneRejection(`The video must be under ${replacer.max_upload_mb} MB. Trim it on your phone first.`)
    setScene(file)
  }

  function pickPhoto(file: File | undefined) {
    if (!file) return
    if (!PHOTO_TYPES.includes(file.type)) return setPhotoRejection('Use a JPEG, PNG or WebP image.')
    if (file.size > MAX_PHOTO_MB * 1024 * 1024) return setPhotoRejection(`The photo must be under ${MAX_PHOTO_MB} MB.`)
    setConsent(false)
    setPhoto({ file, characterId: null, photoId: null, shot: null })
  }

  /** The browser has read the clip: fit the length and start to it. */
  function sceneLoaded(video: HTMLVideoElement) {
    const duration = Number.isFinite(video.duration) ? video.duration : null
    setSceneState((current) =>
      current ? { ...current, duration, width: video.videoWidth || null, height: video.videoHeight || null } : current,
    )
    if (duration !== null) setSeconds((current) => clamp(current, replacer.min_seconds, longestFor(duration)))
  }

  const longestFor = (duration: number) => Math.max(replacer.min_seconds, Math.min(replacer.max_seconds, Math.floor(duration + 0.05)))

  // Where the clip can start, given the length. A longer length can pull the start earlier.
  const latestStart = scene?.duration ? Math.max(0, Math.floor((scene.duration - seconds) * 10) / 10) : 0
  const from = Math.min(start, latestStart)
  useEffect(() => {
    if (videoRef.current && scene?.duration) videoRef.current.currentTime = from
  }, [from, scene?.duration])

  /** Play only the chosen seconds, round and round, so you see exactly what will be used. */
  function keepInSegment(video: HTMLVideoElement) {
    if (video.currentTime < from - 0.05 || video.currentTime > from + seconds) video.currentTime = from
  }

  // GPU time: how much this run needs, and the longest that fits in a whole day of free quota.
  const needFor = (q: string, n: number) => replacer.gpu_seconds?.[q]?.[n - replacer.min_seconds] ?? null
  const dayTotal = usage?.gpu_quota?.total_seconds ?? null
  const longestInADay = (q: string) => {
    if (dayTotal === null || !replacer.gpu_seconds) return null
    let best: number | null = null
    for (let n = replacer.min_seconds; n <= replacer.max_seconds; n++) {
      const need = needFor(q, n)
      if (need !== null && need <= dayTotal) best = n
    }
    return best
  }
  const need = needFor(quality, seconds)
  const tooBigForADay = need !== null && dayTotal !== null && need > dayTotal
  const qualityLabel = replacer.qualities.find((q) => q.id === quality)?.label ?? quality

  // ----- Automatic checks: what we can tell from the files themselves.
  const portraitScene = !!scene?.width && !!scene.height && scene.height > scene.width
  const sceneChecks: { level: Level; text: string }[] = []
  if (scene) {
    if (scene.unplayable)
      sceneChecks.push({ level: 'warn', text: "Your browser can't preview this clip, so its length can't be checked here. It can still be used." })
    if (scene.duration !== null && scene.duration + 0.05 < replacer.min_seconds)
      sceneChecks.push({ level: 'error', text: `This clip is ${scene.duration.toFixed(1)} s. It needs at least ${replacer.min_seconds} s.` })
    if (scene.width && scene.height) {
      const short = Math.min(scene.width, scene.height)
      if (short < MIN_SCENE_SHORT_SIDE)
        sceneChecks.push({ level: 'warn', text: `Only ${short}p: the person may be too small for the AI to follow. Use a sharper clip if you have one.` })
      else sceneChecks.push({ level: 'ok', text: `${portraitScene ? 'Portrait' : 'Landscape'} clip, ${scene.width} × ${scene.height}.` })
    }
    if (seconds > STEADY_SECONDS)
      sceneChecks.push({ level: 'warn', text: `Over ${STEADY_SECONDS} s, the character is more likely to drift. Try a short take first.` })
  }

  const photoChecks: { level: Level; text: string }[] = []
  if (photo?.width && photo.height) {
    const short = Math.min(photo.width, photo.height)
    if (short < GOOD_PHOTO_SHORT_SIDE)
      photoChecks.push({
        level: 'warn',
        text: `Small photo (${photo.width} × ${photo.height}): the face may come out soft. At least ${GOOD_PHOTO_SHORT_SIDE} px on the short side is better.`,
      })
    else photoChecks.push({ level: 'ok', text: `Good size, ${photo.width} × ${photo.height}.` })
    if (scene?.width && scene.height && photo.width !== photo.height) {
      const portraitPhoto = photo.height > photo.width
      if (portraitPhoto !== portraitScene)
        photoChecks.push({
          level: 'warn',
          text: `The clip is ${portraitScene ? 'portrait' : 'landscape'} but this photo is ${portraitPhoto ? 'portrait' : 'landscape'}. A photo of the same shape usually lines up better.`,
        })
    }
  }
  if (photo?.shot && !['full', 'half'].includes(photo.shot)) {
    const label = shots.find((s) => s.id === photo.shot)?.label ?? photo.shot
    photoChecks.push({ level: 'warn', text: `This is a "${label}" photo. A Full body (or Waist up) photo usually swaps much better.` })
  }

  const blocking = sceneChecks.some((c) => c.level === 'error') || tooBigForADay
  const warnings = [...sceneChecks, ...photoChecks].filter((c) => c.level === 'warn').length
  const ready = !!scene && !!photo && (!!photo.characterId || consent) && !blocking
  const outputSize = (size: string) => (portraitScene ? size.split(' × ').reverse().join(' × ') : size)

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (busy) return
    if (!scene) return setError('Add the scene clip first.')
    if (!photo) return setError('Choose your character first.')
    if (blocking) return setError('Fix the red item above first.')
    if (!photo.characterId && !consent) return setError('Please tick the box about the photo first.')
    setError(null)
    const message = await onSubmit(scene.file, () =>
      createReplacement(scene.file, photo.file, {
        mode,
        startSeconds: from,
        durationSeconds: seconds,
        quality,
        characterId: photo.characterId,
        consent: !photo.characterId && consent,
      }),
    )
    if (message) setError(message)
  }

  const selectedCharacter = characters?.find((c) => c.id === photo?.characterId) ?? null

  let submitClass = 'bg-line text-faint cursor-not-allowed'
  if (busy) submitClass = 'bg-ink-hover text-white cursor-progress'
  else if (ready) submitClass = 'bg-ink text-white hover:bg-ink-hover cursor-pointer'

  return (
    <form noValidate hidden={hidden} onSubmit={submit} aria-busy={busy} className={`${card} flex flex-col gap-5 lg:sticky lg:top-6`}>
      <div className="flex flex-col gap-1.5">
        <h2 className={cardHeading}>Replace a character</h2>
        <p className="text-sm leading-[1.45] text-muted">
          Put your own character into a video. They take over the person's moves, face and expressions.
        </p>
      </div>

      {modeSwitch}

      <fieldset className="min-w-0">
        <legend className="mb-2 text-sm font-semibold">What to do</legend>
        <div className="grid grid-cols-2 gap-2">
          {REPLACE_MODES.map((option) => (
            <RadioCard
              key={option.id}
              name="replace-mode"
              checked={mode === option.id}
              disabled={busy}
              onChange={() => setMode(option.id)}
              title={option.label}
              detail={option.detail}
            />
          ))}
        </div>
      </fieldset>

      {usage && <UsageNote usage={usage} needGpuSeconds={need} needUsd={null} />}

      {/* ---------------------------------------------------------------- 1. Scene */}
      <Step number={1} title="The scene clip">
        {scene ? (
          <div className="overflow-hidden rounded-box border border-line">
            <div className="flex justify-center bg-black">
              <video
                ref={videoRef}
                key={scene.url}
                src={scene.url}
                controls
                muted
                playsInline
                autoPlay
                onLoadedMetadata={(e) => sceneLoaded(e.currentTarget)}
                onTimeUpdate={(e) => keepInSegment(e.currentTarget)}
                onError={() => setSceneState((current) => (current ? { ...current, unplayable: true } : current))}
                className="block max-h-[260px] w-auto max-w-full"
              />
            </div>
            <div className="flex items-center justify-between gap-3 border-t border-line px-3 py-2.5">
              <span className="flex min-w-0 flex-col gap-0.5">
                <span className="truncate text-sm font-medium" title={scene.file.name}>
                  {scene.file.name}
                </span>
                <span className="truncate text-[13px] text-muted tabular-nums">
                  {scene.duration !== null && `${scene.duration.toFixed(1)} s · `}
                  {formatBytes(scene.file.size)}
                </span>
              </span>
              <button type="button" disabled={busy} onClick={() => setScene(null)} className={`${secondaryButton} h-10 pointer-coarse:h-11`}>
                Remove
              </button>
            </div>
          </div>
        ) : (
          <DropBox
            id="replace-scene"
            accept={VIDEO_TYPES.join(',')}
            disabled={busy}
            onFile={pickScene}
            title="Drop a video here or choose a file"
            touchTitle="Tap to choose a video"
            detail={`MP4, MOV or WebM · up to ${replacer.max_upload_mb} MB · one person in view`}
          />
        )}
        {sceneRejection && <FieldError>{sceneRejection}</FieldError>}

        {scene && (
          <div className="flex flex-col gap-4">
            <Slider
              id="replace-length"
              label="Length"
              value={seconds}
              display={formatSeconds(seconds)}
              min={replacer.min_seconds}
              max={scene.duration !== null ? longestFor(scene.duration) : replacer.max_seconds}
              step={1}
              disabled={busy}
              onChange={setSeconds}
            />
            {scene.duration !== null && latestStart > 0 && (
              <Slider
                id="replace-start"
                label="Start at"
                value={from}
                display={`${clock(from)}–${clock(from + seconds)} of ${clock(scene.duration)}`}
                min={0}
                max={latestStart}
                step={0.1}
                disabled={busy}
                onChange={setStart}
              />
            )}
            <Checks items={sceneChecks} />
          </div>
        )}
        <TipsPanel title="What makes a good clip" tips={SCENE_TIPS} defaultOpen={!scene} />
      </Step>

      {/* ---------------------------------------------------------------- 2. Character */}
      <Step number={2} title="Your character">
        {characters && characters.length > 0 && (
          <div className="flex flex-col gap-2">
            <span className="text-[13px] text-muted">Your characters</span>
            <div className="flex flex-wrap gap-2">
              {characters.map((character) => {
                const best = replacePhoto(character)
                const current = character.id === photo?.characterId
                return (
                  <button
                    key={character.id}
                    type="button"
                    disabled={busy || loadingPhoto || !best}
                    aria-pressed={current}
                    title={best ? undefined : 'No photos yet'}
                    onClick={() => chooseCharacter(character)}
                    className={`flex h-11 items-center gap-2 rounded-field border-[1.5px] pr-3 pl-1 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-45 ${
                      current ? 'border-ink bg-paper-2' : 'border-line bg-surface hover:bg-paper-2'
                    }`}
                  >
                    {best ? (
                      <img src={mediaUrl(best.photo.image_url)} alt="" className="size-8 rounded-md bg-sunken object-cover" />
                    ) : (
                      <span className="flex size-8 items-center justify-center rounded-md bg-sunken">
                        <GhostMark className="size-4" />
                      </span>
                    )}
                    {character.name}
                  </button>
                )
              })}
            </div>
          </div>
        )}

        {loadingPhoto && (
          <p className="flex items-center gap-2 text-sm text-muted">
            <Spinner size={16} /> Loading the photo…
          </p>
        )}

        {photo ? (
          <div className="overflow-hidden rounded-box border border-line">
            <div className="flex h-[220px] items-center justify-center bg-sunken">
              <img
                src={photo.url}
                alt="Your character"
                onLoad={(e) => photoLoaded(e.currentTarget)}
                className="h-full w-auto max-w-full object-contain"
              />
            </div>
            {selectedCharacter && selectedCharacter.photos.length > 1 && (
              <div className="flex flex-col gap-1.5 border-t border-line px-3 py-2.5">
                <span className="text-[13px] text-muted">Other photos of {selectedCharacter.name}, best first</span>
                <div className="flex gap-1.5 overflow-x-auto pb-1">
                  {replacePhotos(selectedCharacter).map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      disabled={busy}
                      aria-pressed={p.id === photo.photoId}
                      title={shots.find((s) => s.id === p.shot)?.label ?? p.shot}
                      onClick={() => chooseCharacter(selectedCharacter, p.id)}
                      className={`size-12 shrink-0 overflow-hidden rounded-lg border-2 ${
                        p.id === photo.photoId ? 'border-ink' : 'border-transparent hover:border-line-strong'
                      }`}
                    >
                      <img src={mediaUrl(p.image_url)} alt="" className="size-full bg-sunken object-cover" />
                    </button>
                  ))}
                </div>
              </div>
            )}
            <div className="flex items-center justify-between gap-3 border-t border-line px-3 py-2.5">
              <span className="truncate text-sm font-medium">
                {selectedCharacter ? `${selectedCharacter.name}${photoShotLabel(photo, shots)}` : photo.file.name}
              </span>
              <button type="button" disabled={busy} onClick={() => setPhoto(null)} className={`${secondaryButton} h-10 pointer-coarse:h-11`}>
                Remove
              </button>
            </div>
          </div>
        ) : (
          <DropBox
            id="replace-photo"
            accept={PHOTO_TYPES.join(',')}
            disabled={busy}
            onFile={pickPhoto}
            title={characters?.length ? 'Or drop a photo here' : 'Drop a photo here or choose a file'}
            touchTitle={characters?.length ? 'Or tap to choose a photo' : 'Tap to choose a photo'}
            detail="ONE person, facing the camera · JPEG, PNG or WebP"
          />
        )}
        {photoRejection && <FieldError>{photoRejection}</FieldError>}
        <Checks items={photoChecks} />

        {photo && !photo.characterId && (
          <label className="flex cursor-pointer items-start gap-2.5 text-sm leading-[1.45]">
            <input
              type="checkbox"
              checked={consent}
              disabled={busy}
              onChange={(e) => setConsent(e.target.checked)}
              className="mt-px size-[18px] shrink-0 accent-ink"
            />
            This is me, an adult who agreed to it, or a character I invented.
          </label>
        )}

        {characters?.length === 0 && (
          <p className="rounded-field bg-paper px-3 py-2.5 text-sm leading-[1.45]">
            Tip: save your character on the <a href="#characters" className="font-semibold underline underline-offset-3">Characters</a>{' '}
            page. Its Full body photo is then one tap away here, every time.
          </p>
        )}
        <TipsPanel title="What makes a good character photo" tips={PHOTO_TIPS} defaultOpen={!photo} />
      </Step>

      {/* ---------------------------------------------------------------- 3. Quality */}
      <Step number={3} title="Quality">
        <fieldset className="min-w-0">
          <legend className="sr-only">Quality</legend>
          <div className="grid grid-cols-2 gap-2">
            {replacer.qualities.map((option) => {
              const optionNeed = needFor(option.id, seconds)
              const detail = [outputSize(option.size), optionNeed !== null ? `needs ${formatClock(optionNeed)} GPU` : null]
                .filter(Boolean)
                .join(' · ')
              return (
                <RadioCard
                  key={option.id}
                  name="replace-quality"
                  checked={quality === option.id}
                  disabled={busy}
                  onChange={() => setQuality(option.id)}
                  title={option.label}
                  detail={detail}
                />
              )
            })}
          </div>
        </fieldset>
        {replacer.gpu_seconds && (
          <p className="text-sm text-muted">
            Low fits more runs into the free daily GPU time. Medium is sharper but uses twice as much.
          </p>
        )}
        {tooBigForADay && (
          <Checks
            items={[
              {
                level: 'error',
                text: `${seconds} s at ${qualityLabel} needs ${formatClock(need!)} of GPU time, more than a whole day of free time (${formatClock(dayTotal!)}).${
                  longestInADay(quality) ? ` Up to ${longestInADay(quality)} s fits.` : ' Pick Low quality.'
                }`,
              },
            ]}
          />
        )}
      </Step>

      {error && <FieldError>{error}</FieldError>}

      <div className="flex flex-col gap-2">
        <button
          type="submit"
          disabled={!ready || busy}
          className={`inline-flex h-[52px] w-full items-center justify-center gap-2.5 rounded-box text-base font-semibold lg:h-12 ${submitClass}`}
        >
          {busy ? (
            <>
              <Spinner size={18} />
              Working…
            </>
          ) : (
            'Replace character'
          )}
        </button>
        {!busy && (
          <p className="text-center text-[13px] text-muted">
            {!scene || !photo
              ? 'Add a clip and your character to start.'
              : warnings > 0
                ? `${warnings} ${warnings === 1 ? 'thing' : 'things'} above could make the result worse. You can still go ahead.`
                : 'Everything we can check looks good.'}
          </p>
        )}
      </div>
    </form>
  )
}

function newScene(file: File): Scene {
  return { file, url: URL.createObjectURL(file), duration: null, width: null, height: null, unplayable: false }
}

function newPhoto(photo: Omit<Photo, 'url' | 'width' | 'height'>): Photo {
  return { ...photo, url: URL.createObjectURL(photo.file), width: null, height: null }
}

function photoShotLabel(photo: Photo, shots: Shot[]): string {
  const label = shots.find((s) => s.id === photo.shot)?.label
  return label ? ` · ${label}` : ''
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value))
}

/** 75.5 → "1:15.5" */
function clock(seconds: number): string {
  const whole = Math.floor(seconds / 60)
  return `${whole}:${(seconds - whole * 60).toFixed(1).padStart(4, '0')}`
}

function Step({ number, title, children }: { number: number; title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <h3 className="flex items-center gap-2 text-[15px] font-semibold">
        <span className="flex size-6 items-center justify-center rounded-full bg-ink text-xs text-white tabular-nums" aria-hidden="true">
          {number}
        </span>
        {title}
      </h3>
      {children}
    </section>
  )
}

/** What the automatic checks found: green for fine, amber for "could be better", red for "can't run". */
function Checks({ items }: { items: { level: Level; text: string }[] }) {
  if (!items.length) return null
  const styles: Record<Level, string> = {
    ok: 'text-ink',
    warn: 'bg-warn-bg text-warn-ink',
    error: 'bg-danger-bg text-danger-ink',
  }
  return (
    <ul className="flex flex-col gap-1.5" role="status">
      {items.map((item) => (
        <li key={item.text} className={`flex items-start gap-2 rounded-field text-[13px] leading-[1.45] ${item.level === 'ok' ? '' : 'px-3 py-2'} ${styles[item.level]}`}>
          {item.level === 'ok' ? (
            <CheckIcon size={16} className="mt-px shrink-0 text-ok" />
          ) : (
            <AlertCircleIcon size={16} className="mt-px shrink-0" />
          )}
          {item.text}
        </li>
      ))}
    </ul>
  )
}

function RadioCard({
  name,
  checked,
  disabled,
  onChange,
  title,
  detail,
}: {
  name: string
  checked: boolean
  disabled?: boolean
  onChange: () => void
  title: string
  detail: string
}) {
  return (
    <label
      className={`flex min-h-16 gap-2.5 rounded-field border-[1.5px] p-3 has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-ink ${
        checked ? 'border-ink bg-paper-2' : 'border-line bg-surface'
      } ${disabled ? 'cursor-not-allowed opacity-45' : 'cursor-pointer'}`}
    >
      <input
        type="radio"
        name={name}
        checked={checked}
        disabled={disabled}
        onChange={onChange}
        className="mt-0.5 size-[18px] shrink-0 accent-ink focus-visible:outline-none"
      />
      <span className="flex min-w-0 flex-col gap-0.5">
        <span className="text-[15px] font-semibold">{title}</span>
        <span className="text-[13px] leading-[1.4] text-muted">{detail}</span>
      </span>
    </label>
  )
}

function Slider({
  id,
  label,
  value,
  display,
  min,
  max,
  step,
  disabled,
  onChange,
}: {
  id: string
  label: string
  value: number
  display: string
  min: number
  max: number
  step: number
  disabled?: boolean
  onChange: (value: number) => void
}) {
  const fill = max > min ? ((value - min) / (max - min)) * 100 : 100
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-baseline justify-between gap-3">
        <label htmlFor={id} className="text-sm font-semibold">
          {label}
        </label>
        <span className="text-[15px] font-semibold tabular-nums">{display}</span>
      </div>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled || max <= min}
        onChange={(e) => onChange(Number(e.target.value))}
        className="zv-range"
        style={{ '--fill': `${fill}%` } as CSSProperties}
      />
    </div>
  )
}

/** A file picker you can also drop onto. */
function DropBox({
  id,
  accept,
  disabled,
  onFile,
  title,
  touchTitle,
  detail,
}: {
  id: string
  accept: string
  disabled?: boolean
  onFile: (file: File | undefined) => void
  title: string
  touchTitle: string
  detail: string
}) {
  const [dragging, setDragging] = useState(false)

  function drop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    if (!disabled) onFile(event.dataTransfer.files[0])
  }

  return (
    <div>
      <input
        id={id}
        type="file"
        accept={accept}
        disabled={disabled}
        className="peer sr-only"
        onChange={(e) => {
          onFile(e.target.files?.[0])
          e.target.value = ''
        }}
      />
      <label
        htmlFor={id}
        onDragOver={(e) => {
          e.preventDefault()
          if (!disabled) setDragging(true)
        }}
        onDragLeave={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false)
        }}
        onDrop={drop}
        className={`flex h-32 flex-col items-center justify-center gap-2 rounded-box border-[1.5px] px-4 text-center peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-ink ${
          dragging ? 'border-solid border-ink bg-paper' : 'border-dashed border-line-strong bg-paper-2'
        } ${disabled ? 'cursor-not-allowed opacity-45' : 'cursor-pointer'}`}
      >
        <span className="flex size-9 items-center justify-center rounded-full border border-line bg-surface text-ink">
          <UploadIcon size={18} />
        </span>
        <span className="text-[15px] font-semibold pointer-fine:hidden">{touchTitle}</span>
        <span className="hidden text-[15px] font-semibold pointer-fine:inline">{title}</span>
        <span className="text-[13px] text-muted">{detail}</span>
      </label>
    </div>
  )
}
