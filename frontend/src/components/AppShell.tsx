import { useCallback, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'

import { AuronMark } from './AuronMark'
import { CommandPalette } from './CommandPalette'
import type { CommandItem } from './CommandPalette'
import { ThemeSwitch } from './ThemeSwitch'
import { describeError, useAuth } from '../features/auth/auth-context'
import { api } from '../lib/api'
import type { Health, ResearchProject, Workflow } from '../lib/api'
import { useTheme } from '../lib/theme'
import {
  groupConversations,
  isActiveStatus,
  relativeTime,
  statusGlyph,
  statusTone,
  statusWord,
} from '../lib/status'

export type View =
  | 'dashboard'
  | 'providers'
  | 'evals'
  | 'skills'
  | 'projects'
  | 'discovery'
  | 'library'
  | 'writing'
  | 'statistics'
  | 'defense'
  | 'admin'
  | 'workflow'

// The workflow view is reached from a conversation, so it is not a nav destination.
const NAV: {
  view: Exclude<View, 'workflow' | 'dashboard'>
  label: string
  hint: string
  adminOnly?: boolean
  icon: () => ReactNode
}[] = [
  { view: 'projects', label: 'My Research', hint: 'Projects & stages', icon: SkillsIcon },
  { view: 'discovery', label: 'Discovery', hint: 'OpenAlex & Crossref', icon: SearchIcon },
  { view: 'library', label: 'Library', hint: 'Matrix & APA 7', icon: SkillsIcon },
  { view: 'writing', label: 'Writing Studio', hint: 'Drafts & versions', icon: SkillsIcon },
  { view: 'statistics', label: 'Statistics Lab', hint: 'CSV/XLSX engine', icon: EvalsIcon },
  { view: 'defense', label: 'Defense Room', hint: 'Practice Q&A', icon: SkillsIcon },
  {
    view: 'providers',
    label: 'Providers',
    hint: 'Models and fallbacks',
    adminOnly: true,
    icon: ProvidersIcon,
  },
  { view: 'skills', label: 'Skills', hint: 'Reusable playbooks', icon: SkillsIcon },
  { view: 'evals', label: 'Evaluations', hint: 'Stored suite reports', icon: EvalsIcon },
  { view: 'admin', label: 'Admin', hint: 'Users & audit', adminOnly: true, icon: EvalsIcon },
]

function PlusIcon({ size = 14 }: { size?: number }) {
  return (
    <svg
      viewBox="0 0 16 16"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      aria-hidden="true"
    >
      <path d="M8 3v10M3 8h10" />
    </svg>
  )
}

function MenuIcon() {
  return (
    <svg
      viewBox="0 0 20 20"
      className="size-[18px]"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      aria-hidden="true"
    >
      <path d="M3.5 6h13M3.5 10h13M3.5 14h13" />
    </svg>
  )
}

function SidebarIcon() {
  return (
    <svg
      viewBox="0 0 16 16"
      className="size-3.5"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <rect x="2" y="2.75" width="12" height="10.5" rx="2" />
      <path d="M6 2.75v10.5" />
    </svg>
  )
}

function CloseIcon() {
  return (
    <svg
      viewBox="0 0 16 16"
      className="size-3.5"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      aria-hidden="true"
    >
      <path d="m4 4 8 8M12 4l-8 8" />
    </svg>
  )
}

function TrashIcon() {
  return (
    <svg
      viewBox="0 0 16 16"
      className="size-[13px]"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M3.5 4.5h9M6 4.5V3h4v1.5M4.5 4.5l.5 8h6l.5-8M6.75 7v3M9.25 7v3" />
    </svg>
  )
}

function SearchIcon() {
  return (
    <svg
      viewBox="0 0 16 16"
      className="size-[14px]"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      aria-hidden="true"
    >
      <circle cx="7" cy="7" r="4.25" />
      <path d="m10.25 10.25 3 3" />
    </svg>
  )
}

function ProvidersIcon() {
  return (
    <svg
      viewBox="0 0 18 18"
      className="size-[15px]"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M9 2.5 15.5 6 9 9.5 2.5 6 9 2.5Z" />
      <path d="m2.5 9 6.5 3.5L15.5 9" />
      <path d="m2.5 12 6.5 3.5L15.5 12" />
    </svg>
  )
}

function SkillsIcon() {
  return (
    <svg
      viewBox="0 0 18 18"
      className="size-[15px]"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M9 2.25 10.7 6.8l4.55 1.7-4.55 1.7L9 14.75l-1.7-4.55-4.55-1.7 4.55-1.7L9 2.25Z" />
    </svg>
  )
}

function EvalsIcon() {
  return (
    <svg
      viewBox="0 0 18 18"
      className="size-[15px]"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M3 14.5V9.5M9 14.5v-11M15 14.5V6" />
    </svg>
  )
}

function SignOutIcon() {
  return (
    <svg
      viewBox="0 0 16 16"
      className="size-[14px]"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M6 3H3.5v10H6" />
      <path d="M9.5 5.5 12 8l-2.5 2.5M12 8H6" />
    </svg>
  )
}

function healthState(health: Health | null): { label: string; glyph: string; tone: string } {
  if (health === null) return { label: 'Unknown', glyph: 'glyph-idle', tone: 'text-ink-500' }
  if (health.status === 'ok') return { label: 'Healthy', glyph: 'glyph-ok', tone: 'text-moss' }
  return { label: 'Degraded', glyph: 'glyph-warn', tone: 'text-ochre' }
}

function ConversationRow({
  workflow,
  active,
  onOpen,
  onDelete,
}: {
  workflow: Workflow
  active: boolean
  onOpen: () => void
  onDelete: () => Promise<void>
}) {
  const [confirming, setConfirming] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const working = isActiveStatus(workflow.status) && workflow.status !== 'awaiting_approval'

  const remove = async () => {
    setDeleting(true)
    setError(null)
    try {
      await onDelete()
    } catch (caught) {
      setError(describeError(caught))
      setDeleting(false)
    }
  }

  return (
    <li className="group relative">
      <button
        type="button"
        onClick={() => {
          if (!confirming) onOpen()
        }}
        aria-current={active ? 'true' : undefined}
        title={workflow.objective || workflow.title}
        className={`flex w-full items-start gap-2.5 rounded-[10px] py-2.5 pl-2.5 pr-8 text-left transition-[background-color,box-shadow,color] duration-150 ${
          active
            ? 'bg-surface-active shadow-[0_1px_2px_rgba(0,0,0,0.04)] ring-1 ring-inset ring-hairline'
            : 'hover:bg-surface-hover'
        }`}
      >
        <span
          className={`glyph mt-[5px] ${statusGlyph(workflow.status)} ${working ? 'marker-live' : ''}`}
          aria-hidden="true"
        />
        <span className="min-w-0 flex-1">
          <span
            className={`block truncate text-[12.5px] leading-snug ${
              active ? 'font-medium text-bone' : 'text-ink-300 group-hover:text-ink-200'
            }`}
          >
            {workflow.title}
          </span>
          <span className="mt-0.5 flex items-center gap-1.5 text-[10.5px] text-ink-600">
            <span className={statusTone(workflow.status)}>{statusWord(workflow.status)}</span>
            <span aria-hidden="true">·</span>
            <span>{relativeTime(workflow.updated_at)}</span>
          </span>
        </span>
      </button>

      {!confirming && (
        <button
          type="button"
          onClick={() => {
            setError(null)
            setConfirming(true)
          }}
          aria-label={`Delete ${workflow.title}`}
          title="Delete conversation"
          className={`absolute right-1.5 top-1.5 flex size-7 cursor-pointer items-center justify-center rounded-[8px] text-ink-600 transition-[opacity,color,background-color] duration-150 hover:bg-rust/10 hover:text-rust focus-visible:opacity-100 ${
            active
              ? 'opacity-100'
              : 'opacity-100 md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100'
          }`}
        >
          <TrashIcon />
        </button>
      )}

      {confirming && (
        <div className="mx-1 mb-1.5 rounded-[10px] border border-rust/25 bg-rust/[0.07] px-2.5 py-2.5">
          <p className="text-[11.5px] font-medium text-bone">Delete this conversation?</p>
          <p className="mt-0.5 text-[10.5px] leading-relaxed text-ink-500">
            This removes its runs, sources, and full record.
          </p>
          {error !== null && (
            <p role="alert" className="mt-1.5 text-[10.5px] leading-relaxed text-rust">
              {error}
            </p>
          )}
          <div className="mt-2 flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => void remove()}
              disabled={deleting}
              className="btn h-8 border-rust/35 bg-rust/10 px-3 text-[11.5px] text-rust hover:border-rust/45 hover:bg-rust/15 hover:text-rust"
            >
              {deleting ? 'Deleting…' : 'Delete'}
            </button>
            <button
              type="button"
              onClick={() => {
                setConfirming(false)
                setError(null)
              }}
              disabled={deleting}
              className="btn h-8 px-3 text-[11.5px]"
            >
              Cancel
            </button>
          </div>
        </div>
      )}
    </li>
  )
}


function SidebarBody({
  current,
  onNavigate,
  conversations,
  activeConversationId,
  onOpenConversation,
  onDeleteConversation,
  onNewChat,
  projects,
  activeProjectId,
  onSelectProject,
  health,
  healthError,
  onRefreshHealth,
  onOpenCommandPalette,
  onHideSidebar,
  onClose,
}: {
  current: View
  onNavigate: (view: View) => void
  conversations: Workflow[] | null
  activeConversationId: string | null
  onOpenConversation: (id: string) => void
  onDeleteConversation: (id: string) => Promise<void>
  onNewChat: () => void
  projects?: ResearchProject[]
  activeProjectId?: string | null
  onSelectProject?: (projectId: string | null) => void
  health: Health | null
  healthError: string | null
  onRefreshHealth: () => void
  onOpenCommandPalette: () => void
  onHideSidebar: () => void
  onClose?: () => void
}) {
  const { user, signOut } = useAuth()
  const { theme, setTheme } = useTheme()
  const [query, setQuery] = useState('')
  const system = healthState(health)
  const database = health?.checks.database

  const groups = useMemo(() => {
    const needle = query.trim().toLowerCase()
    const filtered =
      conversations === null
        ? null
        : conversations.filter(
            (workflow) =>
              needle === '' ||
              workflow.title.toLowerCase().includes(needle) ||
              workflow.objective.toLowerCase().includes(needle),
          )
    return filtered === null ? null : groupConversations(filtered)
  }, [conversations, query])

  const initial = (user?.name ?? user?.email ?? '?').trim().charAt(0).toUpperCase()

  return (
    <>
      <div className="flex items-start justify-between gap-2 px-4 pb-4 pt-4">
        <div className="flex items-center gap-2.5">
          <AuronMark />
          <div>
            <span className="block text-[14.5px] font-semibold leading-none tracking-[-0.02em] text-bone">
              Auron
            </span>
            <span className="mt-1 block text-[10.5px] leading-none text-ink-600">
              Multi-agent workspace
            </span>
          </div>
        </div>
        <button
          type="button"
          onClick={onHideSidebar}
          aria-label="Hide sidebar"
          title="Hide sidebar ([)"
          className="mt-0.5 hidden size-7 shrink-0 cursor-pointer items-center justify-center rounded-md text-ink-500 transition-colors hover:bg-surface-hover hover:text-bone md:flex"
        >
          <SidebarIcon />
        </button>
        {onClose !== undefined && (
          <button
            type="button"
            onClick={onClose}
            aria-label="Close navigation"
            className="mt-0.5 flex size-9 cursor-pointer items-center justify-center rounded-lg text-ink-500 transition-colors hover:bg-surface-hover hover:text-bone md:hidden"
          >
            <CloseIcon />
          </button>
        )}
      </div>

      <div className="px-3">
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={onNewChat}
            className="flex h-10 min-w-0 flex-1 cursor-pointer items-center gap-2 rounded-lg border border-hairline bg-surface px-3 text-[13px] font-medium text-ink-200 shadow-card transition-colors duration-150 hover:border-hairline-strong hover:bg-surface-hover hover:text-bone active:scale-[0.99] sm:h-8 sm:text-[12.5px]"
          >
            <PlusIcon />
            <span className="truncate">New chat</span>
            {conversations !== null && conversations.length > 0 && (
              <span className="ml-auto rounded-md bg-badge px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-ink-500">
                {conversations.length}
              </span>
            )}
          </button>
          <button
            type="button"
            onClick={onOpenCommandPalette}
            aria-label="Open command menu"
            title="Command menu (⌘K)"
            className="flex h-10 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-hairline bg-surface px-2 font-mono text-[10.5px] text-ink-500 shadow-card transition-colors hover:border-hairline-strong hover:bg-surface-hover hover:text-bone sm:h-8"
          >
            ⌘K
          </button>
        </div>

        {projects !== undefined && projects.length > 0 && onSelectProject !== undefined && (
          <div className="mt-2">
            <label htmlFor="project-switcher" className="sr-only">
              Filter by research project
            </label>
            <select
              id="project-switcher"
              value={activeProjectId ?? ''}
              onChange={(event) => onSelectProject(event.target.value || null)}
              className="h-8 w-full rounded-lg border border-hairline bg-field px-2.5 text-[12px] text-bone outline-none transition-colors hover:border-hairline-strong focus:border-ember/45"
            >
              <option value="">All projects</option>
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.title}
                </option>
              ))}
            </select>
          </div>
        )}

        <div className="relative mt-2">
          <span className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-600">
            <SearchIcon />
          </span>
          <label htmlFor="conversation-search" className="sr-only">
            Search conversations
          </label>
          <input
            id="conversation-search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search conversations"
            className="h-9 w-full rounded-lg border border-hairline bg-field pl-8 pr-2.5 text-[12.5px] text-bone outline-none transition-colors placeholder:text-ink-600 hover:border-hairline-strong focus:border-ember/45 focus:ring-2 focus:ring-ember/15 sm:h-8 sm:text-[12px]"
          />
        </div>
      </div>

      <div className="chat-scroll mt-3 min-h-0 flex-1 overflow-y-auto px-2 pb-3">
        {groups === null && (
          <p className="px-2.5 py-3 text-[11.5px] text-ink-500">Loading conversations…</p>
        )}

        {groups !== null && groups.length === 0 && (
          <p className="px-2.5 py-3 text-[11.5px] leading-relaxed text-ink-600">
            {conversations !== null && conversations.length > 0
              ? `No conversations match “${query.trim()}”.`
              : 'No conversations yet. Ask Auron something and it will be kept here.'}
          </p>
        )}

        {groups?.map((group) => (
          <div key={group.label} className="mb-4">
            <p className="px-2.5 pb-1 pt-1.5 text-[10.5px] font-medium text-ink-600">
              {group.label}
            </p>
            <ul className="space-y-0.5">
              {group.items.map((workflow) => (
                <ConversationRow
                  key={workflow.id}
                  workflow={workflow}
                  active={workflow.id === activeConversationId}
                  onOpen={() => onOpenConversation(workflow.id)}
                  onDelete={() => onDeleteConversation(workflow.id)}
                />
              ))}
            </ul>
          </div>
        ))}
      </div>

      <div className="border-t border-hairline px-3 pb-2 pt-3">
        <p className="px-2 text-[10.5px] font-medium text-ink-600">Workspace</p>
        <nav aria-label="Workspace" className="mt-1 space-y-0.5">
          {NAV.filter((item) => !item.adminOnly || (user?.role ?? 'admin') === 'admin').map((item) => {
            const active = current === item.view
            return (
              <button
                key={item.view}
                type="button"
                aria-current={active ? 'page' : undefined}
                onClick={() => onNavigate(item.view)}
                className={`flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-left transition-colors duration-150 ${
                  active
                    ? 'bg-surface-active text-bone'
                    : 'text-ink-300 hover:bg-surface-hover hover:text-bone'
                }`}
              >
                <span className={active ? 'text-ember-soft' : 'text-ink-500'}>{item.icon()}</span>
                <span className="flex-1 text-[12.5px] font-medium">{item.label}</span>
                <span className="text-[10px] text-ink-600">{item.hint}</span>
              </button>
            )
          })}
        </nav>

        <div className="mt-3 rounded-lg border border-hairline bg-surface p-2.5">
          <button
            type="button"
            onClick={onRefreshHealth}
            title="Refresh system status"
            className="flex w-full cursor-pointer items-center justify-between gap-2 text-left transition-colors hover:text-bone"
          >
            <span className="flex items-center gap-2 text-[11px]">
              <span className={`glyph ${system.glyph}`} aria-hidden="true" />
              <span className={system.tone}>{system.label}</span>
            </span>
            {health !== null && (
              <span className="font-mono text-[10px] text-ink-600">{health.version}</span>
            )}
          </button>
          {database !== undefined && (
            <p
              className="mt-1 truncate text-[10px] text-ink-600"
              title={database.detail}
            >
              Database · {database.ok ? 'reachable' : 'unreachable'} — {database.detail}
            </p>
          )}
          {healthError !== null && (
            <p role="alert" className="mt-1 text-[10px] leading-relaxed text-rust">
              {healthError}
            </p>
          )}
        </div>
      </div>

      <div className="border-t border-hairline px-3 py-2.5">
        <div className="mb-2.5 flex items-center justify-between">
          <span className="text-[10.5px] font-medium text-ink-600">Appearance</span>
          <ThemeSwitch value={theme} onChange={setTheme} compact />
        </div>
        <div className="flex items-center gap-2.5">
          <span className="flex size-7 shrink-0 items-center justify-center rounded-md bg-badge text-[11px] font-semibold text-ink-200">
            {initial}
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-[11.5px] font-medium text-ink-200">
              {user?.name ?? 'Signed in'}
            </p>
            <p className="truncate text-[10px] text-ink-600">{user?.email ?? ''}</p>
          </div>
          <button
            type="button"
            onClick={() => {
              void signOut()
            }}
            aria-label="Sign out"
            title="Sign out"
            className="flex size-7 shrink-0 cursor-pointer items-center justify-center rounded-full text-ink-500 transition-colors hover:bg-surface-hover hover:text-bone"
          >
            <SignOutIcon />
          </button>
        </div>
      </div>
    </>
  )
}

