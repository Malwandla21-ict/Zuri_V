import type { Character, CharacterPhoto, Shot } from './api'

export function mainPhoto(character: Character): CharacterPhoto | null {
  return character.photos.find((p) => p.id === character.main_photo_id) ?? null
}

/** How far a set is, counting each shot only up to its target (ten front photos don't replace a side view). */
export function setProgress(character: Character, shots: Shot[]): { have: number; target: number } {
  let have = 0
  let target = 0
  for (const shot of shots) {
    target += shot.target
    have += Math.min(shot.target, character.photos.filter((p) => p.shot === shot.id).length)
  }
  return { have, target }
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'Something went wrong. Please try again.'
}

/** Shots that make a good Replace character reference, best first. */
const REPLACE_SHOTS = ['full', 'half']

/** A character's photos in the order Replace character should offer them: Full body, Waist up, then the rest. */
export function replacePhotos(character: Character): CharacterPhoto[] {
  const rank = (photo: CharacterPhoto) => {
    const shot = REPLACE_SHOTS.indexOf(photo.shot)
    return (shot === -1 ? REPLACE_SHOTS.length : shot) * 2 + (photo.small ? 1 : 0)
  }
  // Within a shot, the biggest photo first.
  return [...character.photos].sort((a, b) => rank(a) - rank(b) || b.width * b.height - a.width * a.height)
}

/** The photo Replace character uses unless you pick another, and whether it's a good kind of shot for it. */
export function replacePhoto(character: Character): { photo: CharacterPhoto; ideal: boolean } | null {
  const photo = replacePhotos(character)[0]
  if (!photo) return null
  return { photo, ideal: REPLACE_SHOTS.includes(photo.shot) && !photo.small }
}
