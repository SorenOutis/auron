import { useCallback, useEffect, useState } from 'react'

import { describeError } from '../features/auth/auth-context'
import { api } from '../lib/api'
import type {
  DatasetPreview,
  ResearchDocument,
  ResearchProject,
  StatisticsAnalysis,
  StatsMethod,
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

export function StatisticsLabPage({
  projects,
  activeProjectId,
}: {
  projects: ResearchProject[]
  activeProjectId: string | null
}) {
  const [projectId, setProjectId] = useState(activeProjectId ?? projects[0]?.id ?? '')
  const [datasets, setDatasets] = useState<ResearchDocument[]>([])
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null)
  const [preview, setPreview] = useState<DatasetPreview | null>(null)
  const [method, setMethod] = useState<StatsMethod>('descriptive')
  const [selectedCols, setSelectedCols] = useState<string[]>([])
  const [analyses, setAnalyses] = useState<StatisticsAnalysis[]>([])
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  useEffect(() => {
    if (!projectId && projects.length > 0) setProjectId(activeProjectId ?? projects[0].id)
  }, [activeProjectId, projectId, projects])

  const loadAll = useCallback(async () => {
    if (!projectId) return
    try {
      const [docs, hist] = await Promise.all([
        api.listProjectDocuments(projectId),
        api.listProjectStatistics(projectId),
      ])
      setDatasets(docs.filter((d) => d.kind === 'dataset_csv' || d.kind === 'dataset_xlsx'))
      setAnalyses(hist)
    } catch (caught) {
      setError(describeError(caught))
    }
  }, [projectId])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  const openDataset = async (docId: string) => {
    setSelectedDocId(docId)
    setSelectedCols([])
    setError(null)
    try {
      setPreview(await api.previewDataset(docId))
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
      const doc = await api.uploadDocument(projectId, file.name, b64)
      setNotice(`Uploaded dataset “${file.name}”.`)
      await loadAll()
      await openDataset(doc.id)
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      e.target.value = ''
    }
  }

  const toggleCol = (name: string) => {
    setSelectedCols((prev) =>
      prev.includes(name) ? prev.filter((c) => c !== name) : [...prev, name],
    )
  }

  const handleRun = async () => {
    if (!selectedDocId || selectedCols.length === 0) {
      setError('Select at least one column to analyze.')
      return
    }
    setError(null)
    try {
      await api.analyzeDataset(selectedDocId, method, selectedCols)
      setNotice('Deterministic calculation completed and saved.')
      await loadAll()
    } catch (caught) {
      setError(describeError(caught))
    }
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-[28px] font-semibold tracking-[-0.03em] text-bone">
            Statistics Learning Lab
          </h1>
          <p className="mt-1.5 text-[13.5px] text-ink-400">
            Upload CSV or XLSX datasets and run deterministic statistical calculations (never LLM
            arithmetic). Association does not imply causation.
          </p>
        </div>
        {projects.length > 0 && (
          <select
            aria-label="Select project"
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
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

      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-hairline bg-surface p-4">
        <label className="btn btn-primary h-9 cursor-pointer px-4 text-[12.5px]">
          Upload CSV / XLSX
          <input
            type="file"
            accept=".csv,.xlsx"
            onChange={(e) => void handleUpload(e)}
            className="hidden"
          />
        </label>
        <div className="flex flex-wrap gap-2">
          {datasets.map((d) => (
            <button
              key={d.id}
              type="button"
              onClick={() => void openDataset(d.id)}
              className={`btn h-9 px-3 text-[12px] ${
                selectedDocId === d.id ? 'btn-primary' : 'btn-secondary'
              }`}
            >
              {d.title}
            </button>
          ))}
        </div>
      </div>

      {preview && (
        <section className="space-y-4 rounded-xl border border-hairline bg-surface p-4">
          <p className="text-[12.5px] text-ink-400">
            <strong className="text-bone">{preview.title}</strong> · {preview.row_count} rows ·{' '}
            {preview.column_count} columns
          </p>

          <div className="flex flex-wrap gap-2">
            {preview.columns.map((c) => (
              <button
                key={c.name}
                type="button"
                onClick={() => toggleCol(c.name)}
                className={`cursor-pointer rounded-md border px-2.5 py-1 text-[11.5px] ${
                  selectedCols.includes(c.name)
                    ? 'border-ember bg-ember/15 text-bone'
                    : 'border-hairline bg-surface-subtle text-ink-300'
                }`}
              >
                {c.name}{' '}
                <span className="font-mono text-[10px] text-ink-500">({c.inferred_type})</span>
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={method}
              onChange={(e) => setMethod(e.target.value as StatsMethod)}
              className="field h-9 w-56 text-[12px]"
            >
              <option value="descriptive">Descriptive statistics</option>
              <option value="frequency">Frequency table</option>
              <option value="crosstab">Cross-tabulation (2 cols)</option>
              <option value="correlation">Pearson correlation (2 numeric)</option>
              <option value="ttest_ind">Welch's t-test (group, value)</option>
            </select>
            <button type="button" onClick={() => void handleRun()} className="btn btn-primary h-9 px-4 text-[12px]">
              Run calculation
            </button>
          </div>
        </section>
      )}

      <section className="space-y-3">
        <h2 className="text-[14px] font-semibold text-bone">Saved analyses</h2>
        {analyses.map((a) => (
          <article key={a.id} className="rounded-xl border border-hairline bg-surface p-4 text-[12px]">
            <p className="font-medium text-bone">
              {a.method} · {a.columns_json.join(', ')}
            </p>
            <pre className="mt-2 overflow-x-auto rounded-lg bg-surface-subtle p-3 font-mono text-[11px] text-ink-300">
              {JSON.stringify(a.result_json, null, 2)}
            </pre>
            {a.warnings_json.length > 0 && (
              <p className="mt-2 text-[11px] text-amber">{a.warnings_json.join(' · ')}</p>
            )}
          </article>
        ))}
        {analyses.length === 0 && (
          <div className="rounded-xl border border-dashed border-hairline bg-surface p-6 text-center text-[12.5px] text-ink-500">
            No statistical analyses run yet.
          </div>
        )}
      </section>
    </div>
  )
}
