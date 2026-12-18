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

  it('opens workspaces of in-progress issues, and hides them with the toggle', async () => {
    const issue = (key: string, category: string, workspace: string) => ({
      key, category, workspace, mine: true, children: [], prs: [],
    })
    const calls = mockApi({
      'GET /shortcuts': { shortcuts: [], error: null },
      'GET /tables/workspaces': { rows: [{ dir: 'alpha' }, { dir: 'beta' }], error: null },
      'GET /tables/jira': { rows: [issue('ADC-1', 'indeterminate', 'alpha'), issue('ADC-2', 'new', 'beta')], error: null },
      'POST /workspaces/alpha/open': { message: 'opened' },
    })
    renderApp(<Shortcuts />, '/shortcuts')
    await userEvent.click(await screen.findByRole('button', { name: 'open in-progress alpha' }))
    await waitFor(() => expect(calls.some((c) => c.path === '/workspaces/alpha/open')).toBe(true))
    expect(screen.queryByRole('button', { name: 'open in-progress beta' })).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'hide in-progress workspaces' }))
    expect(screen.queryByRole('button', { name: 'open in-progress alpha' })).toBeNull()
  })

  it('does not repeat a pinned workspace among the in-progress ones', async () => {
    mockApi({
      'GET /shortcuts': { shortcuts: [], error: null },
      'GET /workspaces/pinned': { dirs: ['alpha'] },
      'GET /tables/workspaces': { rows: [{ dir: 'alpha' }, { dir: 'beta' }], error: null },
      'GET /tables/jira': {
        rows: ['alpha', 'beta'].map((w) => ({
          key: w, category: 'indeterminate', workspace: w, mine: true, children: [], prs: [],
        })),
        error: null,
      },
    })
    renderApp(<Shortcuts />, '/shortcuts')
    expect(await screen.findByRole('button', { name: 'open in-progress beta' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'open in-progress alpha' })).toBeNull()
    expect(screen.getByRole('button', { name: 'open alpha' })).toBeInTheDocument()
  })

  it('shows a workspace\'s short name in the dock when set', async () => {
    mockApi({
      'GET /shortcuts': { shortcuts: [], error: null },
      'GET /workspaces/pinned': { dirs: ['alpha'] },
      'GET /tables/workspaces': { rows: [{ dir: 'alpha', short_name: 'al' }], error: null },
      'GET /tables/jira': { rows: [], error: null },
    })
    renderApp(<Shortcuts />, '/shortcuts')
    const button = await screen.findByRole('button', { name: 'open alpha' })
    await waitFor(() => expect(button).toHaveTextContent('al'))
    expect(button).not.toHaveTextContent('alpha')
  })
})
