import { screen } from '@testing-library/react'
import { Route, Routes } from 'react-router'
import { describe, expect, it } from 'vitest'

import { WorkspacePage } from '@/pages/WorkspacePage'
import type { Issue, Workspace } from '@/lib/api'
import { mockApi, renderApp } from '@/test/render'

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

const WORKSPACE: Workspace = {
  dir: 'login',
  name: 'login',
  description: 'fix the login',
  repos: ['api'],
  extra_dirs: ['/notes'],
  primary_issue: 'ACME-1',
  issues: ['ACME-9'],
}

const show = () =>
  renderApp(
    <Routes>
      <Route path="/workspaces/:name" element={<WorkspacePage />} />
    </Routes>,
    '/workspaces/login',
  )

describe('WorkspacePage', () => {
  it('shows the workspace details and its linked issues', async () => {
    mockApi({
      'GET /workspaces/login/jira': {
        workspace: WORKSPACE,
        rows: [issue('ACME-1', { children: [issue('ACME-2')] }), issue('ACME-9')],
        error: null,
        pr_error: null,
        projects: [],
        statuses: [],
      },
      'GET /tables/workspaces': { table: 'workspaces', rows: [WORKSPACE], error: null },
      'GET /workspaces/agents': { agents: {} },
      'GET /workspaces/git': { git: {} },
    })
    show()
    expect(await screen.findByText('fix the login')).toBeInTheDocument()
    expect(screen.getByText('ACME-9', { selector: 'span' })).toBeInTheDocument()
    expect(screen.getByText('summary ACME-2')).toBeInTheDocument()
    expect(screen.getByText('summary ACME-9')).toBeInTheDocument()
  })

  it('says why the issues could not be read', async () => {
    mockApi({
      'GET /workspaces/login/jira': { workspace: WORKSPACE, rows: null, error: 'HTTP 401 from x', pr_error: null },
      'GET /tables/workspaces': { table: 'workspaces', rows: [WORKSPACE], error: null },
      'GET /workspaces/agents': { agents: {} },
      'GET /workspaces/git': { git: {} },
    })
    show()
    expect((await screen.findAllByText('jira: HTTP 401 from x')).length).toBeGreaterThan(0)
  })
})
