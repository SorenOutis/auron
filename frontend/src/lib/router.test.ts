import { act, renderHook, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'

import { HOME, navigate, parseRoute, replaceRoute, routeHref, useRoute } from './router'

beforeEach(() => {
  window.history.replaceState(null, '', '/')
})

describe('parseRoute', () => {
  it('treats an empty address and unknown paths as home', () => {
    expect(parseRoute('')).toEqual(HOME)
    expect(parseRoute('#/')).toEqual(HOME)
    expect(parseRoute('#/somewhere/else')).toEqual(HOME)
    expect(parseRoute('#/chat/')).toEqual(HOME)
  })

  it('reads a conversation, a record, and the two settings pages', () => {
    expect(parseRoute('#/chat/w1')).toEqual({ view: 'dashboard', conversationId: 'w1' })
    expect(parseRoute('#/record/w2')).toEqual({ view: 'workflow', workflowId: 'w2' })
    expect(parseRoute('#/providers')).toEqual({ view: 'providers' })
    expect(parseRoute('#/evals')).toEqual({ view: 'evals' })
  })

  it('survives a malformed id instead of throwing', () => {
    expect(parseRoute('#/chat/%E0%A4%A')).toEqual({
      view: 'dashboard',
      conversationId: '%E0%A4%A',
    })
  })
})

describe('routeHref', () => {
  it('round-trips every route', () => {
    const routes = [
      HOME,
      { view: 'dashboard', conversationId: 'w1' },
      { view: 'workflow', workflowId: 'w2' },
      { view: 'providers' },
      { view: 'evals' },
    ] as const
    for (const route of routes) {
      expect(parseRoute(routeHref(route))).toEqual(route)
    }
  })
})

describe('navigation', () => {
  it('navigate records a new history entry', () => {
    navigate({ view: 'workflow', workflowId: 'w2' })
    expect(window.location.hash).toBe('#/record/w2')
  })

  it('does nothing when the address already matches', () => {
    window.location.hash = '#/providers'
    const before = window.history.length
    navigate({ view: 'providers' })
    expect(window.history.length).toBe(before)
  })

  it('replaceRoute rewrites the current entry and notifies listeners', async () => {
    window.location.hash = '#/chat/w1'
    const { result } = renderHook(() => useRoute())
    expect(result.current).toEqual({ view: 'dashboard', conversationId: 'w1' })

    act(() => replaceRoute({ view: 'providers' }))
    expect(window.location.hash).toBe('#/providers')
    expect(result.current).toEqual({ view: 'providers' })
  })

  it('follows the back and forward button', async () => {
    const { result } = renderHook(() => useRoute())

    window.location.hash = '#/evals'
    await waitFor(() => expect(result.current).toEqual({ view: 'evals' }))

    window.location.hash = '#/providers'
    await waitFor(() => expect(result.current).toEqual({ view: 'providers' }))
  })
})
