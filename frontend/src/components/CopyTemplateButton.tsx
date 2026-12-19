import { useState } from 'react'
import { secondaryButton } from '../lib/ui'
import { CheckIcon } from './icons'

/** Copies a prompt template for pasting into another AI. */
export function CopyTemplateButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false)
  const [failed, setFailed] = useState(false)

  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setFailed(false)
      setTimeout(() => setCopied(false), 2500)
    } catch {
      // Clipboard access needs https or localhost; on a phone over the network, show the text instead.
      setFailed(true)
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <button type="button" onClick={copy} className={`${secondaryButton} h-10 self-start pointer-coarse:h-11`}>
        {copied && <CheckIcon size={16} />}
        {copied ? 'Copied' : 'Copy prompt template'}
      </button>
      {failed && (
        <>
          <p className="text-[13px] text-muted">Copying isn't allowed here. Select the text below and copy it:</p>
          <textarea
            readOnly
            value={text}
            onFocus={(e) => e.currentTarget.select()}
            className="min-h-40 w-full rounded-field border border-line-strong bg-paper-2 px-3 py-2 text-[13px] leading-[1.45]"
          />
        </>
      )}
    </div>
  )
}
