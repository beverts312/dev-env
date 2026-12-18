import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { tableKey, useServerEvents } from '@/hooks/queries'

class FakeSource {
  static last: FakeSource
  onopen: (() => void) | null = null
  onmessage: ((e: { data: string }) => void) | null = null
  closed = false
  url: string
  constructor(url: string) {
    this.url = url
    FakeSource.last = this
  }
  close() {
    this.closed = true
  }
}

function Mount() {
  useServerEvents()
  return null
}

function setup() {
  vi.stubGlobal('EventSource', FakeSource)
  const client = new QueryClient()
  const invalidate = vi.spyOn(client, 'invalidateQueries')
  const view = render(
    <QueryClientProvider client={client}>
      <Mount />
    </QueryClientProvider>,
  )
  return { invalidate, view }
}

describe('useServerEvents', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('rereads the table an event names', () => {
    const { invalidate } = setup()
    expect(FakeSource.last.url).toBe('/api/events')
    FakeSource.last.onmessage?.({ data: JSON.stringify({ table: 'review' }) })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: tableKey('review') })
  })

  it('ignores what it does not understand', () => {
    const { invalidate } = setup()
    FakeSource.last.onmessage?.({ data: 'nope' })
    expect(invalidate).not.toHaveBeenCalled()
  })

  it('rereads every PR table when it reconnects, not when it first connects', () => {
    const { invalidate } = setup()
    FakeSource.last.onopen?.()
    expect(invalidate).not.toHaveBeenCalled()
    FakeSource.last.onopen?.()
    expect(invalidate).toHaveBeenCalledTimes(3)
  })

  it('closes with the page', () => {
    const { view } = setup()
    const source = FakeSource.last
    view.unmount()
    expect(source.closed).toBe(true)
  })
})
