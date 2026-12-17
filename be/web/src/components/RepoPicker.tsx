import { useState, type ClipboardEvent, type KeyboardEvent } from 'react'
import { X } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { useRepos } from '@/hooks/queries'
import { cn } from '@/lib/utils'

// how many suggestions show at once
const SHOWN = 8

// owner/repo is checked out in a directory named after the repo
const dirOf = (repo: string) => repo.split('/').pop()!

// Repos as removable chips, added by typing: the work org's repos are suggested, and anything typed,
// such as another org's owner/repo, is taken as it is. Enter or a comma adds, Backspace removes the last.
export function RepoPicker({
  value,
  onChange,
  removed = [],
  autoFocus,
}: {
  value: string[]
  onChange: (repos: string[]) => void
  // checkout names that will be deleted on save, shown struck out
  removed?: string[]
  autoFocus?: boolean
}) {
  const { data, isPending } = useRepos()
  const [text, setText] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(-1)

  const taken = new Set(value.map(dirOf))
  const query = text.trim().toLowerCase()
  const suggestions = (data?.repos ?? [])
    .filter((r) => !taken.has(r) && r.toLowerCase().includes(query))
    .sort((a, b) => Number(b.toLowerCase().startsWith(query)) - Number(a.toLowerCase().startsWith(query)))
    .slice(0, SHOWN)
  const showing = open && suggestions.length > 0

  const add = (entries: string[]) => {
    const next = [...value]
    for (const entry of entries.map((e) => e.trim()).filter(Boolean)) {
      if (!next.some((r) => dirOf(r) === dirOf(entry))) next.push(entry)
    }
    onChange(next)
    setText('')
    setActive(-1)
  }

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      if (!suggestions.length) return
      e.preventDefault()
      setOpen(true)
      const step = e.key === 'ArrowDown' ? 1 : -1
      setActive((i) => (i + step + suggestions.length) % suggestions.length)
    } else if (e.key === 'Enter' || e.key === ',') {
      // an empty Enter still submits the form
      if (!text.trim()) return e.key === ',' ? e.preventDefault() : undefined
      e.preventDefault()
      add([showing && active >= 0 ? suggestions[active] : text])
    } else if (e.key === 'Backspace' && !text && value.length) {
      onChange(value.slice(0, -1))
    } else if (e.key === 'Escape' && showing) {
      // closes the list, not the dialog
      e.stopPropagation()
      setOpen(false)
    }
  }

  const onPaste = (e: ClipboardEvent<HTMLInputElement>) => {
    const pasted = e.clipboardData.getData('text')
    if (!pasted.includes(',')) return
    e.preventDefault()
    add(pasted.split(','))
  }

  return (
    <div className="relative">
      <div
        className={cn(
          'flex min-h-9 flex-wrap items-center gap-1.5 rounded-lg border border-input px-2 py-1.5',
          'focus-within:border-ring focus-within:ring-[3px] focus-within:ring-ring/50',
        )}
      >
        {value.map((repo) => (
          <Badge key={repo} variant="secondary" className="h-6 gap-1 pr-1 font-mono">
            {repo}
            <button
              type="button"
              aria-label={`remove ${repo}`}
              className="rounded-full p-0.5 hover:bg-foreground/10"
              onClick={() => onChange(value.filter((r) => r !== repo))}
            >
              <X />
            </button>
          </Badge>
        ))}
        {removed.map((repo) => (
          <Badge key={repo} variant="destructive" className="h-6 font-mono line-through">
            {repo}
          </Badge>
        ))}
        <input
          value={text}
          autoFocus={autoFocus}
          onChange={(e) => {
            setText(e.target.value)
            setOpen(true)
            setActive(-1)
          }}
          // a click opens the list, but focusing it by itself, as a dialog does on opening, doesn't
          onClick={() => setOpen(true)}
          onBlur={() => setOpen(false)}
          onKeyDown={onKeyDown}
          onPaste={onPaste}
          placeholder={value.length ? '' : 'add a repo'}
          aria-label="add a repo"
          role="combobox"
          aria-expanded={showing}
          aria-autocomplete="list"
          className="min-w-24 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground"
        />
      </div>

      {showing && (
        <ul
          role="listbox"
          className="absolute z-50 mt-1 max-h-60 w-full overflow-auto rounded-lg border bg-popover p-1 text-sm text-popover-foreground shadow-md"
        >
          {suggestions.map((repo, i) => (
            <li
              key={repo}
              role="option"
              aria-selected={i === active}
              // mousedown, as the input's blur would close the list before a click lands
              onMouseDown={(e) => {
                e.preventDefault()
                add([repo])
              }}
              onMouseEnter={() => setActive(i)}
              className={cn('cursor-pointer rounded-md px-2 py-1 font-mono', i === active && 'bg-accent text-accent-foreground')}
            >
              {repo}
            </li>
          ))}
        </ul>
      )}

      {data?.error ? (
        <p className="mt-1 text-xs text-muted-foreground">no suggestions: {data.error}</p>
      ) : (
        isPending && <p className="mt-1 text-xs text-muted-foreground">loading repos…</p>
      )}
    </div>
  )
}
