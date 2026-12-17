import { useState } from 'react'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { ChipInput, normalizeIssueKey, normalizeLink } from '@/components/ChipInput'

function Harness({ initial = [] as string[] }) {
  const [urls, setUrls] = useState(initial)
  return (
    <>
      <ChipInput value={urls} onChange={setUrls} normalize={normalizeLink} label="add a link" />
      <output>{urls.join('|')}</output>
    </>
  )
}

describe('ChipInput', () => {
  it('adds a link on Enter, a comma or a space, skipping duplicates', async () => {
    render(<Harness initial={['https://a.test']} />)
    const input = screen.getByLabelText('add a link')
    await userEvent.type(input, 'https://b.test{Enter}https://c.test,https://a.test ')
    expect(screen.getByRole('status')).toHaveTextContent('https://a.test|https://b.test|https://c.test')
  })

  it('keeps text that is not a web link in the field, marked invalid', async () => {
    render(<Harness />)
    const input = screen.getByLabelText('add a link')
    await userEvent.type(input, 'ftp://x{Enter}')
    expect(screen.getByRole('status')).toHaveTextContent('')
    expect(input).toHaveValue('ftp://x')
    expect(input).toHaveAttribute('aria-invalid', 'true')
  })

  it('splits a paste, removes a chip, and Backspace removes the last', async () => {
    render(<Harness />)
    const input = screen.getByLabelText('add a link')
    await userEvent.click(input)
    await userEvent.paste('https://a.test, https://b.test\nhttps://c.test')
    expect(screen.getByRole('status')).toHaveTextContent('https://a.test|https://b.test|https://c.test')
    await userEvent.click(screen.getByLabelText('remove https://a.test'))
    await userEvent.type(input, '{Backspace}')
    expect(screen.getByRole('status')).toHaveTextContent('https://b.test')
  })

  it('adds what is typed when the field is left', async () => {
    render(<Harness />)
    await userEvent.type(screen.getByLabelText('add a link'), 'https://a.test')
    await userEvent.tab()
    expect(screen.getByRole('status')).toHaveTextContent('https://a.test')
  })
})

describe('ChipInput for issue keys', () => {
  it('upper-cases keys and rejects anything else', async () => {
    function Keys() {
      const [keys, setKeys] = useState<string[]>([])
      return (
        <>
          <ChipInput value={keys} onChange={setKeys} normalize={normalizeIssueKey} label="add an issue" />
          <output>{keys.join('|')}</output>
        </>
      )
    }
    render(<Keys />)
    const input = screen.getByLabelText('add an issue')
    await userEvent.type(input, 'acme-12 ACME-12 nope{Enter}')
    expect(screen.getByRole('status')).toHaveTextContent('ACME-12')
    expect(input).toHaveValue('nope')
  })
})
