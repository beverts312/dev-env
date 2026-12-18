import type { ComponentProps, MouseEvent } from 'react'

import { useAction } from '@/hooks/queries'
import { api } from '@/lib/api'

// A link that opens in a cmux workspace's browser pane (in the main group) rather than this browser;
// with tab, as a new tab in that workspace's leftmost pane instead of a pane of its own.
// A click with a modifier key, or a middle click, still goes to the browser.
export function ExtLink({ href, onClick, tab = false, ...props }: ComponentProps<'a'> & { tab?: boolean }) {
  const open = useAction(api.openUrl)
  const click = (e: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(e)
    if (e.defaultPrevented || !href || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
    e.preventDefault()
    open.mutate([href, tab])
  }
  return <a {...props} href={href} target="_blank" rel="noreferrer" onClick={click} />
}
