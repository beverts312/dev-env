import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { Shortcuts } from '@/pages/Shortcuts'
import { mockApi, renderApp } from '@/test/render'

describe('Shortcuts', () => {
  it('lists the shortcuts and runs one when clicked', async () => {
    const calls = mockApi({
      'GET /shortcuts': {
        shortcuts: [
          { name: 'docs', kind: 'url', value: 'https://example.com' },
          { name: 'logs', kind: 'command', value: 'tail -f app.log' },
        ],
        error: null,
      },
      'POST /shortcuts/logs/run': { message: 'logs: opened in general' },
    })
    renderApp(<Shortcuts />, '/shortcuts')
    expect(await screen.findByRole('button', { name: 'docs' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'logs' }))
    await waitFor(() => expect(calls.some((c) => c.path === '/shortcuts/logs/run')).toBe(true))
  })

  it('explains how to add one when there are none', async () => {
    mockApi({ 'GET /shortcuts': { shortcuts: [], error: null } })
    renderApp(<Shortcuts />, '/shortcuts')
    expect(await screen.findByText(/no shortcuts yet/)).toBeInTheDocument()
  })

  it('has the top bar\'s notes, obsidian and configs buttons', async () => {
    const calls = mockApi({
      'GET /shortcuts': { shortcuts: [], error: null },
      'POST /notes/vscode': { message: 'opened notes' },
      'POST /obsidian/open': { message: 'opened obsidian' },
      'POST /configs/vscode': { message: 'opened configs' },
    })
    renderApp(<Shortcuts />, '/shortcuts')
    for (const [name, path] of [
      ['notes', '/notes/vscode'],
      ['obsidian', '/obsidian/open'],
      ['configs', '/configs/vscode'],
    ]) {
      await userEvent.click(await screen.findByRole('button', { name }))
      await waitFor(() => expect(calls.some((c) => c.path === path)).toBe(true))
    }
    expect(screen.getByRole('button', { name: 'new claude session' })).toBeInTheDocument()
  })
})
