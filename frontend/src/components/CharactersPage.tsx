import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  createCharacter,
  listCharacters,
  mediaUrl,
  type Character,
  type CharacterKind,
  type CharacterPhoto,
  type Shot,
} from '../lib/api'
import { errorMessage, mainPhoto, setProgress } from '../lib/characters'
import { card, cardHeading, primaryButton, secondaryButton } from '../lib/ui'
import { CharacterDetail } from './CharacterDetail'
import type { CharacterVideoProps } from './CharacterVideoPanel'
import { FieldError } from './FieldError'
import { GhostMark, Spinner } from './icons'

interface Props {
  /** Load this photo into the image editor, to make another shot of the same character. */
  onMakeShot: (character: Character, photo: CharacterPhoto, shot: Shot) => Promise<void>
  /** Open Replace character with this photo; null when Replace character isn't set up. */
  onUseInReplace: ((character: Character, photo: CharacterPhoto) => void) | null
  onMakeVideo: (character: Character, photo: CharacterPhoto) => Promise<void>
  characterVideo: ((character: Character) => CharacterVideoProps) | null
}

/** Characters: pick or add one on the left, its training photos on the right. */
export function CharactersPage({ onMakeShot, onUseInReplace, onMakeVideo, characterVideo }: Props) {
  const [characters, setCharacters] = useState<Character[] | null>(null)
  const [shots, setShots] = useState<Shot[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [adding, setAdding] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(
    () =>
      listCharacters()
        .then((result) => {
          setCharacters(result.characters)
          setShots(result.shots)
          setError(null)
        })
        .catch((e) => setError(errorMessage(e))),
    [],
  )
  useEffect(() => {
    load()
  }, [load])

  const selected = characters?.find((c) => c.id === selectedId) ?? characters?.[0] ?? null
  const showForm = adding || characters?.length === 0

  return (
    <div className="flex flex-col gap-4 lg:grid lg:grid-cols-[minmax(0,380px)_minmax(0,1fr)] lg:items-start lg:gap-6">
      <section className={`${card} flex flex-col gap-4`}>
        <div className="flex items-center justify-between gap-3">
          <h2 className={cardHeading}>Characters</h2>
          {!showForm && characters && (
            <button type="button" onClick={() => setAdding(true)} className={`${secondaryButton} h-9 pointer-coarse:h-11`}>
              New character
            </button>
          )}
        </div>

        {error && (
          <div className="flex flex-col items-start gap-3">
            <FieldError>{error}</FieldError>
            <button type="button" onClick={load} className={`${secondaryButton} h-9 pointer-coarse:h-11`}>
              Try again
            </button>
          </div>
        )}
        {!characters && !error && <div className="h-[72px] rounded-field bg-sunken" />}

        {showForm && (
          <NewCharacterForm
            onCancel={characters?.length ? () => setAdding(false) : null}
            onCreated={(created) => {
              setCharacters((current) => [created, ...(current ?? [])])
              setSelectedId(created.id)
              setAdding(false)
            }}
          />
        )}

        {!!characters?.length && (
          <ul className="flex flex-col gap-2">
            {characters.map((character) => {
              const photo = mainPhoto(character)
              const progress = setProgress(character, shots)
              const current = character.id === selected?.id
              return (
                <li key={character.id}>
                  <button
                    type="button"
                    aria-current={current || undefined}
                    onClick={() => setSelectedId(character.id)}
                    className={`flex w-full items-center gap-3 rounded-field border-[1.5px] p-2 text-left ${
                      current ? 'border-ink bg-paper-2' : 'border-line hover:bg-paper-2'
                    }`}
                  >
                    {photo ? (
                      <img src={mediaUrl(photo.image_url)} alt="" className="size-12 shrink-0 rounded-lg bg-sunken object-cover" />
                    ) : (
                      <span className="flex size-12 shrink-0 items-center justify-center rounded-lg bg-sunken">
                        <GhostMark className="size-6" />
                      </span>
                    )}
                    <span className="flex min-w-0 flex-col gap-0.5">
                      <span className="truncate text-[15px] font-semibold">{character.name}</span>
                      <span className="text-[13px] text-muted tabular-nums">
                        {character.kind === 'person' ? 'Real person' : 'Original'} · {progress.have} of {progress.target} photos
                      </span>
                    </span>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </section>

      {selected ? (
        <CharacterDetail
          key={selected.id}
          character={selected}
          shots={shots}
          onChange={(updated) => setCharacters((current) => current?.map((c) => (c.id === updated.id ? updated : c)) ?? null)}
          onDeleted={() => setCharacters((current) => current?.filter((c) => c.id !== selected.id) ?? null)}
          onMakeShot={onMakeShot}
          onUseInReplace={onUseInReplace}
          onMakeVideo={onMakeVideo}
          characterVideo={characterVideo}
        />
      ) : (
        characters && (
          <section className={`${card} flex flex-col gap-3`}>
            <h2 className={cardHeading}>How it works</h2>
            <ol className="flex list-decimal flex-col gap-2 pl-5 text-[15px] leading-[1.45]">
              <li>Add a character: yourself, someone who agreed, or one you invented.</li>
              <li>Add one good Full body photo. That's all Replace character needs to put them into any video.</li>
              <li>Fill the rest of the photo list. About 20 photos is enough, and each slot says what to take.</li>
              <li>Download the training set, ready for training on a rented GPU.</li>
            </ol>
            <p className="text-sm text-muted">
              Training isn't built into Zuri yet. The full set is for that; Replace character works from one photo today.
            </p>
          </section>
        )
      )}
    </div>
  )
}

const KINDS: { id: CharacterKind; label: string; detail: string }[] = [
  { id: 'person', label: 'Real person', detail: 'You, or someone who agreed' },
  { id: 'original', label: 'Original', detail: 'A character you invented' },
]

function NewCharacterForm({ onCreated, onCancel }: { onCreated: (character: Character) => void; onCancel: (() => void) | null }) {
  const [name, setName] = useState('')
  const [kind, setKind] = useState<CharacterKind>('person')
  const [consent, setConsent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!name.trim()) return setError('Give the character a name.')
    if (kind === 'person' && !consent) return setError('Please tick the box first.')
    setBusy(true)
    setError(null)
    try {
      onCreated(await createCharacter(name.trim(), kind, kind === 'person' && consent))
    } catch (e) {
      setError(errorMessage(e))
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <div className="flex flex-col gap-2">
        <label htmlFor="character-name" className="text-sm font-semibold">
          Name
        </label>
        <input
          id="character-name"
          value={name}
          maxLength={60}
          autoComplete="off"
          onChange={(e) => setName(e.target.value)}
          className="h-11 rounded-field border border-line-strong bg-surface px-3.5 text-base focus:border-ink focus:outline-3 focus:outline-offset-0 focus:outline-line lg:text-[15px]"
        />
      </div>

      <fieldset>
        <legend className="mb-2 text-sm font-semibold">Who is it?</legend>
        <div className="grid grid-cols-2 gap-2">
          {KINDS.map((option) => (
            <label
              key={option.id}
              className={`flex min-h-16 cursor-pointer items-start gap-2.5 rounded-field border-[1.5px] px-3 py-2.5 has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-ink ${
                kind === option.id ? 'border-ink bg-paper-2' : 'border-line bg-surface'
              }`}
            >
              <input
                type="radio"
                name="character-kind"
                value={option.id}
                checked={kind === option.id}
                onChange={() => setKind(option.id)}
                className="mt-0.5 size-[18px] shrink-0 accent-ink focus-visible:outline-none"
              />
              <span className="flex flex-col gap-0.5">
                <span className="text-[15px] font-semibold">{option.label}</span>
                <span className="text-[13px] text-muted">{option.detail}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      {kind === 'person' && (
        <label className="flex cursor-pointer items-start gap-2.5 text-sm leading-[1.45]">
          <input
            type="checkbox"
            checked={consent}
            onChange={(e) => setConsent(e.target.checked)}
            className="mt-px size-[18px] shrink-0 accent-ink"
          />
          This is me, or an adult who agreed to an AI version of themselves.
        </label>
      )}

      {error && <FieldError>{error}</FieldError>}

      <div className="flex gap-2">
        {onCancel && (
          <button type="button" onClick={onCancel} className={`${secondaryButton} h-11 flex-1 rounded-box`}>
            Cancel
          </button>
        )}
        <button type="submit" disabled={busy} className={`${primaryButton} h-11 flex-1 text-[15px]`}>
          {busy && <Spinner size={16} />}
          Add character
        </button>
      </div>
    </form>
  )
}
