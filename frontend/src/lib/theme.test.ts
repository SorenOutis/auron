import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { applyTheme, getStoredTheme } from './theme'

describe('theme helpers', () => {
  beforeEach(() => {
    window.localStorage.clear()
    let meta = document.querySelector<HTMLMetaElement>('meta[name="color-scheme"]')
    if (!meta) {
      meta = document.createElement('meta')
      meta.name = 'color-scheme'
      document.head.appendChild(meta)
    }
    meta.content = 'light dark'
  })

  afterEach(() => {
    window.localStorage.clear()
  })

  it('defaults to system when nothing is stored', () => {
    expect(getStoredTheme()).toBe('system')
  })

  it('persists light and dark overrides and updates the meta tag', () => {
    applyTheme('light')
    expect(window.localStorage.getItem('color-scheme')).toBe('light')
    expect(getStoredTheme()).toBe('light')
    expect(document.querySelector('meta[name="color-scheme"]')?.getAttribute('content')).toBe(
      'light',
    )

    applyTheme('dark')
    expect(window.localStorage.getItem('color-scheme')).toBe('dark')
    expect(getStoredTheme()).toBe('dark')
    expect(document.querySelector('meta[name="color-scheme"]')?.getAttribute('content')).toBe(
      'dark',
    )
  })

  it('removes storage key and restores light dark when switching back to system', () => {
    applyTheme('dark')
    applyTheme('system')

    expect(window.localStorage.getItem('color-scheme')).toBeNull()
    expect(getStoredTheme()).toBe('system')
    expect(document.querySelector('meta[name="color-scheme"]')?.getAttribute('content')).toBe(
      'light dark',
    )
  })
})
