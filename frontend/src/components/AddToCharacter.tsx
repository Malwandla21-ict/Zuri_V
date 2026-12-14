import { useState } from 'react'
import { addCharacterPhoto, fetchResultFile, listCharacters, type Character, type Job, type Shot } from '../lib/api'
import { errorMessage } from '../lib/characters'
import { secondaryButton } from '../lib/ui'
import { FieldError } from './FieldError'
import { CheckIcon, Spinner } from './icons'

/** The shot being made from the Characters page, so the right one is already picked here. */
export interface ShotTarget {
  characterId: string
  shotId: string
}

const select =
  'h-11 min-w-0 flex-auto cursor-pointer rounded-field border border-line-strong bg-surface px-3 text-base focus:border-ink focus:outline-3 focus:outline-offset-0 focus:outline-line lg:text-sm'
const link = 'font-semibold text-ink underline underline-offset-3'

/** Under an edited image: save it as a training photo of an invented character. */
export function AddToCharacter({ job, target }: { job: Job; target: ShotTarget | null }) {
  const [choices, setChoices] = useState<{ shots: Shot[]; characters: Character[] } | null>(null)
  const [characterId, setCharacterId] = useState('')
  const [shotId, setShotId] = useState('')
  const [busy, setBusy] = useState(false)
  const [added, setAdded] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function run(action: () => Promise<void>) {
    setBusy(true)
    setError(null)
    try {
      await action()
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  function open() {
    if (choices) return setChoices(null)
    setAdded(null)
    run(async () => {
      const { shots, characters } = await listCharacters()
      // AI pictures of a real person drift away from their real face, so those sets take photos only.
      const originals = characters.filter((c) => c.kind === 'original')
      const wanted = originals.find((c) => c.id === target?.characterId)
      setCharacterId((wanted ?? originals[0])?.id ?? '')
      setShotId((wanted && target?.shotId) ?? shots[0]?.id ?? '')
      setChoices({ shots, characters: originals })
    })
  }

  function add() {
    run(async () => {
      const updated = await addCharacterPhoto(characterId, await fetchResultFile(job), shotId)
      setAdded(updated.name)
      setChoices(null)
    })
  }

  return (
    <div className="flex flex-col gap-2.5">
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          aria-expanded={choices !== null}
          disabled={busy}
          onClick={open}
          className={`${secondaryButton} h-9 pointer-coarse:h-11`}
        >
          {busy && <Spinner size={16} />}
          Add to character
        </button>
        {added && (
          <p className="flex items-center gap-1.5 text-sm">
            <CheckIcon size={16} className="text-ok" />
            Added to {added}.
            <a href="#characters" className={link}>
              Open
            </a>
          </p>
        )}
      </div>
      {choices && choices.characters.length > 0 && (
        <div className="flex flex-col gap-2 rounded-box border border-line bg-paper-2 p-3 sm:flex-row">
          <select aria-label="Character" value={characterId} onChange={(e) => setCharacterId(e.target.value)} className={select}>
            {choices.characters.map((character) => (
              <option key={character.id} value={character.id}>
                {character.name}
              </option>
            ))}
          </select>
          <select aria-label="Shot" value={shotId} onChange={(e) => setShotId(e.target.value)} className={select}>
            {choices.shots.map((shot) => (
              <option key={shot.id} value={shot.id}>
                {shot.label}
              </option>
            ))}
          </select>
          <button type="button" disabled={busy} onClick={add} className={`${secondaryButton} h-11 px-5`}>
            Add
          </button>
        </div>
      )}
      {choices && choices.characters.length === 0 && (
        <p className="text-sm text-muted">
          This works for original characters, and you don't have one yet.{' '}
          <a href="#characters" className={link}>
            Open Characters
          </a>
        </p>
      )}
      {error && <FieldError>{error}</FieldError>}
    </div>
  )
}
