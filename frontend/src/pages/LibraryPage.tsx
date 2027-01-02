import { useCallback, useEffect, useState } from 'react'

import { describeError } from '../features/auth/auth-context'
import { api } from '../lib/api'
import type {
  CitationEntry,
  LibrarySource,
  MatrixEntry,
  ProjectSource,
  ReadingStatus,
  ResearchProject,
} from '../lib/api'

type Tab = 'library' | 'matrix' | 'citations'

export function LibraryPage({
  projects,
  activeProjectId,
}: {
  projects: ResearchProject[]
  activeProjectId: string | null
}) {
  const [tab, setTab] = useState<Tab>('library')
  const [selectedProjectId, setSelectedProjectId] = useState(
    activeProjectId ?? projects[0]?.id ?? '',
  )
  const [library, setLibrary] = useState<LibrarySource[]>([])
  const [projectSources, setProjectSources] = useState<ProjectSource[]>([])
  const [matrix, setMatrix] = useState<MatrixEntry[]>([])
  const [citations, setCitations] = useState<CitationEntry[]>([])
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [editingWorkId, setEditingWorkId] = useState<string | null>(null)
  const [theme, setTheme] = useState('')
  const [findings, setFindings] = useState('')
  const [limitations, setLimitations] = useState('')

  useEffect(() => {
    if (!selectedProjectId && projects.length > 0) {
      setSelectedProjectId(activeProjectId ?? projects[0].id)
    }
  }, [activeProjectId, projects, selectedProjectId])

  const loadLibrary = useCallback(async () => {
    try {
      setLibrary(await api.listLibrarySources())
    } catch (caught) {
      setError(describeError(caught))
    }
  }, [])

  const loadProjectData = useCallback(async () => {
    if (!selectedProjectId) return
    try {
      const [ps, mx, ct] = await Promise.all([
        api.listProjectSources(selectedProjectId),
        api.listMatrixEntries(selectedProjectId),
        api.listProjectCitations(selectedProjectId),
      ])
      setProjectSources(ps)
      setMatrix(mx)
      setCitations(ct)
    } catch (caught) {
      setError(describeError(caught))
    }
  }, [selectedProjectId])

  useEffect(() => {
    void loadLibrary()
  }, [loadLibrary])

  useEffect(() => {
    void loadProjectData()
  }, [loadProjectData])

  const handleStatusChange = async (id: string, reading_status: ReadingStatus) => {
    setError(null)
    try {
      await api.updateLibrarySource(id, { reading_status })
      await loadLibrary()
    } catch (caught) {
      setError(describeError(caught))
    }
  }

  const handleDeleteLibrary = async (id: string) => {
    setError(null)
    try {
      await api.deleteLibrarySource(id)
      await loadLibrary()
    } catch (caught) {
      setError(describeError(caught))
    }
  }

  const handleSaveMatrix = async () => {
    if (!selectedProjectId || !editingWorkId) return
    setError(null)
    try {
      await api.upsertMatrixEntry(selectedProjectId, {
        work_id: editingWorkId,
        theme: theme || null,
        findings: findings || null,
        limitations: limitations || null,
      })
      setEditingWorkId(null)
      setTheme('')
      setFindings('')
      setLimitations('')
      setNotice('Literature matrix entry saved.')
      await loadProjectData()
    } catch (caught) {
      setError(describeError(caught))
    }
  }

  const copyApa = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text)
      setNotice('Copied APA 7 citation to clipboard.')
    } catch {
      setError('Could not access clipboard.')
    }
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-[28px] font-semibold tracking-[-0.03em] text-bone">
            Literature Library
          </h1>
          <p className="mt-1.5 text-[13.5px] text-ink-400">
            Track reading progress, compare studies in a literature matrix, and copy APA 7
            references.
          </p>
        </div>
        {projects.length > 0 && (
          <select
            aria-label="Select research project"
            value={selectedProjectId}
            onChange={(e) => setSelectedProjectId(e.target.value)}
            className="field h-9 w-64 text-[12.5px]"
          >
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
          </select>
        )}
      </header>

      <div role="tablist" className="inline-flex rounded-lg border border-hairline bg-surface-subtle p-1 text-[12px]">
        {(
          [
            ['library', `Saved library (${library.length})`],
            ['matrix', `Literature matrix (${matrix.length})`],
            ['citations', `APA 7 references (${citations.length})`],
          ] as [Tab, string][]
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
            className={`cursor-pointer rounded-md px-3 py-1.5 font-medium transition-colors ${
              tab === id ? 'bg-surface text-bone shadow-card' : 'text-ink-500 hover:text-ink-200'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {notice && (
        <p role="status" className="rounded-xl border border-sage/25 bg-sage/[0.08] px-4 py-2.5 text-[12px] text-sage">
          {notice}
        </p>
      )}
      {error && (
        <p role="alert" className="rounded-xl border border-rust/20 bg-rust/[0.07] px-4 py-2.5 text-[12px] text-rust">
          {error}
        </p>
      )}

      {tab === 'library' && (
        <div className="space-y-3">
          {library.map((src) => (
            <article key={src.id} className="rounded-xl border border-hairline bg-surface p-4 shadow-card">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0 flex-1">
                  <h2 className="text-[14.5px] font-semibold text-bone">{src.work.title}</h2>
                  <p className="mt-0.5 text-[12px] text-ink-400">
                    {src.work.authors.slice(0, 4).join(', ')}
                    {src.work.publication_year ? ` · ${src.work.publication_year}` : ''}
                    {src.work.venue ? ` · ${src.work.venue}` : ''}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <select
                    aria-label="Reading status"
                    value={src.reading_status}
                    onChange={(e) => void handleStatusChange(src.id, e.target.value as ReadingStatus)}
                    className="field h-8 text-[11.5px]"
                  >
                    <option value="unread">Unread</option>
                    <option value="reading">Reading</option>
                    <option value="reviewed">Reviewed</option>
                    <option value="excluded">Excluded</option>
                  </select>
                  <button
                    type="button"
                    onClick={() => void handleDeleteLibrary(src.id)}
                    className="cursor-pointer text-[11.5px] text-ink-500 hover:text-rust"
                  >
                    Remove
                  </button>
                </div>
              </div>
            </article>
          ))}
          {library.length === 0 && (
            <div className="rounded-xl border border-dashed border-hairline bg-surface p-8 text-center text-[13px] text-ink-500">
              No saved sources yet. Use Research Discovery to save papers here.
            </div>
          )}
        </div>
      )}

      {tab === 'matrix' && (
        <div className="space-y-4">
          {projectSources.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 rounded-xl border border-hairline bg-surface p-4">
              <select
                value={editingWorkId ?? ''}
                onChange={(e) => setEditingWorkId(e.target.value || null)}
                className="field h-9 min-w-[220px] flex-1 text-[12px]"
              >
                <option value="">Choose a project source to add/update…</option>
                {projectSources.map((ps) => (
                  <option key={ps.id} value={ps.work.id}>
                    {ps.work.title}
                  </option>
                ))}
              </select>
              {editingWorkId && (
                <div className="mt-2 grid w-full gap-2 sm:grid-cols-3">
                  <input
                    value={theme}
                    onChange={(e) => setTheme(e.target.value)}
                    placeholder="Theme"
                    className="field h-9 text-[12px]"
                  />
                  <input
                    value={findings}
                    onChange={(e) => setFindings(e.target.value)}
                    placeholder="Key findings"
                    className="field h-9 text-[12px]"
                  />
                  <input
                    value={limitations}
                    onChange={(e) => setLimitations(e.target.value)}
                    placeholder="Limitations"
                    className="field h-9 text-[12px]"
                  />
                  <button
                    type="button"
                    onClick={() => void handleSaveMatrix()}
                    className="btn btn-primary h-9 px-3 text-[12px] sm:col-span-3 sm:justify-self-end"
                  >
                    Save matrix row
                  </button>
                </div>
              )}
            </div>
          )}

          <div className="overflow-x-auto rounded-xl border border-hairline bg-surface">
            <table className="w-full min-w-[640px] border-collapse text-left text-[12px]">
              <thead>
                <tr className="border-b border-hairline text-[11px] text-ink-500">
                  <th className="px-4 py-2.5 font-medium">Study</th>
                  <th className="px-3 py-2.5 font-medium">Theme</th>
                  <th className="px-3 py-2.5 font-medium">Findings</th>
                  <th className="px-3 py-2.5 font-medium">Limitations</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline">
                {matrix.map((row) => (
                  <tr key={row.id}>
                    <td className="px-4 py-3 font-medium text-bone">{row.work.title}</td>
                    <td className="px-3 py-3 text-ink-300">{row.theme ?? '—'}</td>
                    <td className="px-3 py-3 text-ink-400">{row.findings ?? '—'}</td>
                    <td className="px-3 py-3 text-ink-400">{row.limitations ?? '—'}</td>
                  </tr>
                ))}
                {matrix.length === 0 && (
                  <tr>
                    <td colSpan={4} className="px-4 py-6 text-center text-ink-500">
                      No literature matrix entries for this project yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === 'citations' && (
        <div className="space-y-3">
          {citations.map((c) => (
            <article key={c.work_id} className="rounded-xl border border-hairline bg-surface p-4 shadow-card">
              <div className="flex items-start justify-between gap-3">
                <p className="text-[13px] leading-relaxed text-bone">{c.apa7}</p>
                <button
                  type="button"
                  onClick={() => void copyApa(c.apa7)}
                  className="btn btn-secondary h-7 shrink-0 px-2.5 text-[11px]"
                >
                  Copy
                </button>
              </div>
              {c.warnings.length > 0 && (
                <p className="mt-2 text-[11px] text-amber">
                  Verify metadata: {c.warnings.join(' · ')}
                </p>
              )}
            </article>
          ))}
          {citations.length === 0 && (
            <div className="rounded-xl border border-dashed border-hairline bg-surface p-8 text-center text-[13px] text-ink-500">
              Add sources to this project to generate deterministic APA 7 references.
            </div>
          )}
        </div>
      )}
    </div>
  )
}
