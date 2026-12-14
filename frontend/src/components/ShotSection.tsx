import { useRef, useState } from 'react'
import {
  deleteCharacterPhoto,
  mediaUrl,
  updateCharacter,
  updateCharacterPhoto,
  type Character,
  type CharacterPhoto,
  type Shot,
} from '../lib/api'
import { errorMessage } from '../lib/characters'
import { secondaryButton } from '../lib/ui'
import { FieldError } from './FieldError'
import { CheckIcon, Spinner, TrashIcon } from './icons'

const button = `${secondaryButton} h-9 pointer-coarse:h-11`
const input =
  'min-w-0 rounded-field border border-line-strong bg-surface px-3 text-base focus:border-ink focus:outline-3 focus:outline-offset-0 focus:outline-line lg:text-sm'

interface Props {
  shot: Shot
  shots: Shot[]
  character: Character
  mainId: string | null
  /** What the character is busy with, if anything (this shot's id while its photos upload). */
  busy: string | null
  error: string | null
  openPhotoId: string | null
  onOpenPhoto: (id: string | null) => void
  onAdd: (files: File[]) => void
  /** Null when there's nothing to make it from, or when it's a real person. */
  onMake: (() => void) | null
  onChange: (character: Character) => void
}

/** One kind of photo, e.g. "Face, front": how to take it, and the ones added so far. */
export function ShotSection({ shot, shots, character, mainId, busy, error, openPhotoId, onOpenPhoto, onAdd, onMake, onChange }: Props) {
  const fileInput = useRef<HTMLInputElement>(null)
  const photos = character.photos.filter((p) => p.shot === shot.id)
  const open = photos.find((p) => p.id === openPhotoId)

  return (
    <div role="group" aria-label={shot.label} className="flex flex-col gap-3 border-t border-line py-4 last:pb-0">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex min-w-0 flex-col gap-0.5">
          <h3 className="flex items-center gap-1.5 text-[15px] font-semibold">
            {shot.label}
            <span className="font-normal text-muted tabular-nums">
              {photos.length} of {shot.target}
            </span>
            {photos.length >= shot.target && <CheckIcon size={16} className="text-ok" />}
          </h3>
          <p className="text-sm text-muted">{shot.tip}</p>
        </div>
        <div className="flex shrink-0 gap-2">
          <input
            ref={fileInput}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            multiple
            hidden
            onChange={(e) => {
              const files = [...(e.target.files ?? [])]
              e.target.value = '' // allows choosing the same files again
              if (files.length) onAdd(files)
            }}
          />
          <button
            type="button"
            disabled={busy !== null}
            aria-label={`Add photos: ${shot.label}`}
            onClick={() => fileInput.current?.click()}
            className={button}
          >
            {busy === shot.id && <Spinner size={16} />}
            Add photos
          </button>
          {onMake && (
            <button type="button" disabled={busy !== null} aria-label={`Make with AI: ${shot.label}`} onClick={onMake} className={button}>
              Make with AI
            </button>
          )}
        </div>
      </div>

      {photos.length > 0 && (
        <ul className="grid grid-cols-4 gap-2 sm:grid-cols-6">
          {photos.map((photo, index) => {
            let badge: string | null = null
            if (photo.small) badge = 'Small'
            else if (photo.id === mainId) badge = 'Main'
            return (
              <li key={photo.id}>
                <button
                  type="button"
                  aria-expanded={photo.id === openPhotoId}
                  aria-label={[`${shot.label}, photo ${index + 1}`, badge].filter(Boolean).join(', ')}
                  onClick={() => onOpenPhoto(photo.id === openPhotoId ? null : photo.id)}
                  className={`relative block w-full rounded-field ${
                    photo.id === openPhotoId ? 'outline-2 outline-offset-2 outline-ink' : ''
                  }`}
                >
                  <img
                    src={mediaUrl(photo.image_url)}
                    alt=""
                    loading="lazy"
                    className="aspect-square w-full rounded-field bg-sunken object-cover"
                  />
                  {badge && (
                    <span
                      className={`absolute bottom-1 left-1 rounded-md px-1.5 py-0.5 text-xs font-semibold ${
                        photo.small ? 'bg-warn-bg text-warn-ink' : 'bg-ink text-white'
                      }`}
                    >
                      {badge}
                    </span>
                  )}
                </button>
              </li>
            )
          })}
        </ul>
      )}
      {open && (
        <PhotoEditor
          key={open.id}
          photo={open}
          shots={shots}
          character={character}
          isMain={open.id === mainId}
          onChange={onChange}
          onClose={() => onOpenPhoto(null)}
        />
      )}
      {error && <FieldError>{error}</FieldError>}
    </div>
  )
}

/** Under the thumbnails: the picked photo's note, its shot, "use as main" and delete. */
function PhotoEditor({
  photo,
  shots,
  character,
  isMain,
  onChange,
  onClose,
}: {
  photo: CharacterPhoto
  shots: Shot[]
  character: Character
  isMain: boolean
  onChange: (character: Character) => void
  onClose: () => void
}) {
  const [note, setNote] = useState(photo.note)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function run(action: () => Promise<Character>, close = false) {
    setBusy(true)
    setError(null)
    try {
      onChange(await action())
      if (close) onClose()
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex flex-col gap-3 rounded-box border border-line bg-paper-2 p-3">
      {photo.small && (
        <p className="rounded-field bg-warn-bg px-3 py-2.5 text-sm text-warn-ink">
          This photo is only {photo.width} × {photo.height}. Use a bigger one if you can, so fine details come through.
        </p>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault()
          run(() => updateCharacterPhoto(character.id, photo.id, { note }))
        }}
        className="flex flex-col gap-2"
      >
        <label htmlFor="photo-note" className="text-sm font-semibold">
          Note <span className="font-normal text-muted">(clothes, place, light, expression)</span>
        </label>
        <div className="flex gap-2">
          <input
            id="photo-note"
            value={note}
            maxLength={200}
            placeholder="wearing a red hoodie, outdoors"
            onChange={(e) => setNote(e.target.value)}
            className={`${input} h-11 flex-1`}
          />
          <button type="submit" disabled={busy || note === photo.note} className={`${secondaryButton} h-11`}>
            Save
          </button>
        </div>
        <p className="text-[13px] text-muted">
          Leave out the face and hair. What you don't mention is what the AI learns as {character.name}.
        </p>
      </form>
      <div className="flex flex-wrap items-center gap-2">
        <select
          aria-label="Shot"
          value={photo.shot}
          disabled={busy}
          onChange={(e) => run(() => updateCharacterPhoto(character.id, photo.id, { shot: e.target.value }))}
          className={`${input} h-9 cursor-pointer pointer-coarse:h-11`}
        >
          {shots.map((shot) => (
            <option key={shot.id} value={shot.id}>
              {shot.label}
            </option>
          ))}
        </select>
        {!isMain && (
          <button
            type="button"
            disabled={busy}
            onClick={() => run(() => updateCharacter(character.id, { main_photo_id: photo.id }))}
            className={button}
          >
            Use as main
          </button>
        )}
        <button
          type="button"
          disabled={busy}
          onClick={() => run(() => deleteCharacterPhoto(character.id, photo.id), true)}
          className={`${button} hover:text-danger`}
        >
          <TrashIcon size={16} />
          Delete photo
        </button>
      </div>
      {error && <FieldError>{error}</FieldError>}
    </div>
  )
}
