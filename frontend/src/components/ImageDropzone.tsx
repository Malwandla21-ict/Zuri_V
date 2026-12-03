import { useRef, useState, type DragEvent } from 'react'
import { UploadIcon, XIcon } from './icons'

const ACCEPTED_TYPES = ['image/jpeg', 'image/png', 'image/webp']
const MAX_MB = 10

interface Props {
  file: File | null
  previewUrl: string | null
  disabled?: boolean
  onSelect: (file: File) => void
  onClear: () => void
  onError: (message: string) => void
}

export function ImageDropzone({ file, previewUrl, disabled, onSelect, onClear, onError }: Props) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)

  // Check the file in the browser first: instant feedback, no wasted upload.
  // (The backend checks again, because browser checks can be bypassed.)
  function accept(candidate: File | undefined) {
    if (!candidate) return
    if (!ACCEPTED_TYPES.includes(candidate.type)) {
      onError('Please choose a JPEG, PNG or WebP image.')
      return
    }
    if (candidate.size > MAX_MB * 1024 * 1024) {
      onError(`That image is over ${MAX_MB} MB. Please choose a smaller one.`)
      return
    }
    onSelect(candidate)
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault() // stop the browser from opening the file in the tab
    setDragging(false)
    if (!disabled) accept(event.dataTransfer.files[0])
  }

  if (file && previewUrl) {
    return (
      <div className="group relative overflow-hidden rounded-2xl border border-zinc-800 bg-zinc-900">
        <img src={previewUrl} alt="Selected image preview" className="mx-auto max-h-80 w-full object-contain" />
        <div className="absolute inset-x-0 bottom-0 flex items-center justify-between gap-3 bg-gradient-to-t from-black/80 to-transparent px-4 pb-3 pt-10 text-sm">
          <span className="truncate text-zinc-200">{file.name}</span>
          <button
            type="button"
            onClick={onClear}
            disabled={disabled}
            className="flex shrink-0 items-center gap-1.5 rounded-lg bg-white/10 px-3 py-1.5 font-medium text-white backdrop-blur transition hover:bg-white/20 disabled:opacity-40"
          >
            <XIcon className="size-4" /> Remove
          </button>
        </div>
      </div>
    )
  }

  return (
    <div
      role="button"
      tabIndex={disabled ? -1 : 0}
      aria-label="Upload an image: drop it here or press Enter to browse"
      aria-disabled={disabled}
      onClick={() => !disabled && inputRef.current?.click()}
      onKeyDown={(e) => {
        if (!disabled && (e.key === 'Enter' || e.key === ' ')) {
          e.preventDefault()
          inputRef.current?.click()
        }
      }}
      onDragOver={(e) => {
        e.preventDefault()
        if (!disabled) setDragging(true)
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
      className={`flex h-64 cursor-pointer flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed px-6 text-center transition outline-none focus-visible:ring-2 focus-visible:ring-violet-500 ${
        dragging
          ? 'scale-[1.01] border-violet-400 bg-violet-500/10'
          : 'border-zinc-700 bg-zinc-900/60 hover:border-zinc-500 hover:bg-zinc-900'
      }`}
    >
      <div className="rounded-full bg-gradient-to-br from-violet-500/20 to-pink-500/20 p-4 ring-1 ring-white/10">
        <UploadIcon className="size-7 text-violet-300" />
      </div>
      <div>
        <p className="font-medium text-zinc-100">
          {dragging ? 'Drop it!' : 'Drag & drop an image'}
        </p>
        <p className="mt-1 text-sm text-zinc-400">
          or <span className="text-violet-300 underline-offset-4 hover:underline">browse</span> · JPEG, PNG,
          WebP up to {MAX_MB} MB
        </p>
      </div>
      <input
        ref={inputRef}
        type="file"
        accept={ACCEPTED_TYPES.join(',')}
        className="hidden"
        onChange={(e) => {
          accept(e.target.files?.[0])
          e.target.value = '' // allow picking the same file again
        }}
      />
    </div>
  )
}
