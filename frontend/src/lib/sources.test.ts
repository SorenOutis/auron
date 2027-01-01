import { describe, expect, it } from 'vitest'

import { safeExternalUrl } from './sources'

describe('safeExternalUrl', () => {
  it('allows http and https urls', () => {
    expect(safeExternalUrl('https://example.com/report')).toBe('https://example.com/report')
    expect(safeExternalUrl('http://example.com')).toBe('http://example.com')
  })

  it('rejects unsafe or malformed urls', () => {
    expect(safeExternalUrl('javascript:alert(1)')).toBeNull()
    expect(safeExternalUrl('data:text/html,<script>alert(1)</script>')).toBeNull()
    expect(safeExternalUrl('not-a-url')).toBeNull()
  })
})
