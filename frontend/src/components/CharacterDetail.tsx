import { useState, type FormEvent } from 'react'
import {
  addCharacterPhoto,
  deleteCharacter,
  trainingSetUrl,
  updateCharacter,
  type Character,
  type CharacterPhoto,
  type Shot,
} from '../lib/api'
import { errorMessage, mainPhoto, replacePhoto, setProgress } from '../lib/characters'
import type { Tip } from '../lib/guides'
import { mediaUrl } from '../lib/api'
import { card, cardHeading, primaryButton, secondaryButton } from '../lib/ui'
import { FieldError } from './FieldError'
import { AlertCircleIcon, CheckIcon, ChevronIcon, DownloadIcon, PencilIcon, TrashIcon } from './icons'
import { ShotSection } from './ShotSection'
import { CharacterVideoPanel, type CharacterVideoProps } from './CharacterVideoPanel'
import { TipsPanel } from './TipsPanel'

interface Props {
  character: Character
  shots: Shot[]
  onChange: (character: Character) => void
  onDeleted: () => void
  onMakeShot: (character: Character, photo: CharacterPhoto, shot: Shot) => Promise<void>
  /** Open Replace character with this photo; null when Replace character isn't set up. */
  onUseInReplace: ((character: Character, photo: CharacterPhoto) => void) | null
  /** Put a photo into the video form (any video model, e.g. H3 on your GPU). */
  onMakeVideo: (character: Character, photo: CharacterPhoto) => Promise<void>
  /** Reference to Video with H3; null when there's no GPU set up. */
  characterVideo: ((character: Character) => CharacterVideoProps) | null
}

const button = `${secondaryButton} h-9 pointer-coarse:h-11`
const iconButton = `${secondaryButton} size-9 px-0 pointer-coarse:size-11`

const PHOTO_TIPS = [
  'Use the back camera and let someone else hold the phone. Selfies bend the face and are often mirrored.',
  'Wipe the lens and stand near a window, with even light on the face. No filters, beauty mode or portrait blur.',
  'Change clothes and places between photos, so the AI learns the person and not the outfit.',
  'Keep what is always there (scars, tattoos, glasses, hairstyle) clear and the same in every photo.',
  'One person per photo, with nothing covering the face. Leave out anything blurry.',
]

/** Answers "do I need a character sheet?": what each part of Zuri does with these photos. */
const USES: Tip[] = [
  {
    title: 'Make a video',
    text: 'puts the main picture into New video. Pick the model, write what happens, press Generate. Use the same character photo every time and the person stays recognisable.',
  },
  {
    title: 'Replace character uses ONE photo,',
    text: 'the best Full body one. No character sheet needed: a single clear person works best, and a grid of views would be copied as it is.',
  },
  {
    title: 'Make with AI',
    text: '(invented characters) turns the main picture into the other shots, so the whole set stays the same person.',
  },
  {
    title: 'The full set, about 20 photos,',
    text: 'is for training your own model (a LoRA) on a rented GPU. That is what keeps the face exactly the same across many new videos.',
  },
]

