import type { ComponentProps, MouseEvent } from 'react'

import { useAction } from '@/hooks/queries'
import { api } from '@/lib/api'

// A link that opens in a cmux workspace's browser pane (in the main group) rather than this browser.
// A click with a modifier key, or a middle click, still goes to the browser.
export function ExtLink({ href, onClick, ...props }: ComponentProps<'a'>) {
  const open = useAction(api.openUrl)
  const click = (e: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(e)
    if (e.defaultPrevented || !href || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
    e.preventDefault()
    open.mutate([href])
  }
  return <a {...props} href={href} target="_blank" rel="noreferrer" onClick={click} />
}
