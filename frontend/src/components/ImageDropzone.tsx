import { useRef, useState, type DragEvent } from 'react'
import { formatBytes } from '../lib/format'
import { secondaryButton } from '../lib/ui'
import { FieldError } from './FieldError'
import { UploadIcon } from './icons'

const ACCEPTED_TYPES = ['image/jpeg', 'image/png', 'image/webp']
const MAX_MB = 10

interface Props {
  file: File | null
  previewUrl: string | null
  /** Pixel size, once the preview has loaded. */
  dimensions: { width: number; height: number } | null
  disabled?: boolean
  onSelect: (file: File) => void
  onClear: () => void
}

export function ImageDropzone({ file, previewUrl, dimensions, disabled, onSelect, onClear }: Props) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [rejection, setRejection] = useState<string | null>(null)

  // Checked here for instant feedback; the backend checks again.
  function accept(picked: File | undefined) {
    if (!picked) return
    if (!ACCEPTED_TYPES.includes(picked.type)) return setRejection('Use a JPEG, PNG or WebP image.')
    if (picked.size > MAX_MB * 1024 * 1024) return setRejection(`Image must be under ${MAX_MB} MB.`)
    setRejection(null)
    onSelect(picked)
  }

  function handleDrop(event: DragEvent) {
    event.preventDefault() // otherwise the browser opens the file
    setDragging(false)
    if (!disabled) accept(event.dataTransfer.files[0])
  }

  const fileInput = (
    <input
      ref={inputRef}
      id="photo"
      type="file"
      accept={ACCEPTED_TYPES.join(',')}
      disabled={disabled}
      // Only reachable by keyboard while the dropzone is showing; then the Change button takes over.
      tabIndex={previewUrl ? -1 : undefined}
      className="peer sr-only"
      onChange={(e) => {
        accept(e.target.files?.[0])
        e.target.value = '' // allows choosing the same file again
      }}
    />
  )

  if (previewUrl && file) {
    return (
      <div className="flex flex-col gap-2">
        <span className="text-sm font-semibold">Photo</span>
        {fileInput}
        <div className="overflow-hidden rounded-box border border-line">
          <div className="flex h-[220px] items-center justify-center bg-sunken lg:h-[240px]">
            <img src={previewUrl} alt="Selected photo" className="h-full w-auto max-w-full object-contain" />
          </div>
          <div className="flex items-center justify-between gap-3 border-t border-line px-3 py-2.5">
            <span className="flex min-w-0 flex-col gap-0.5">
              <span className="truncate text-sm font-medium" title={file.name}>
                {file.name}
              </span>
              <span className="truncate text-[13px] text-muted tabular-nums">
                {dimensions && `${dimensions.width} × ${dimensions.height} · `}
                {formatBytes(file.size)}
              </span>
            </span>
            <span className="flex shrink-0 gap-2">
              <button
                type="button"
                disabled={disabled}
                onClick={() => inputRef.current?.click()}
                className={`${secondaryButton} h-10 pointer-coarse:h-11`}
              >
                Change
              </button>
              <button
                type="button"
                disabled={disabled}
                onClick={() => {
                  setRejection(null)
                  onClear()
                }}
                className={`${secondaryButton} h-10 pointer-coarse:h-11`}
              >
                Remove
              </button>
            </span>
          </div>
        </div>
        {rejection && <FieldError>{rejection}</FieldError>}
      </div>
    )
  }

  let box = 'border-dashed border-line-strong bg-paper-2'
  if (dragging) box = 'border-solid border-ink bg-paper'
  else if (rejection) box = 'border-dashed border-danger-button-line bg-paper-2'

  return (
    <div className="flex flex-col gap-2">
      <span className="text-sm font-semibold">Photo</span>
      {fileInput}
      <label
        htmlFor="photo"
        onDragOver={(e) => {
          e.preventDefault()
          if (!disabled) setDragging(true)
        }}
        onDragLeave={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false)
        }}
        onDrop={handleDrop}
        className={`flex h-44 flex-col items-center justify-center gap-2.5 rounded-box border-[1.5px] px-4 text-center peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-ink lg:h-[220px] ${box} ${
          disabled ? 'cursor-not-allowed opacity-45' : 'cursor-pointer'
        }`}
      >
        <span
          className={`flex size-11 items-center justify-center rounded-full ${
            dragging ? 'bg-ink text-white' : 'border border-line bg-surface text-ink'
          }`}
        >
          <UploadIcon size={20} />
        </span>
        {dragging ? (
          <span className="text-base font-semibold">Drop to use this photo</span>
        ) : (
          <>
            <span className="text-base font-semibold pointer-fine:hidden">Tap to choose a photo</span>
            <span className="hidden text-[15px] font-semibold pointer-fine:inline">
              Drop a photo here or <span className="underline underline-offset-3">choose a file</span>
            </span>
            <span className="text-sm text-muted">JPEG, PNG or WebP · up to {MAX_MB} MB</span>
          </>
        )}
      </label>
      {rejection && <FieldError>{rejection}</FieldError>}
    </div>
  )
}
