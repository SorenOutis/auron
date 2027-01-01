import { useEffect, useState } from 'react'

/** The addressable views. A record is opened *for* a conversation, so it carries its id. */
export type Route =
  | { view: 'dashboard'; conversationId: string | null }
  | { view: 'workflow'; workflowId: string }
  | { view: 'providers' }
  | { view: 'evals' }
  | { view: 'skills' }
  | { view: 'projects' }
  | { view: 'discovery' }
  | { view: 'library' }
  | { view: 'writing' }
  | { view: 'statistics' }
  | { view: 'defense' }
  | { view: 'admin' }

export const HOME: Route = { view: 'dashboard', conversationId: null }

function decode(part: string): string {
  try {
    return decodeURIComponent(part)
  } catch {
    // A malformed escape is not worth an error page: ids are opaque, so show it as typed
    // and let the API answer with its own 404.
    return part
  }
}

/** `#/chat/:id`, `#/record/:id`, `#/providers`, `#/evals`, anything else is home.
 *
 * Hash routing rather than the History API, deliberately: the workspace is one page, a
 * hash needs no server rewrite rule, and it survives being opened from a file or a host
 * that has never heard of SPA fallbacks. The cost is a `#` in the URL, which is cheaper
 * than a deployment that 404s on refresh.
 */
export function parseRoute(hash: string): Route {
  const path = hash.replace(/^#/, '').replace(/^\/+|\/+$/g, '')
  const [head, second] = path.split('/')
  if (head === 'chat' && second !== undefined && second !== '') {
    return { view: 'dashboard', conversationId: decode(second) }
  }
  if (head === 'record' && second !== undefined && second !== '') {
    return { view: 'workflow', workflowId: decode(second) }
  }
  if (head === 'providers') return { view: 'providers' }
  if (head === 'evals') return { view: 'evals' }
  if (head === 'skills') return { view: 'skills' }
  if (head === 'projects') return { view: 'projects' }
  if (head === 'discovery') return { view: 'discovery' }
  if (head === 'library') return { view: 'library' }
  if (head === 'writing') return { view: 'writing' }
  if (head === 'statistics') return { view: 'statistics' }
  if (head === 'defense') return { view: 'defense' }
  if (head === 'admin') return { view: 'admin' }
  return HOME
}

export function routeHref(route: Route): string {
  switch (route.view) {
    case 'dashboard':
      return route.conversationId === null
        ? '#/'
        : `#/chat/${encodeURIComponent(route.conversationId)}`
    case 'workflow':
      return `#/record/${encodeURIComponent(route.workflowId)}`
    case 'providers':
      return '#/providers'
    case 'evals':
      return '#/evals'
    case 'skills':
      return '#/skills'
    case 'projects':
      return '#/projects'
    case 'discovery':
      return '#/discovery'
    case 'library':
      return '#/library'
    case 'writing':
      return '#/writing'
    case 'statistics':
      return '#/statistics'
    case 'defense':
      return '#/defense'
    case 'admin':
      return '#/admin'
  }
}

function move(route: Route, replace: boolean): void {
  const href = routeHref(route)
  if (window.location.hash === href) return
  if (replace) {
    // `replaceState` does not emit `hashchange`, and a deleted conversation must not stay
    // in the back stack: replace the entry and tell the listeners ourselves.
    window.history.replaceState(null, '', href)
    window.dispatchEvent(new Event('hashchange'))
    return
  }
  window.location.hash = href
}

export function navigate(route: Route): void {
  move(route, false)
}

export function replaceRoute(route: Route): void {
  move(route, true)
}

/** The current route, kept in step with the address bar. Back and forward work because
 *  the browser owns the history; nothing here stores a navigation stack of its own. */
export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.hash))

  useEffect(() => {
    const sync = () => setRoute(parseRoute(window.location.hash))
    window.addEventListener('hashchange', sync)
    sync()
    return () => window.removeEventListener('hashchange', sync)
  }, [])

  return route
}
