import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import type { Pr, Workspace } from '@/lib/api'
import { Mini } from '@/pages/Mini'
import { mockApi, renderApp } from '@/test/render'

const pr = (fields: Partial<Pr>): Pr => ({
  number: 1,
  repo: 'api',
  title: 'Fix login',
  checks: 'pass',
  approvals: 0,
  draft: false,
  author: 'sam',
  approved: false,
  auto_merge: false,
  url: 'https://github.com/org/api/pull/1',
  renovate: false,
  ...fields,
})

const table = (table: string, rows: unknown[] | null) => ({ table, rows, error: null })

const WORKSPACE: Workspace = { dir: '/ws/proj', name: 'proj', description: 'the project', repos: ['api'], extra_dirs: [] }

describe('Mini', () => {
  it('lists direct and team review requests, hiding Renovate, and starts a review', async () => {
    const calls = mockApi({
      'GET /tables/review': table('review', null),
      'GET /tables/review?refresh=true': table('review', [pr({ title: 'Fix login' }), pr({ number: 2, title: 'bump deps', renovate: true })]),
      'GET /tables/team': table('team', null),
      'GET /tables/team?refresh=true': table('team', [pr({ number: 3, repo: 'web', title: 'New header' })]),
      'GET /meta': { agent: 'claude', agents: ['claude'], config_path: '', pages: [] },
      'POST /prs/review': { message: 'review started' },
    })
    renderApp(<Mini />, '/mini')
    expect(await screen.findByText('Fix login')).toBeInTheDocument()
    expect(await screen.findByText('New header')).toBeInTheDocument()
    expect(screen.queryByText('bump deps')).not.toBeInTheDocument()

    await userEvent.setup().click(screen.getAllByRole('button', { name: 'review' })[0])
    await waitFor(() =>
      expect(calls.find((c) => c.path === '/prs/review')?.body).toEqual({ repo: 'api', number: 1, agent: 'claude' }),
    )
  })

  it("shows my PRs with their actions on the My PRs tab", async () => {
    mockApi({
      'GET /tables/mine': table('mine', null),
      'GET /tables/mine?refresh=true': table('mine', [pr({ title: 'My change', actions: ['ready'] })]),
    })
    renderApp(<Mini />, '/mini?tab=mine')
    expect(await screen.findByText('My change')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'ready' })).toBeInTheDocument()
  })

  it("shows the first workspace's sessions beside the list and resumes one", async () => {
    const calls = mockApi({
      'GET /tables/workspaces': table('workspaces', [WORKSPACE]),
      'GET /workspaces/proj/sessions': {
        sessions: [{ id: 'a1', title: 'Debug it', last_prompt: '', cwd: '/ws/proj', subdir: '', updated: '2026-10-28T12:00:00+00:00', size: 1 }],
      },
      'POST /workspaces/proj/sessions/a1/resume': { message: 'resumed' },
    })
    renderApp(<Mini />, '/mini?tab=workspaces')
    await userEvent.setup().click(await screen.findByRole('button', { name: 'resume Debug it' }))
    await waitFor(() => expect(calls.some((c) => c.path === '/workspaces/proj/sessions/a1/resume')).toBe(true))
  })
})

describe('Mini day tab', () => {
  it('shows the calendar and usage, with the top bar buttons in the nav on every tab', async () => {
    mockApi({
      'GET /claude-usage': {
        limits: [{ label: 'Current session', percent: 9, resets: '9:39pm' }],
        plan_note: '', details: '', raw: '', error: null, fetched_at: 1,
      },
      'GET /cursor-usage': { plan: 'Team', limits: [], on_demand: null, message: '', error: null, fetched_at: 1 },
      'POST /notes/vscode': { message: 'opened notes' },
    })
    renderApp(<Mini />, '/mini?tab=day')
    expect(await screen.findByRole('progressbar', { name: 'Current session' })).toHaveAttribute('aria-valuenow', '9')
    expect(screen.getByRole('region', { name: 'calendar' })).toBeInTheDocument()
  })

  it('has top bar buttons in the nav that call the server', async () => {
    const calls = mockApi({
      'GET /tables/review': table('review', null),
      'GET /tables/review?refresh=true': table('review', []),
      'POST /notes/vscode': { message: 'opened notes' },
    })
    renderApp(<Mini />, '/mini')
    await userEvent.setup().click(screen.getByRole('button', { name: 'notes' }))
    await waitFor(() => expect(calls.some((c) => c.path === '/notes/vscode')).toBe(true))
  })
})

