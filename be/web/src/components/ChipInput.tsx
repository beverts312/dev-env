import { useState, type ClipboardEvent, type KeyboardEvent } from 'react'
import { X } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'

// text as a chip, or null when it isn't a valid entry
export type Normalize = (text: string) => string | null

export const normalizeLink: Normalize = (text) => {
  try {
    return ['http:', 'https:'].includes(new URL(text).protocol) ? text : null
  } catch {
    return null
  }
}

const KEY = /^[A-Za-z][A-Za-z0-9_]*-\d+$/
export const normalizeIssueKey: Normalize = (text) => (KEY.test(text) ? text.toUpperCase() : null)

// Entries as removable chips, added by typing or pasting: Enter, a comma, a space or leaving the field adds,
// Backspace removes the last. Text that normalize rejects stays in the field, marked as wrong.
export function ChipInput({
  value,
  onChange,
  normalize,
  label,
  autoFocus,
}: {
  value: string[]
  onChange: (entries: string[]) => void
  normalize: Normalize
  // names the field, as in "add a link"
  label: string
  autoFocus?: boolean
}) {
  const [text, setText] = useState('')
  const [invalid, setInvalid] = useState(false)

  // adds each valid entry not already there; whatever isn't valid is kept in the field
  const add = (entries: string[]) => {
    const wanted = entries.map((e) => e.trim()).filter(Boolean)
    const bad = wanted.filter((e) => normalize(e) === null)
    const good = wanted.map(normalize).filter((e): e is string => e !== null)
    onChange([...value, ...good.filter((e, i) => !value.includes(e) && good.indexOf(e) === i)])
    setText(bad.join(' '))
    setInvalid(bad.length > 0)
  }

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' || e.key === ',' || e.key === ' ') {
      // an empty Enter still submits the form
      if (!text.trim()) return e.key === 'Enter' ? undefined : e.preventDefault()
      e.preventDefault()
      add([text])
    } else if (e.key === 'Backspace' && !text && value.length) {
      onChange(value.slice(0, -1))
    }
  }

  const onPaste = (e: ClipboardEvent<HTMLInputElement>) => {
    const pasted = e.clipboardData.getData('text')
    if (!/[\s,]/.test(pasted.trim())) return
    e.preventDefault()
    add(pasted.split(/[\s,]+/))
  }

  return (
    <div
      className={cn(
        'flex min-h-9 flex-wrap items-center gap-1.5 rounded-lg border border-input px-2 py-1.5',
        'focus-within:border-ring focus-within:ring-[3px] focus-within:ring-ring/50',
        invalid && 'border-destructive',
      )}
    >
      {value.map((entry) => (
        <Badge key={entry} variant="secondary" className="h-6 max-w-full gap-1 pr-1">
          <span className="truncate" title={entry}>
            {entry}
          </span>
          <button
            type="button"
            aria-label={`remove ${entry}`}
            className="rounded-full p-0.5 hover:bg-foreground/10"
            onClick={() => onChange(value.filter((u) => u !== entry))}
          >
            <X />
          </button>
        </Badge>
      ))}
      <input
        value={text}
        autoFocus={autoFocus}
        onChange={(e) => {
          setText(e.target.value)
          setInvalid(false)
        }}
        onBlur={() => text.trim() && add([text])}
        onKeyDown={onKeyDown}
        onPaste={onPaste}
        placeholder={value.length ? '' : label}
        aria-label={label}
        aria-invalid={invalid}
        className="min-w-24 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground"
      />
    </div>
  )
}