export function AppShell({
  current,
  onNavigate,
  conversations,
  activeConversationId,
  onOpenConversation,
  onDeleteConversation,
  onNewChat,
  projects,
  activeProjectId,
  onSelectProject,
  sidebarOpen: controlledSidebarOpen,
  onSidebarOpenChange,
  children,
}: {
  current: View
  onNavigate: (view: View) => void
  conversations: Workflow[] | null
  activeConversationId: string | null
  onOpenConversation: (id: string) => void
  onDeleteConversation: (id: string) => Promise<void>
  onNewChat: () => void
  projects?: ResearchProject[]
  activeProjectId?: string | null
  onSelectProject?: (projectId: string | null) => void
  sidebarOpen?: boolean
  onSidebarOpenChange?: (open: boolean) => void
  children: ReactNode
}) {
  const { user, signOut } = useAuth()
  const { setTheme } = useTheme()
  const [mobileOpen, setMobileOpen] = useState(false)
  const [internalSidebarOpen, setInternalSidebarOpen] = useState(true)
  const sidebarOpen = controlledSidebarOpen ?? internalSidebarOpen
  const setSidebarOpen = useCallback(
    (value: boolean | ((prev: boolean) => boolean)) => {
      const next = typeof value === 'function' ? value(sidebarOpen) : value
      if (onSidebarOpenChange !== undefined) {
        onSidebarOpenChange(next)
      } else {
        setInternalSidebarOpen(next)
      }
    },
    [onSidebarOpenChange, sidebarOpen],
  )
  const [paletteOpen, setPaletteOpen] = useState(false)
  const [health, setHealth] = useState<Health | null>(null)
  const [healthError, setHealthError] = useState<string | null>(null)

  const refreshHealth = useCallback(async () => {
    try {
      setHealth(await api.health())
      setHealthError(null)
    } catch (caught) {
      setHealth(null)
      setHealthError(describeError(caught))
    }
  }, [])

  useEffect(() => {
    void refreshHealth()
  }, [refreshHealth])

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setPaletteOpen((open) => !open)
        return
      }
      if (event.key === '[' && !event.metaKey && !event.ctrlKey && !event.altKey) {
        const target = event.target as HTMLElement | null
        const tag = target?.tagName
        if (
          tag === 'INPUT' ||
          tag === 'TEXTAREA' ||
          tag === 'SELECT' ||
          target?.isContentEditable
        ) {
          return
        }
        event.preventDefault()
        setSidebarOpen((open) => !open)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [setSidebarOpen])

  const isAdmin = (user?.role ?? 'admin') === 'admin'
  const needsEmailVerification = user?.role === 'student' && user.email_verified === false
  const [resendState, setResendState] = useState<'idle' | 'sending' | 'sent'>('idle')

  const handleResendVerification = useCallback(async () => {
    if (!user?.email) return
    setResendState('sending')
    try {
      await api.resendVerification(user.email)
      setResendState('sent')
    } catch {
      setResendState('idle')
    }
  }, [user?.email])

  const commands = useMemo<CommandItem[]>(() => {
    const items: CommandItem[] = [
      { id: 'action:new', label: 'New chat', group: 'Actions', hint: 'Start task', action: onNewChat },
      {
        id: 'nav:projects',
        label: 'Open My Research',
        group: 'Navigate',
        hint: 'Projects & stages',
        action: () => onNavigate('projects'),
      },
      ...(isAdmin
        ? [
            {
              id: 'nav:providers',
              label: 'Open Providers',
              group: 'Navigate',
              hint: 'Models & fallbacks',
              action: () => onNavigate('providers'),
            },
            {
              id: 'nav:admin',
              label: 'Open Admin console',
              group: 'Navigate',
              hint: 'Users & audit',
              action: () => onNavigate('admin'),
            },
          ]
        : []),
      {
        id: 'nav:skills',
        label: 'Open Skills',
        group: 'Navigate',
        hint: 'Reusable playbooks',
        action: () => onNavigate('skills'),
      },
      {
        id: 'nav:evals',
        label: 'Open Evaluations',
        group: 'Navigate',
        hint: 'Suite reports',
        action: () => onNavigate('evals'),
      },
      {
        id: 'theme:light',
        label: 'Switch to Light theme',
        group: 'Appearance',
        action: () => setTheme('light'),
      },
      {
        id: 'theme:dark',
        label: 'Switch to Dark theme',
        group: 'Appearance',
        action: () => setTheme('dark'),
      },
      {
        id: 'theme:system',
        label: 'Use System theme',
        group: 'Appearance',
        action: () => setTheme('system'),
      },
      {
        id: 'action:sidebar',
        label: sidebarOpen ? 'Hide sidebar' : 'Show sidebar',
        group: 'View',
        hint: '[',
        action: () => setSidebarOpen((open) => !open),
      },
      {
        id: 'action:signout',
        label: 'Sign out',
        group: 'Account',
        action: () => void signOut(),
      },
    ]
    for (const convo of conversations ?? []) {
      items.push({
        id: `convo:${convo.id}`,
        label: convo.title,
        group: 'Conversations',
        hint: statusWord(convo.status),
        action: () => onOpenConversation(convo.id),
      })
    }
    return items
  }, [
    conversations,
    onNewChat,
    onNavigate,
    onOpenConversation,
    setSidebarOpen,
    setTheme,
    sidebarOpen,
    signOut,
  ])

  const pageLabel =
    current === 'providers'
      ? 'Model providers'
      : current === 'projects'
        ? 'My Research'
        : current === 'discovery'
          ? 'Research Discovery'
          : current === 'library'
            ? 'Literature Library'
            : current === 'writing'
              ? 'Writing Studio'
              : current === 'statistics'
                ? 'Statistics Lab'
                : current === 'defense'
                  ? 'Defense Practice'
                  : current === 'skills'
                    ? 'Skills'
                    : current === 'evals'
                      ? 'Evaluations'
                      : current === 'admin'
                        ? 'Admin console'
                        : current === 'workflow'
                          ? 'Full record'
                          : null

  return (
    <div className="h-full bg-canvas">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      <div className="flex h-full min-h-0 overflow-hidden bg-canvas">
        {mobileOpen && (
          <button
            type="button"
            aria-label="Close navigation"
            onClick={() => setMobileOpen(false)}
            tabIndex={-1}
            className="fixed inset-0 z-30 cursor-default bg-scrim backdrop-blur-[2px] md:hidden"
          />
        )}

        <aside
          aria-label="Conversations and workspace"
          className={`material fixed inset-y-0 left-0 z-40 flex w-[min(292px,86vw)] flex-col rounded-r-panel border-r border-hairline shadow-float transition-[transform,opacity] duration-200 ease-out md:static md:z-auto md:w-[264px] md:shrink-0 md:translate-x-0 md:rounded-none md:border-r md:shadow-none ${
            mobileOpen ? 'visible translate-x-0 opacity-100' : 'invisible -translate-x-full opacity-0'
          } ${sidebarOpen ? 'md:flex md:visible md:opacity-100' : 'md:hidden'}`}
        >
          <SidebarBody
            current={current}
            onNavigate={(next) => {
              setMobileOpen(false)
              onNavigate(next)
            }}
            conversations={conversations}
            activeConversationId={activeConversationId}
            onOpenConversation={(id) => {
              setMobileOpen(false)
              onOpenConversation(id)
            }}
            onDeleteConversation={async (id) => {
              setMobileOpen(false)
              await onDeleteConversation(id)
            }}
            onNewChat={() => {
              setMobileOpen(false)
              onNewChat()
            }}
            projects={projects}
            activeProjectId={activeProjectId}
            onSelectProject={onSelectProject}
            health={health}
            healthError={healthError}
            onRefreshHealth={() => void refreshHealth()}
            onOpenCommandPalette={() => {
              setMobileOpen(false)
              setPaletteOpen(true)
            }}
            onHideSidebar={() => setSidebarOpen(false)}
            onClose={() => setMobileOpen(false)}
          />
        </aside>

        <div className="relative flex min-w-0 flex-1 flex-col">
          <div className="material flex h-12 items-center justify-between gap-3 border-b border-hairline px-3 md:hidden">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
              className="flex size-9 cursor-pointer items-center justify-center rounded-lg text-ink-300 transition-colors hover:bg-surface-hover hover:text-bone"
            >
              <MenuIcon />
            </button>
            <span className="flex items-center gap-2 text-[14px] font-semibold tracking-[-0.01em] text-bone">
              <AuronMark size="sm" />
              Auron
            </span>
            <button
              type="button"
              onClick={onNewChat}
              aria-label="New chat"
              className="flex size-9 cursor-pointer items-center justify-center rounded-lg text-ink-300 transition-colors hover:bg-surface-hover hover:text-bone"
            >
              <PlusIcon />
            </button>
          </div>

          {needsEmailVerification && (
            <div
              role="status"
              className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-amber/25 bg-amber/[0.08] px-4 py-2 text-[12px] text-amber"
            >
              <span>Please verify your email address before running AI workflows.</span>
              <button
                type="button"
                disabled={resendState !== 'idle'}
                onClick={() => void handleResendVerification()}
                className="cursor-pointer rounded-md border border-amber/30 bg-surface px-2.5 py-1 text-[11px] font-medium text-bone hover:bg-surface-hover disabled:opacity-60"
              >
                {resendState === 'sent'
                  ? 'Verification sent'
                  : resendState === 'sending'
                    ? 'Sending…'
                    : 'Resend verification email'}
              </button>
            </div>
          )}

          {current === 'dashboard' ? (
            <div id="main-content" tabIndex={-1} className="relative flex min-h-0 flex-1 flex-col outline-none">
              {!sidebarOpen && activeConversationId === null && (
                <button
                  type="button"
                  onClick={() => setSidebarOpen(true)}
                  aria-label="Show sidebar"
                  title="Show sidebar ([)"
                  className="absolute left-3 top-3 z-30 hidden size-8 cursor-pointer items-center justify-center rounded-lg border border-hairline bg-surface text-ink-400 shadow-card transition-colors hover:border-hairline-strong hover:bg-surface-hover hover:text-bone md:flex"
                >
                  <SidebarIcon />
                </button>
              )}
              {children}
            </div>
          ) : (
            <div className="flex min-h-0 flex-1 flex-col">
              <header className="hidden h-11 shrink-0 items-center justify-between border-b border-hairline bg-canvas/85 px-6 backdrop-blur-md md:flex">
                <div className="flex items-center gap-2.5 text-[12px]">
                  {!sidebarOpen && (
                    <button
                      type="button"
                      onClick={() => setSidebarOpen(true)}
                      aria-label="Show sidebar"
                      title="Show sidebar ([)"
                      className="flex size-7 cursor-pointer items-center justify-center rounded-md border border-hairline bg-surface text-ink-400 transition-colors hover:border-hairline-strong hover:bg-surface-hover hover:text-bone"
                    >
                      <SidebarIcon />
                    </button>
                  )}
                  <span className="text-ink-500">Auron</span>
                  <span className="text-ink-600">/</span>
                  <span className="font-medium text-bone">{pageLabel}</span>
                </div>
                <button
                  type="button"
                  onClick={() => setPaletteOpen(true)}
                  className="flex cursor-pointer items-center gap-2 rounded-md border border-hairline bg-surface-subtle px-2 py-1 text-[11px] text-ink-500 transition-colors hover:border-hairline-strong hover:text-bone"
                >
                  <span>Command</span>
                  <kbd className="kbd">⌘K</kbd>
                </button>
              </header>
              <main id="main-content" tabIndex={-1} className="chat-scroll min-h-0 flex-1 overflow-y-auto outline-none">
                <div className="mx-auto w-full max-w-4xl px-5 py-8 sm:px-8 sm:py-10">
                  {children}
                </div>
                <footer className="mx-auto w-full max-w-4xl px-5 pb-7 sm:px-8">
                  <p className="border-t border-hairline pt-4 text-[10.5px] leading-relaxed text-ink-600">
                    Generated content is AI-produced and may be inaccurate. Sources are
                    retained for review.
                  </p>
                </footer>
              </main>
            </div>
          )}
        </div>
      </div>

      <CommandPalette open={paletteOpen} items={commands} onClose={() => setPaletteOpen(false)} />
    </div>
  )
}
