import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, Routes } from 'react-router'
import { describe, expect, it } from 'vitest'

import type { PersonField } from '@/lib/api'
import { People } from '@/pages/People'
import { Person } from '@/pages/Person'
import { mockApi, renderApp } from '@/test/render'

const FIELDS: PersonField[] = [
  { name: 'name', required: true, choices: [], description: 'Display name.' },
  { name: 'role', required: true, choices: ['dev', 'lead'], description: '' },
  { name: 'title', required: false, choices: [], description: 'Job title.' },
]

const PAT = { key: 'pat_lee', name: 'Pat Lee', role: 'dev', title: null }

const pages = (
  <Routes>
    <Route path="/people" element={<People />} />
    <Route path="/people/:key" element={<Person />} />
  </Routes>
)

describe('People', () => {
  it('lists the people, each linking to their page', async () => {
    mockApi({ 'GET /people': { rows: [PAT], error: null, dir: '/notes/people', fields: FIELDS } })
    renderApp(pages, '/people')
    const link = await screen.findByRole('link', { name: 'Pat Lee' })
    expect(link).toHaveAttribute('href', '/people/pat_lee')
    expect(screen.getByText('dev')).toBeInTheDocument()
  })

  it('shows why the people could not be read', async () => {
    mockApi({ 'GET /people': { rows: null, error: 'details.yml not found', dir: '', fields: [] } })
    renderApp(pages, '/people')
    expect(await screen.findByText('people: details.yml not found')).toBeInTheDocument()
  })

  it('saves only the changed fields of a person', async () => {
    const calls = mockApi({
      'GET /people/pat_lee': { person: PAT, fields: FIELDS },
      'PUT /people/pat_lee': { message: 'saved Pat Lee', person: { ...PAT, title: 'Engineer' } },
    })
    renderApp(pages, '/people/pat_lee')
    const title = await screen.findByLabelText('title')
    const save = screen.getByRole('button', { name: 'save' })
    expect(save).toBeDisabled()
    await userEvent.type(title, 'Engineer')
    await userEvent.click(save)
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ fields: { title: 'Engineer' } })
  })
})
