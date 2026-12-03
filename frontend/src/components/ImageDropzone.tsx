import { useRef, useState, type DragEvent } from 'react'

const ACCEPTED_TYPES = ['image/jpeg', 'image/png', 'image/webp']
const MAX_MB = 10

interface Props {
  previewUrl: string | null
  fileName: string | null
  disabled?: boolean
  onSelect: (file: File) => void
  onClear: () => void
  onError: (message: string) => void
}

export function ImageDropzone({ previewUrl, fileName, disabled, onSelect, onClear, onError }: Props) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)

  // Checked here for instant feedback; the backend checks again.
  function accept(file: File | undefined) {
    if (!file) return
    if (!ACCEPTED_TYPES.includes(file.type)) return onError('Use a JPEG, PNG or WebP image.')
    if (file.size > MAX_MB * 1024 * 1024) return onError(`Image must be under ${MAX_MB} MB.`)
    onSelect(file)
  }

  function handleDrop(event: DragEvent) {
    event.preventDefault() // otherwise the browser opens the file
    setDragging(false)
    if (!disabled) accept(event.dataTransfer.files[0])
  }

  const fileInput = (
    <input
      ref={inputRef}
      type="file"
      accept={ACCEPTED_TYPES.join(',')}
      className="hidden"
      onChange={(e) => {
        accept(e.target.files?.[0])
        e.target.value = '' // allows choosing the same file again
      }}
    />
  )

  if (previewUrl) {
    return (
      <div className="rounded-md border border-zinc-300">
        <img src={previewUrl} alt="Selected image" className="max-h-72 w-full bg-zinc-100 object-contain" />
        <div className="flex items-center justify-between gap-3 border-t border-zinc-300 px-3 py-2 text-sm">
          <span className="truncate text-zinc-600">{fileName}</span>
          <div className="flex shrink-0 gap-3">
            <button type="button" disabled={disabled} onClick={() => inputRef.current?.click()} className="underline disabled:opacity-50">
              Change
            </button>
            <button type="button" disabled={disabled} onClick={onClear} className="underline disabled:opacity-50">
              Remove
            </button>
          </div>
        </div>
        {fileInput}
      </div>
    )
  }

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault()
        if (!disabled) setDragging(true)
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
      className={`flex h-48 flex-col items-center justify-center gap-1 rounded-md border border-dashed text-sm ${
        dragging ? 'border-zinc-900 bg-zinc-100' : 'border-zinc-400'
      }`}
    >
      <p>
        Drop an image here or{' '}
        <button type="button" disabled={disabled} onClick={() => inputRef.current?.click()} className="underline">
          choose a file
        </button>
      </p>
      <p className="text-zinc-500">JPEG, PNG or WebP, up to {MAX_MB} MB</p>
      {fileInput}
    </div>
  )
}
