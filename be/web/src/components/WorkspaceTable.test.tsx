import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { WorkspaceTable } from '@/components/WorkspaceTable'
import { mockApi, renderApp } from '@/test/render'

const DATA = {
  rows: [{ dir: 'proj', name: 'proj', description: '', repos: ['api'], extra_dirs: [] }],
  error: null,
}

describe('WorkspaceTable', () => {
  it('deletes a workspace after confirming', async () => {
    const calls = mockApi({
      'GET /tables/workspaces': DATA,
      'DELETE /workspaces/proj': { message: 'deleted proj' },
    })
    renderApp(<WorkspaceTable />)
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'delete proj' }))
    expect(screen.getByText(/its clones of api with any unpushed work/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'delete' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE' && c.path === '/workspaces/proj')).toBe(true))
  })

  it('edits a workspace, saying what it clones and deletes', async () => {
    const calls = mockApi({
      'GET /tables/workspaces': DATA,
      'GET /repos': { repos: ['api', 'web'], error: null },
      'PUT /workspaces/proj': { message: 'saved proj; cloned web; removed api' },
    })
    renderApp(<WorkspaceTable />)
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'edit' }))
    await user.click(screen.getByRole('button', { name: 'remove api' }))
    await user.type(screen.getByLabelText('add a repo'), 'acme/web{Enter}')
    expect(screen.getByText('Clones acme/web into the workspace.')).toBeInTheDocument()
    expect(screen.getByText(/Deletes the clones of api/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'save' }))
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'PUT' && c.path === '/workspaces/proj')?.body).toEqual({
        repos: 'acme/web',
        extra_dirs: '',
        description: '',
      }),
    )
  })

  it('opens the sessions dialog', async () => {
    mockApi({ 'GET /tables/workspaces': DATA, 'GET /workspaces/proj/sessions': { sessions: [] } })
    renderApp(<WorkspaceTable />)
    await userEvent.setup().click(await screen.findByRole('button', { name: 'sessions' }))
    expect(await screen.findByText('no sessions')).toBeInTheDocument()
  })

  it('opens a workspace in VS Code', async () => {
    const calls = mockApi({ 'GET /tables/workspaces': DATA, 'POST /workspaces/proj/vscode': { message: 'opened proj in VS Code' } })
    renderApp(<WorkspaceTable />)
    await userEvent.setup().click(await screen.findByRole('button', { name: 'vscode' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/workspaces/proj/vscode')).toBe(true))
  })
})
