import { useState } from 'react'
import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { RepoPicker } from '@/components/RepoPicker'
import { mockApi, renderApp } from '@/test/render'

function Harness({ initial = [] as string[] }) {
  const [repos, setRepos] = useState(initial)
  return (
    <>
      <RepoPicker value={repos} onChange={setRepos} />
      <output>{repos.join('|')}</output>
    </>
  )
}

const REPOS = { repos: ['api', 'app', 'web'], error: null }

describe('RepoPicker', () => {
  it('suggests the org repos that match and adds one as a chip', async () => {
    mockApi({ 'GET /repos': REPOS })
    renderApp(<Harness />)
    const input = screen.getByLabelText('add a repo')
    await userEvent.type(input, 'ap')
    expect(await screen.findByRole('option', { name: 'api' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'app' })).toBeInTheDocument()
    expect(screen.queryByRole('option', { name: 'web' })).not.toBeInTheDocument()
    await userEvent.keyboard('{ArrowDown}{ArrowDown}{Enter}')
    expect(screen.getByRole('status')).toHaveTextContent('app')
    expect(screen.getByLabelText('remove app')).toBeInTheDocument()
  })

  it('does not open the list just because it was focused, only on a click', async () => {
    mockApi({ 'GET /repos': REPOS })
    renderApp(<Harness />)
    const input = screen.getByLabelText('add a repo')
    input.focus()
    await screen.findByLabelText('add a repo')
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    await userEvent.click(input)
    expect(await screen.findByRole('listbox')).toBeInTheDocument()
  })

  it('takes typed text as it is, and ignores a repo already chosen', async () => {
    mockApi({ 'GET /repos': REPOS })
    renderApp(<Harness initial={['api']} />)
    const input = screen.getByLabelText('add a repo')
    await userEvent.type(input, 'other/api{Enter}')
    await userEvent.type(input, 'other/tool,')
    expect(screen.getByRole('status')).toHaveTextContent('api|other/tool')
  })

  it('removes a chip with its button and the last with Backspace', async () => {
    mockApi({ 'GET /repos': REPOS })
    renderApp(<Harness initial={['api', 'app', 'web']} />)
    await userEvent.click(screen.getByLabelText('remove app'))
    expect(screen.getByRole('status')).toHaveTextContent('api|web')
    await userEvent.type(screen.getByLabelText('add a repo'), '{Backspace}')
    expect(screen.getByRole('status')).toHaveTextContent('api')
  })

  it('still takes typed repos when the list could not be read', async () => {
    mockApi({ 'GET /repos': { repos: [], error: 'WORK_ORG is not set' } })
    renderApp(<Harness />)
    expect(await screen.findByText(/WORK_ORG is not set/)).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('add a repo'), 'acme/x{Enter}')
    expect(screen.getByRole('status')).toHaveTextContent('acme/x')
  })
})
