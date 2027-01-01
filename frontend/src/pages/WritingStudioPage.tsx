import { useCallback, useEffect, useState } from 'react'

import { describeError } from '../features/auth/auth-context'
import { api } from '../lib/api'
import type {
  DocumentChunkMatch,
  DocumentVersion,
  IntegrityReport,
  ResearchDocument,
  ResearchProject,
} from '../lib/api'

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      const result = String(reader.result ?? '')
      const comma = result.indexOf(',')
      resolve(comma >= 0 ? result.slice(comma + 1) : result)
    }
    reader.onerror = () => reject(new Error('Could not read file.'))
    reader.readAsDataURL(file)
  })
}

export function WritingStudioPage({
  projects,
  activeProjectId,
}: {
  projects: ResearchProject[]
  activeProjectId: string | null
}) {
  const [projectId, setProjectId] = useState(activeProjectId ?? projects[0]?.id ?? '')
  const [docs, setDocs] = useState<ResearchDocument[]>([])
  const [activeDoc, setActiveDoc] = useState<ResearchDocument | null>(null)
  const [draftText, setDraftText] = useState('')
  const [versionNote, setVersionNote] = useState('')
  const [versions, setVersions] = useState<DocumentVersion[]>([])
  const [newTitle, setNewTitle] = useState('')
  const [searchQ, setSearchQ] = useState('')
  const [matches, setMatches] = useState<DocumentChunkMatch[]>([])
  const [integrity, setIntegrity] = useState<IntegrityReport | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!projectId && projects.length > 0) setProjectId(activeProjectId ?? projects[0].id)
  }, [activeProjectId, projectId, projects])

  const loadDocs = useCallback(async () => {
    if (!projectId) return
    try {
      setDocs(await api.listProjectDocuments(projectId))
    } catch (caught) {
      setError(describeError(caught))
    }
  }, [projectId])

  useEffect(() => {
    void loadDocs()
  }, [loadDocs])

  const openDoc = async (doc: ResearchDocument) => {
    setError(null)
    try {
      const [detail, vers] = await Promise.all([
        api.getDocument(doc.id),
        api.listDocumentVersions(doc.id),
      ])
      setActiveDoc(detail)
      setDraftText(detail.current_content ?? '')
      setVersions(vers)
    } catch (caught) {
      setError(describeError(caught))
    }
  }

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!projectId || !newTitle.trim()) return
    setError(null)
    try {
      const created = await api.createManuscript(projectId, newTitle.trim(), '# ' + newTitle.trim() + '\n\n')
      setNewTitle('')
      setNotice('Manuscript created.')
      await loadDocs()
      await openDoc(created)
    } catch (caught) {
      setError(describeError(caught))
    }
  }

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file || !projectId) return
    setError(null)
    try {
      const b64 = await fileToBase64(file)
      await api.uploadDocument(projectId, file.name, b64)
      setNotice(`Uploaded and indexed “${file.name}”.`)
      await loadDocs()
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      e.target.value = ''
    }
  }

  const handleSaveVersion = async () => {
    if (!activeDoc) return
    setError(null)
    try {
      await api.saveDocumentVersion(activeDoc.id, draftText, versionNote || 'Saved revision')
      setVersionNote('')
      setNotice('Saved new version snapshot.')
      await openDoc(activeDoc)
    } catch (caught) {
      setError(describeError(caught))
    }
  }

  const handleRestore = async (versionId: string) => {
    if (!activeDoc) return
    setError(null)
    try {
      await api.restoreDocumentVersion(activeDoc.id, versionId)
      setNotice('Version restored as a new snapshot.')
      await openDoc(activeDoc)
    } catch (caught) {
      setError(describeError(caught))
    }
  }

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!projectId || !searchQ.trim()) return
    setError(null)
    try {
      setMatches(await api.searchProjectDocuments(projectId, searchQ.trim()))
    } catch (caught) {
      setError(describeError(caught))
    }
  }

  const handleIntegrity = async () => {
    if (!projectId) return
    setError(null)
    try {
      setIntegrity(await api.runIntegrityCheck(projectId, activeDoc?.id))
    } catch (caught) {
      setError(describeError(caught))
    }
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-[28px] font-semibold tracking-[-0.03em] text-bone">
            Writing Studio
          </h1>
          <p className="mt-1.5 text-[13.5px] text-ink-400">
            Draft manuscripts with immutable version history, upload PDF/DOCX/TXT sources for
            passage search, and run attribution checks.
          </p>
        </div>
        {projects.length > 0 && (
          <select
            aria-label="Select project"
            value={projectId}
            onChange={(e) => {
              setProjectId(e.target.value)
              setActiveDoc(null)
            }}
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

      {projects.length === 0 ? (
        <div className="rounded-xl border border-dashed border-hairline bg-surface p-8 text-center text-[13px] text-ink-500">
          Create a research project in My Research first to start drafting and uploading documents.
        </div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[260px_1fr]">
          <aside className="space-y-3 rounded-xl border border-hairline bg-surface p-4">
            <form onSubmit={handleCreate} className="space-y-2">
              <input
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                placeholder="New manuscript title…"
                className="field h-8 text-[12px]"
              />
              <button type="submit" className="btn btn-primary h-8 w-full justify-center text-[12px]">
                Create manuscript
              </button>
            </form>

            <label className="btn btn-secondary flex h-8 w-full cursor-pointer items-center justify-center text-[12px]">
              Upload PDF / DOCX / TXT
              <input
                type="file"
                accept=".pdf,.docx,.txt,.md"
                onChange={(e) => void handleUpload(e)}
                className="hidden"
              />
            </label>

            <ul className="divide-y divide-hairline pt-2 text-[12px]">
              {docs.map((d) => (
                <li key={d.id} className="py-2">
                  <button
                    type="button"
                    onClick={() => void openDoc(d)}
                    className={`w-full cursor-pointer text-left ${
                      activeDoc?.id === d.id ? 'font-semibold text-ember' : 'text-ink-200 hover:text-bone'
                    }`}
                  >
                    <p className="truncate">{d.title}</p>
                    <p className="text-[10.5px] text-ink-500">
                      {d.kind.replace('_', ' ')} · {d.status}
                    </p>
                  </button>
                </li>
              ))}
              {docs.length === 0 && (
                <li className="py-4 text-center text-ink-500">No documents yet.</li>
              )}
            </ul>
          </aside>

          <div className="space-y-4">
            {activeDoc ? (
              <section className="space-y-3 rounded-xl border border-hairline bg-surface p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-[15px] font-semibold text-bone">{activeDoc.title}</h2>
                  <button
                    type="button"
                    onClick={() => void handleIntegrity()}
                    className="btn btn-secondary h-7 px-2.5 text-[11.5px]"
                  >
                    Run integrity check
                  </button>
                </div>
                <textarea
                  value={draftText}
                  onChange={(e) => setDraftText(e.target.value)}
                  rows={12}
                  className="field w-full font-mono text-[12.5px] leading-relaxed"
                />
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    value={versionNote}
                    onChange={(e) => setVersionNote(e.target.value)}
                    placeholder="Version note (optional)"
                    className="field h-8 flex-1 text-[12px]"
                  />
                  <button
                    type="button"
                    onClick={() => void handleSaveVersion()}
                    className="btn btn-primary h-8 px-3 text-[12px]"
                  >
                    Save version
                  </button>
                </div>

                {versions.length > 0 && (
                  <div className="border-t border-hairline pt-3">
                    <p className="text-[11px] font-medium text-ink-500">Version history</p>
                    <ul className="mt-2 space-y-1.5 text-[12px]">
                      {versions.map((v) => (
                        <li key={v.id} className="flex items-center justify-between gap-2">
                          <span className="text-ink-300">
                            v{v.version_number} · {v.note ?? 'Snapshot'}
                          </span>
                          <button
                            type="button"
                            onClick={() => void handleRestore(v.id)}
                            className="cursor-pointer text-[11px] text-ember hover:underline"
                          >
                            Restore
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </section>
            ) : (
              <div className="rounded-xl border border-dashed border-hairline bg-surface p-8 text-center text-[13px] text-ink-500">
                Select or create a manuscript to edit and track versions.
              </div>
            )}

            <section className="space-y-3 rounded-xl border border-hairline bg-surface p-4">
              <form onSubmit={handleSearch} className="flex gap-2">
                <input
                  value={searchQ}
                  onChange={(e) => setSearchQ(e.target.value)}
                  placeholder="Search uploaded project passages…"
                  className="field h-8 flex-1 text-[12px]"
                />
                <button type="submit" className="btn btn-secondary h-8 px-3 text-[12px]">
                  Search passages
                </button>
              </form>
              {matches.length > 0 && (
                <ul className="space-y-2 text-[12px]">
                  {matches.map((m) => (
                    <li key={m.id} className="rounded-lg border border-hairline bg-surface-subtle p-2.5">
                      <p className="font-medium text-bone">
                        {m.document_title}
                        {m.page_number !== null ? ` · p. ${m.page_number}` : ''}
                      </p>
                      <p className="mt-1 text-ink-400">{m.content}</p>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            {integrity && (
              <section className="space-y-2 rounded-xl border border-hairline bg-surface p-4">
                <h3 className="text-[13.5px] font-semibold text-bone">Research Integrity Report</h3>
                <p className="text-[11px] text-ink-500">{integrity.disclaimer}</p>
                {integrity.findings.length === 0 ? (
                  <p className="text-[12px] text-sage">No attribution or metadata issues detected.</p>
                ) : (
                  <ul className="space-y-2 text-[12px]">
                    {integrity.findings.map((f, i) => (
                      <li key={i} className="rounded-lg border border-hairline bg-surface-subtle p-2.5">
                        <span className="font-mono text-[10px] uppercase text-amber">
                          {f.severity} · {f.category}
                        </span>
                        <p className="mt-0.5 text-bone">{f.message}</p>
                        <p className="mt-0.5 text-[11px] text-ink-500">{f.remediation}</p>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
