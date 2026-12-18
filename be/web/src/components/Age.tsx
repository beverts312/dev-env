import { useEffect, useState } from 'react'

// "just now", "3m ago", "2h ago", "5d ago" for seconds since the epoch
export function ago(at: number, now = Date.now() / 1000): string {
  const s = Math.max(0, now - at)
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)}m ago`
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`
  return `${Math.floor(s / 86400)}d ago`
}

// How old kept data is, redrawn as it ages; the exact time shows on hover. Nothing without a time.
export function Age({ at, className }: { at?: number | null; className?: string }) {
  const [, tick] = useState(0)
  useEffect(() => {
    const id = setInterval(() => tick((n) => n + 1), 30_000)
    return () => clearInterval(id)
  }, [])
  if (!at) return null
  return (
    <span className={className ?? 'text-xs text-muted-foreground'} title={new Date(at * 1000).toLocaleString()}>
      updated {ago(at)}
    </span>
  )
}