/** One character: its progress, its photos by shot, and the training set download. */
export function CharacterDetail({ character, shots, onChange, onDeleted, onMakeShot, onUseInReplace, onMakeVideo, characterVideo }: Props) {
  const [panel, setPanel] = useState<'none' | 'rename' | 'delete'>('none')
  const [name, setName] = useState(character.name)
  // What's running now: "character" (rename, delete) or the id of the shot being filled.
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<{ where: string; text: string } | null>(null)
  const [openPhotoId, setOpenPhotoId] = useState<string | null>(null)

  const progress = setProgress(character, shots)
  const main = mainPhoto(character)
  const isPerson = character.kind === 'person'

  async function run(where: string, action: () => Promise<void>) {
    setBusy(where)
    setError(null)
    try {
      await action()
    } catch (e) {
      setError({ where, text: errorMessage(e) })
    } finally {
      setBusy(null)
    }
  }

  /** Upload one at a time, so each photo shows up as it lands and one bad file doesn't lose the rest. */
  function addPhotos(shot: Shot, files: File[]) {
    run(shot.id, async () => {
      const failed: string[] = []
      for (const file of files) {
        try {
          onChange(await addCharacterPhoto(character.id, file, shot.id))
        } catch (e) {
          failed.push(`${file.name}: ${errorMessage(e)}`)
        }
      }
      if (failed.length) throw new Error(failed.join(' '))
    })
  }

  function rename(event: FormEvent) {
    event.preventDefault()
    run('character', async () => {
      onChange(await updateCharacter(character.id, { name }))
      setPanel('none')
    })
  }

  return (
    <section className={`${card} flex flex-col gap-5`}>
      <div className="flex flex-col gap-3">
        <div className="flex items-start justify-between gap-3">
          <div className="flex min-w-0 flex-col gap-1">
            <h2 className={`${cardHeading} truncate`}>{character.name}</h2>
            <p className="text-sm text-muted">
              Prompt word: <span className="font-semibold break-all text-ink">{character.trigger}</span>
            </p>
          </div>
          <div className="flex shrink-0 gap-2">
            <button
              type="button"
              aria-label="Rename"
              title="Rename"
              aria-expanded={panel === 'rename'}
              onClick={() => {
                setName(character.name)
                setPanel(panel === 'rename' ? 'none' : 'rename')
              }}
              className={iconButton}
            >
              <PencilIcon size={18} />
            </button>
            <button
              type="button"
              aria-label="Delete character"
              title="Delete character"
              aria-expanded={panel === 'delete'}
              onClick={() => setPanel(panel === 'delete' ? 'none' : 'delete')}
              className={`${iconButton} hover:text-danger`}
            >
              <TrashIcon size={18} />
            </button>
          </div>
        </div>

        {panel === 'rename' && (
          <form onSubmit={rename} className="flex gap-2">
            <label htmlFor="rename-character" className="sr-only">
              Name
            </label>
            <input
              id="rename-character"
              autoFocus
              value={name}
              maxLength={60}
              onChange={(e) => setName(e.target.value)}
              onKeyDown={(e) => e.key === 'Escape' && setPanel('none')}
              className="h-11 min-w-0 flex-1 rounded-field border border-line-strong bg-surface px-3 text-base focus:border-ink focus:outline-3 focus:outline-offset-0 focus:outline-line lg:text-sm"
            />
            <button type="submit" disabled={busy === 'character'} className={`${secondaryButton} h-11`}>
              Save
            </button>
          </form>
        )}
        {panel === 'delete' && (
          <div className="flex flex-col gap-2.5 rounded-box border border-danger-line bg-danger-bg p-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-sm text-danger-ink">Delete this character and all its photos? This can't be undone.</p>
            <div className="flex gap-2">
              <button type="button" onClick={() => setPanel('none')} className={`${button} flex-1 sm:flex-none`}>
                Keep
              </button>
              <button
                type="button"
                disabled={busy !== null}
                onClick={() =>
                  run('character', async () => {
                    await deleteCharacter(character.id)
                    onDeleted()
                  })
                }
                className="inline-flex h-9 flex-1 items-center justify-center gap-1.5 rounded-field bg-danger px-3 text-sm font-semibold text-white hover:bg-danger-ink disabled:opacity-60 pointer-coarse:h-11 sm:flex-none"
              >
                <TrashIcon size={16} />
                Delete
              </button>
            </div>
          </div>
        )}
        {error?.where === 'character' && <FieldError>{error.text}</FieldError>}

        <div className="flex flex-col gap-2">
          <p className="text-sm text-muted tabular-nums">
            <span className="font-semibold text-ink">
              {progress.have} of {progress.target}
            </span>{' '}
            photos
          </p>
          <div
            role="progressbar"
            aria-label="Photos collected"
            aria-valuemin={0}
            aria-valuemax={progress.target}
            aria-valuenow={progress.have}
            className="h-1.5 overflow-hidden rounded-full bg-line"
          >
            <div
              className="h-full rounded-full bg-accent"
              style={{ width: `${(progress.have / Math.max(1, progress.target)) * 100}%` }}
            />
          </div>
        </div>

        {character.photos.length > 0 && (
          <div className="flex flex-col gap-2 sm:flex-row">
            {main && (
              <button
                type="button"
                disabled={busy !== null}
                onClick={() => run('character', () => onMakeVideo(character, main))}
                className={`${primaryButton} h-11 px-[18px] text-[15px] disabled:opacity-60`}
              >
                Make a video
              </button>
            )}
            <a href={trainingSetUrl(character.id)} className={`${secondaryButton} h-11 px-[18px] text-[15px]`}>
              <DownloadIcon size={18} />
              Download training set
            </a>
          </div>
        )}
      </div>

      {characterVideo && character.photos.length > 0 && (
        <CharacterVideoPanel key={character.id} {...characterVideo(character)} photoCount={character.photos.length} />
      )}

      {onUseInReplace && <ReplaceReadiness character={character} shots={shots} onUse={onUseInReplace} />}

      <TipsPanel title="How Zuri uses these photos" tips={USES} />

      {isPerson ? (
        <details className="group rounded-box border border-line">
          <summary className="flex h-12 cursor-pointer items-center justify-between px-3.5 text-[15px] font-semibold">
            How to take the photos
            <ChevronIcon size={20} className="text-muted group-open:rotate-180" />
          </summary>
          <ul className="flex list-disc flex-col gap-2 border-t border-line py-3.5 pr-3.5 pl-8 text-sm leading-[1.45]">
            {PHOTO_TIPS.map((tip) => (
              <li key={tip}>{tip}</li>
            ))}
          </ul>
        </details>
      ) : (
        <p className="rounded-field bg-paper px-3 py-2.5 text-sm leading-[1.45]">
          {main
            ? 'Make with AI opens the main picture in the image editor. If the result really matches, press Add to character under it.'
            : 'Start with one picture you love, under "Face, front" or "Full body". The other shots can be made from it.'}
        </p>
      )}

      <div className="flex flex-col">
        {shots.map((shot) => (
          <ShotSection
            key={shot.id}
            shot={shot}
            shots={shots}
            character={character}
            mainId={main?.id ?? null}
            busy={busy}
            error={error?.where === shot.id ? error.text : null}
            openPhotoId={openPhotoId}
            onOpenPhoto={setOpenPhotoId}
            onAdd={(files) => addPhotos(shot, files)}
            onMake={!isPerson && main ? () => run(shot.id, () => onMakeShot(character, main, shot)) : null}
            onChange={onChange}
          />
        ))}
      </div>
    </section>
  )
}

