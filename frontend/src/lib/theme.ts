import { useCallback, useEffect, useState } from 'react'

export type ThemePreference = 'system' | 'light' | 'dark'

const STORAGE_KEY = 'color-scheme'

function readStoredTheme(): ThemePreference {
  try {
    const value = window.localStorage.getItem(STORAGE_KEY)
    if (value === 'light' || value === 'dark') return value
  } catch {
    // Storage may be blocked in private/restricted browsing contexts.
  }
  return 'system'
}

function setMetaColorScheme(preference: ThemePreference): void {
  const content = preference === 'system' ? 'light dark' : preference
  let meta = document.querySelector<HTMLMetaElement>('meta[name="color-scheme"]')
  if (!meta) {
    meta = document.createElement('meta')
    meta.name = 'color-scheme'
    document.head.appendChild(meta)
  }
  meta.content = content
}

export function getStoredTheme(): ThemePreference {
  if (typeof window === 'undefined') return 'system'
  return readStoredTheme()
}

export function applyTheme(preference: ThemePreference): void {
  if (typeof document !== 'undefined') {
    setMetaColorScheme(preference)
  }
  if (typeof window === 'undefined') return
  try {
    if (preference === 'system') {
      window.localStorage.removeItem(STORAGE_KEY)
    } else {
      window.localStorage.setItem(STORAGE_KEY, preference)
    }
  } catch {
    // Ignore storage errors; the meta update above still takes effect.
  }
}

export function useTheme() {
  const [theme, setThemeState] = useState<ThemePreference>(() => getStoredTheme())

  const setTheme = useCallback((next: ThemePreference) => {
    applyTheme(next)
    setThemeState(next)
  }, [])

  useEffect(() => {
    setMetaColorScheme(theme)
  }, [theme])

  useEffect(() => {
    const onStorage = (event: StorageEvent) => {
      if (event.key !== STORAGE_KEY && event.key !== null) return
      const next = getStoredTheme()
      setMetaColorScheme(next)
      setThemeState(next)
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [])

  return { theme, setTheme }
}
