import { screen, within } from '@testing-library/react'
import { Route, Routes } from 'react-router'
import { describe, expect, it } from 'vitest'

import { Feature } from '@/pages/Feature'
import type { Issue, Pr } from '@/lib/api'
import { mockApi, renderApp } from '@/test/render'

const pr = (number: number, over: Partial<Pr> = {}): Pr => ({
  number,
  repo: 'acme/api',
  title: `PR ${number}`,
  checks: 'pass',
  approvals: 1,
  draft: false,
  author: 'dev',
  approved: false,
  auto_merge: false,
  url: `https://github.com/acme/api/pull/${number}`,
  renovate: false,
  ...over,
})

const issue = (key: string, over: Partial<Issue> = {}): Issue => ({
  key,
  type: 'Story',
  summary: `summary ${key}`,
  status: 'In Progress',
  category: 'indeterminate',
  assignee: 'Me',
  parent: '',
  parent_type: '',
  parent_summary: '',
  mine: true,
  url: `https://x.atlassian.net/browse/${key}`,
  project: 'ACME',
  workspace: '',
  parent_offer: false,
  prs: [],
  children: [],
  ...over,
})

// a PR naming two of the feature's issues is listed once
const FEATURE = issue('ACME-1', {
  type: 'Feature',
  prs: [pr(3)],
  children: [
    issue('ACME-2', { prs: [pr(7)], children: [issue('ACME-4', { prs: [pr(7)] })] }),
    issue('ACME-5', { status: 'Done', category: 'done' }),
  ],
})

const show = () =>
  renderApp(
    <Routes>
      <Route path="/jira/:key" element={<Feature />} />
    </Routes>,
    '/jira/ACME-1',
  )

describe('Feature', () => {
  it('shows the tree and every open PR under it once', async () => {
    mockApi({
      'GET /jira/features/ACME-1': { key: 'ACME-1', rows: [FEATURE], error: null, projects: [], statuses: [] },
      'GET /tables/workspaces': { table: 'workspaces', rows: [], error: null },
    })
    show()
    expect(await screen.findByRole('heading', { name: 'summary ACME-1' })).toBeInTheDocument()
    expect(screen.getByText('summary ACME-4')).toBeInTheDocument()
    expect(screen.getByText('summary ACME-5')).toBeInTheDocument()
    const table = screen.getByRole('table')
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows.map((r) => within(r).getByRole('link').textContent)).toEqual(['#3', '#7'])
    expect(within(rows[1]).getByText('ACME-2, ACME-4')).toBeInTheDocument()
  })

  it('says why the feature could not be read', async () => {
    mockApi({
      'GET /jira/features/ACME-1': { key: 'ACME-1', rows: null, error: 'HTTP 404 from x' },
      'GET /tables/workspaces': { table: 'workspaces', rows: [], error: null },
    })
    show()
    expect((await screen.findAllByText('jira: HTTP 404 from x')).length).toBeGreaterThan(0)
  })
})