describe('Mini author filter', () => {
  it('shows only the picked authors in both review columns', async () => {
    mockApi({
      'GET /tables/review': table('review', null),
      'GET /tables/review?refresh=true': table('review', [pr({ title: 'From sam', author: 'sam' }), pr({ number: 2, title: 'From kim', author: 'kim' })]),
      'GET /tables/team': table('team', null),
      'GET /tables/team?refresh=true': table('team', [pr({ number: 3, title: 'Team kim', author: 'kim' }), pr({ number: 4, title: 'Team sam', author: 'sam' })]),
      'GET /meta': { agent: 'claude', agents: ['claude'], config_path: '', pages: [] },
    })
    localStorage.removeItem('be.mini.authors')
    renderApp(<Mini />, '/mini')
    const user = userEvent.setup()
    await screen.findByText('From kim')
    await user.click(screen.getByRole('button', { name: /author/ }))
    await user.click(await screen.findByRole('menuitemcheckbox', { name: /kim/ }))
    await waitFor(() => expect(screen.queryByText('From sam')).not.toBeInTheDocument())
    expect(screen.queryByText('Team sam')).not.toBeInTheDocument()
    expect(screen.getByText('From kim')).toBeInTheDocument()
    expect(screen.getByText('Team kim')).toBeInTheDocument()
    localStorage.removeItem('be.mini.authors')
  })
})

describe('Mini draft filter', () => {
  it('filters the reviews and my PRs tabs by draft', async () => {
    localStorage.removeItem('be.mini.draft.reviews')
    localStorage.removeItem('be.mini.draft.mine')
    mockApi({
      'GET /tables/review': table('review', null),
      'GET /tables/review?refresh=true': table('review', [pr({ title: 'Ready one' }), pr({ number: 2, title: 'Draft one', draft: true })]),
      'GET /tables/team': table('team', null),
      'GET /tables/team?refresh=true': table('team', []),
      'GET /tables/mine': table('mine', null),
      'GET /tables/mine?refresh=true': table('mine', [pr({ title: 'Mine ready' }), pr({ number: 5, title: 'Mine draft', draft: true })]),
      'GET /meta': { agent: 'claude', agents: ['claude'], config_path: '', pages: [] },
    })
    const user = userEvent.setup()
    const { unmount } = renderApp(<Mini />, '/mini')
    await screen.findByText('Draft one')
    await user.click(screen.getByRole('button', { name: 'not draft' }))
    expect(screen.queryByText('Draft one')).not.toBeInTheDocument()
    expect(screen.getByText('Ready one')).toBeInTheDocument()
    unmount()

    renderApp(<Mini />, '/mini?tab=mine')
    await screen.findByText('Mine draft')
    await user.click(screen.getByRole('button', { name: 'draft' }))
    expect(screen.queryByText('Mine ready')).not.toBeInTheDocument()
    expect(screen.getByText('Mine draft')).toBeInTheDocument()
    localStorage.removeItem('be.mini.draft.reviews')
    localStorage.removeItem('be.mini.draft.mine')
  })
})

describe('Mini links', () => {
  it('opens a PR link in cmux, but leaves a ctrl-click to the browser', async () => {
    const calls = mockApi({
      'GET /tables/review': table('review', null),
      'GET /tables/review?refresh=true': table('review', [pr({ title: 'Fix login' })]),
      'GET /tables/team': table('team', null),
      'GET /tables/team?refresh=true': table('team', []),
      'GET /meta': { agent: 'claude', agents: ['claude'], config_path: '', pages: [] },
      'POST /open-url': { message: 'opened link-github.com/org/api/pull/1 in cmux' },
    })
    localStorage.removeItem('be.mini.draft.reviews')
    renderApp(<Mini />, '/mini')
    const user = userEvent.setup()
    const link = await screen.findByRole('link', { name: /api#1/ })
    await user.keyboard('{Control>}')
    await user.click(link)
    await user.keyboard('{/Control}')
    expect(calls.some((c) => c.path === '/open-url')).toBe(false)
    await user.click(link)
    await waitFor(() =>
      expect(calls.find((c) => c.path === '/open-url')?.body).toEqual({ url: 'https://github.com/org/api/pull/1', tab: false }),
    )
  })
})
