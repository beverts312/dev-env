import { describe, expect, it } from 'vitest'

import { ago } from '@/components/Age'

describe('ago', () => {
  it('says how old data is', () => {
    expect(ago(1000, 1010)).toBe('just now')
    expect(ago(1000, 1000 + 3 * 60)).toBe('3m ago')
    expect(ago(1000, 1000 + 2 * 3600)).toBe('2h ago')
    expect(ago(1000, 1000 + 5 * 86400)).toBe('5d ago')
  })
})
