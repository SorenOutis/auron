import { useState } from 'react'
import type { FormEvent } from 'react'

import { describeError } from '../features/auth/auth-context'
import { api } from '../lib/api'
import type { AcademicWorkCandidate, ResearchProject } from '../lib/api'

function accessBadge(label: string): { text: string; tone: string } {
  if (label === 'open_access') {
    return { text: 'Open access', tone: 'bg-sage/10 text-sage' }
  }
  if (label === 'abstract_only') {
    return { text: 'Abstract only', tone: 'bg-badge text-ink-300' }
  }
  return { text: 'Metadata only', tone: 'bg-surface-subtle text-ink-500' }
}

export function DiscoveryPage({
  projects,
  activeProjectId,
}: {
  projects: ResearchProject[]
  activeProjectId: string | null
}) {
  const [query, setQuery] = useState('')
  const [doiInput, setDoiInput] = useState('')
  const [yearFrom, setYearFrom] = useState('')
  const [openAccessOnly, setOpenAccessOnly] = useState(false)
  const [results, setResults] = useState<AcademicWorkCandidate[]>([])
  const [providersUsed, setProvidersUsed] = useState<string[]>([])
  const [warnings, setWarnings] = useState<string[]>([])
  const [searching, setSearching] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [savedNotice, setSavedNotice] = useState<string | null>(null)
  const [targetProjectId, setTargetProjectId] = useState(activeProjectId ?? projects[0]?.id ?? '')

  const handleSearch = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!query.trim()) return
    setSearching(true)
    setError(null)
    setSavedNotice(null)
    try {
      const res = await api.searchAcademic({
        q: query.trim(),
        limit: 12,
        yearFrom: yearFrom ? Number(yearFrom) : undefined,
        openAccessOnly,
      })
      setResults(res.items)
      setProvidersUsed(res.providers_used)
      setWarnings(res.warnings)
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      setSearching(false)
    }
  }

  const handleResolveDoi = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!doiInput.trim()) return
    setSearching(true)
    setError(null)
    setSavedNotice(null)
    try {
      const item = await api.resolveDoi(doiInput.trim())
      setResults([item])
      setProvidersUsed(['crossref'])
      setWarnings([])
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      setSearching(false)
    }
  }

  const saveToLibrary = async (item: AcademicWorkCandidate) => {
    setError(null)
    setSavedNotice(null)
    try {
      await api.saveLibrarySource(item)
      setSavedNotice(`Saved “${item.title}” to your library.`)
    } catch (caught) {
      setError(describeError(caught))
    }
  }

  const addToProject = async (item: AcademicWorkCandidate) => {
    const pid = targetProjectId || activeProjectId || projects[0]?.id
    if (!pid) {
      setError('Create a research project first to attach sources.')
      return
    }
    setError(null)
    setSavedNotice(null)
    try {
      await api.addProjectSource(pid, item)
      const proj = projects.find((p) => p.id === pid)
      setSavedNotice(`Added “${item.title}” to ${proj?.title ?? 'project'}.`)
    } catch (caught) {
      setError(describeError(caught))
    }
  }

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-[28px] font-semibold tracking-[-0.03em] text-bone">
          Research Discovery
        </h1>
        <p className="mt-1.5 max-w-[60ch] text-[13.5px] leading-relaxed text-ink-400">
          Search verified scholarly metadata from OpenAlex and Crossref with DOI deduplication and
          source provenance. Metadata presence does not guarantee peer review.
        </p>
      </header>

      <div className="grid gap-4 rounded-xl border border-hairline bg-surface p-5 shadow-card lg:grid-cols-[1fr_280px]">
        <form onSubmit={handleSearch} className="space-y-3">
          <div className="flex flex-wrap gap-2">
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search topic, title, author, or concept…"
              className="field min-w-[220px] flex-1"
            />
            <button
              type="submit"
              disabled={searching}
              className="btn btn-primary h-10 px-4 text-[12.5px]"
            >
              {searching ? 'Searching…' : 'Search'}
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-4 text-[12px] text-ink-400">
            <label className="flex items-center gap-2 whitespace-nowrap">
              <span>From year</span>
              <input
                type="number"
                min={1900}
                max={2100}
                value={yearFrom}
                onChange={(e) => setYearFrom(e.target.value)}
                placeholder="2020"
                className="field h-8 w-24 text-[12px]"
              />
            </label>
            <label className="flex cursor-pointer items-center gap-2 whitespace-nowrap">
              <input
                type="checkbox"
                checked={openAccessOnly}
                onChange={(e) => setOpenAccessOnly(e.target.checked)}
              />
              <span>Open access only</span>
            </label>
            {projects.length > 0 && (
              <label className="flex items-center gap-2 whitespace-nowrap">
                <span>Add to</span>
                <select
                  value={targetProjectId}
                  onChange={(e) => setTargetProjectId(e.target.value)}
                  className="field h-8 text-[12px]"
                >
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.title}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
        </form>

        <form onSubmit={handleResolveDoi} className="flex flex-col justify-between gap-2 border-t border-hairline pt-4 lg:border-l lg:border-t-0 lg:pl-4 lg:pt-0">
          <label htmlFor="doi-lookup" className="text-[11px] font-medium text-ink-400">
            Verify or look up DOI
          </label>
          <input
            id="doi-lookup"
            value={doiInput}
            onChange={(e) => setDoiInput(e.target.value)}
            placeholder="10.1000/xyz123"
            className="field h-9 font-mono text-[12px]"
          />
          <button type="submit" disabled={searching} className="btn btn-secondary h-8 text-[12px]">
            Resolve DOI
          </button>
        </form>
      </div>

      {warnings.map((w) => (
        <p
          key={w}
          role="status"
          className="rounded-xl border border-amber/25 bg-amber/[0.08] px-4 py-2.5 text-[12px] text-amber"
        >
          {w}
        </p>
      ))}
      {savedNotice && (
        <p
          role="status"
          className="rounded-xl border border-sage/25 bg-sage/[0.08] px-4 py-2.5 text-[12px] text-sage"
        >
          {savedNotice}
        </p>
      )}
      {error && (
        <p
          role="alert"
          className="rounded-xl border border-rust/20 bg-rust/[0.07] px-4 py-2.5 text-[12px] text-rust"
        >
          {error}
        </p>
      )}

      {providersUsed.length > 0 && (
        <p className="text-[11.5px] text-ink-500">
          Showing {results.length} deduplicated results from {providersUsed.join(' · ')}
        </p>
      )}

      <div className="space-y-3">
        {results.map((item, idx) => {
          const badge = accessBadge(item.access_label)
          return (
            <article
              key={`${item.doi ?? item.title}-${idx}`}
              className="rounded-xl border border-hairline bg-surface p-4 shadow-card"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0 flex-1">
                  <h2 className="text-[15px] font-semibold leading-snug text-bone">{item.title}</h2>
                  <p className="mt-1 text-[12px] text-ink-400">
                    {item.authors.length > 0 ? item.authors.slice(0, 5).join(', ') : 'Authors unlisted'}
                    {item.publication_year ? ` · ${item.publication_year}` : ''}
                    {item.venue ? ` · ${item.venue}` : ''}
                  </p>
                </div>
                <span className={`shrink-0 rounded-md px-2 py-0.5 text-[10.5px] font-medium ${badge.tone}`}>
                  {badge.text}
                </span>
              </div>

              {item.abstract && (
                <p className="mt-2.5 line-clamp-3 text-[12.5px] leading-relaxed text-ink-400">
                  {item.abstract}
                </p>
              )}

              <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-hairline pt-3 text-[11.5px]">
                <button
                  type="button"
                  onClick={() => void saveToLibrary(item)}
                  className="btn btn-secondary h-7 px-2.5 text-[11.5px]"
                >
                  Save to library
                </button>
                <button
                  type="button"
                  onClick={() => void addToProject(item)}
                  className="btn btn-primary h-7 px-2.5 text-[11.5px]"
                >
                  Add to project
                </button>
                {item.doi && (
                  <a
                    href={`https://doi.org/${item.doi}`}
                    target="_blank"
                    rel="noreferrer"
                    className="font-mono text-[11px] text-ember hover:underline"
                  >
                    doi:{item.doi}
                  </a>
                )}
                <span className="ml-auto font-mono text-[10px] text-ink-600">
                  via {Object.keys(item.provenance).join(', ') || 'unknown'}
                </span>
              </div>
            </article>
          )
        })}
        {results.length === 0 && !searching && (
          <div className="rounded-xl border border-dashed border-hairline bg-surface p-8 text-center text-[13px] text-ink-500">
            Search for a research topic or paste a DOI to discover scholarly metadata.
          </div>
        )}
      </div>
    </div>
  )
}