/** Is this character ready for Replace character, and with which photo? */
function ReplaceReadiness({
  character,
  shots,
  onUse,
}: {
  character: Character
  shots: Shot[]
  onUse: (character: Character, photo: CharacterPhoto) => void
}) {
  const best = replacePhoto(character)
  if (!best) {
    return (
      <p className="flex items-start gap-2 rounded-field bg-paper px-3 py-2.5 text-sm leading-[1.45]">
        <AlertCircleIcon size={18} className="mt-px shrink-0 text-muted" />
        To put {character.name} into a video with Replace character, add one Full body photo: head to feet, facing the
        camera.
      </p>
    )
  }
  const label = shots.find((s) => s.id === best.photo.shot)?.label ?? best.photo.shot
  return (
    <div className="flex flex-col gap-3 rounded-box border border-line p-3 sm:flex-row sm:items-center">
      <img src={mediaUrl(best.photo.image_url)} alt="" className="size-16 shrink-0 rounded-lg bg-sunken object-cover" />
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        {best.ideal ? (
          <p className="flex items-center gap-1.5 text-[15px] font-semibold">
            <CheckIcon size={18} className="shrink-0 text-ok" />
            Ready for Replace character
          </p>
        ) : (
          <p className="flex items-center gap-1.5 text-[15px] font-semibold text-warn-ink">
            <AlertCircleIcon size={18} className="shrink-0" />
            Works, but could be better
          </p>
        )}
        <p className="text-sm leading-[1.45] text-muted">
          {best.ideal
            ? `It will use this ${label} photo. You can pick another one there.`
            : best.photo.small
              ? `It will use this ${label} photo, but it's small, so the face may come out soft. Add a bigger Full body photo.`
              : `It will use this ${label} photo. A Full body photo, facing the camera, swaps much better.`}
        </p>
      </div>
      <button
        type="button"
        onClick={() => onUse(character, best.photo)}
        className={`${secondaryButton} h-10 pointer-coarse:h-11`}
      >
        Use in Replace character
      </button>
    </div>
  )
}
