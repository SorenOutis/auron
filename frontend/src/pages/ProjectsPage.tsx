import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'

import { describeError } from '../features/auth/auth-context'
import { api } from '../lib/api'
import type { ProjectStage, ProjectType, ResearchProject } from '../lib/api'

const PROJECT_TYPES: { value: ProjectType; label: string }[] = [
  { value: 'research', label: 'Research project' },
  { value: 'literature_review', label: 'Literature review' },
  { value: 'thesis', label: 'Thesis' },
  { value: 'capstone', label: 'Capstone' },
  { value: 'essay', label: 'Essay' },
  { value: 'other', label: 'Other' },
]

const PROJECT_STAGES: { value: ProjectStage; label: string }[] = [
  { value: 'exploring', label: 'Exploring' },
  { value: 'planning', label: 'Planning' },
  { value: 'literature', label: 'Literature' },
  { value: 'drafting', label: 'Drafting' },
  { value: 'analysis', label: 'Analysis' },
  { value: 'defense', label: 'Defense' },
  { value: 'completed', label: 'Completed' },
]

export function ProjectsPage({
  activeProjectId,
  onSelectProject,
  onProjectsChanged,
}: {
  activeProjectId: string | null
  onSelectProject: (projectId: string) => void
  onProjectsChanged: () => void
}) {
  const [projects, setProjects] = useState<ResearchProject[]>([])
  const [showArchived, setShowArchived] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [formOpen, setFormOpen] = useState(false)
  const [title, setTitle] = useState('')
  const [topic, setTopic] = useState('')
  const [field, setField] = useState('')
  const [projectType, setProjectType] = useState<ProjectType>('research')
  const [stage, setStage] = useState<ProjectStage>('exploring')
  const [description, setDescription] = useState('')
  const [busyId, setBusyId] = useState<string | null>(null)

  const load = useCallback(async () => {
    setError(null)
    try {
      const rows = await api.listProjects(showArchived)
      setProjects(rows)
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      setLoading(false)
    }
  }, [showArchived])

  useEffect(() => {
    void load()
  }, [load])

  const handleCreate = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!title.trim()) return
    setCreating(true)
    setError(null)
    try {
      await api.createProject({
        title: title.trim(),
        topic: topic.trim() || null,
        field: field.trim() || null,
        project_type: projectType,
        stage,
        description: description.trim() || null,
      })
      setTitle('')
      setTopic('')
      setField('')
      setDescription('')
      setFormOpen(false)
      await load()
      onProjectsChanged()
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      setCreating(false)
    }
  }

  const handleArchive = async (project: ResearchProject) => {
    setBusyId(project.id)
    setError(null)
    try {
      await api.archiveProject(project.id)
      await load()
      onProjectsChanged()
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      setBusyId(null)
    }
  }

  const handleDelete = async (project: ResearchProject) => {
    if (!window.confirm(`Delete “${project.title}”? Existing conversations will be kept.`)) {
      return
    }
    setBusyId(project.id)
    setError(null)
    try {
      await api.deleteProject(project.id)
      await load()
      onProjectsChanged()
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-[28px] font-semibold tracking-[-0.03em] text-bone">My Research</h1>
          <p className="mt-1.5 max-w-[56ch] text-[13.5px] leading-relaxed text-ink-400">
            Organize your research questions, conversations, sources, and drafts into focused
            academic projects.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowArchived((v) => !v)}
            className="btn btn-secondary h-9 px-3 text-[12.5px]"
          >
            {showArchived ? 'Hide archived' : 'Show archived'}
          </button>
          <button
            type="button"
            onClick={() => setFormOpen((v) => !v)}
            className="btn btn-primary h-9 px-3.5 text-[12.5px]"
          >
            {formOpen ? 'Cancel' : 'New project'}
          </button>
        </div>
      </header>

      {error && (
        <p
          role="alert"
          className="rounded-xl border border-rust/20 bg-rust/[0.07] px-4 py-3 text-[12.5px] text-rust"
        >
          {error}
        </p>
      )}

      {formOpen && (
        <form
          onSubmit={handleCreate}
          className="space-y-4 rounded-xl border border-hairline bg-surface p-5 shadow-card"
        >
          <h2 className="text-[14px] font-semibold text-bone">Create research project</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <label htmlFor="proj-title" className="block text-[11px] font-medium text-ink-400">
                Project title
              </label>
              <input
                id="proj-title"
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g., Solar Microgrid Adoption in Rural Barangays"
                className="field mt-1.5"
              />
            </div>
            <div>
              <label htmlFor="proj-topic" className="block text-[11px] font-medium text-ink-400">
                Topic / focus (optional)
              </label>
              <input
                id="proj-topic"
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                placeholder="Short focus statement"
                className="field mt-1.5"
              />
            </div>
            <div>
              <label htmlFor="proj-field" className="block text-[11px] font-medium text-ink-400">
                Field / discipline (optional)
              </label>
              <input
                id="proj-field"
                value={field}
                onChange={(e) => setField(e.target.value)}
                placeholder="e.g., Environmental Science"
                className="field mt-1.5"
              />
            </div>
            <div>
              <label htmlFor="proj-type" className="block text-[11px] font-medium text-ink-400">
                Type
              </label>
              <select
                id="proj-type"
                value={projectType}
                onChange={(e) => setProjectType(e.target.value as ProjectType)}
                className="field mt-1.5"
              >
                {PROJECT_TYPES.map((t) => (
                  <option key={t.value} value={t.value}>
                    {t.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="proj-stage" className="block text-[11px] font-medium text-ink-400">
                Stage
              </label>
              <select
                id="proj-stage"
                value={stage}
                onChange={(e) => setStage(e.target.value as ProjectStage)}
                className="field mt-1.5"
              >
                {PROJECT_STAGES.map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="proj-desc" className="block text-[11px] font-medium text-ink-400">
                Description (optional)
              </label>
              <textarea
                id="proj-desc"
                rows={2}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Brief context, goals, or scope notes."
                className="field mt-1.5 resize-none"
              />
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={() => setFormOpen(false)}
              className="btn btn-secondary h-9 px-3.5 text-[12.5px]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={creating}
              className="btn btn-primary h-9 px-4 text-[12.5px]"
            >
              {creating ? 'Creating…' : 'Create project'}
            </button>
          </div>
        </form>
      )}

      {loading ? (
        <div className="rounded-xl border border-hairline bg-surface p-6 text-[13px] text-ink-500">
          Loading research projects…
        </div>
      ) : projects.length === 0 ? (
        <div className="rounded-xl border border-dashed border-hairline bg-surface p-8 text-center">
          <p className="text-[14px] font-medium text-bone">No research projects yet</p>
          <p className="mt-1.5 text-[12.5px] text-ink-500">
            Create your first project to keep related chats, sources, and drafts together.
          </p>
          <button
            type="button"
            onClick={() => setFormOpen(true)}
            className="btn btn-primary mt-4 h-9 px-4 text-[12.5px]"
          >
            Create project
          </button>
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {projects.map((project) => {
            const selected = project.id === activeProjectId
            return (
              <article
                key={project.id}
                className={`flex flex-col rounded-xl border bg-surface p-4 shadow-card transition-colors ${
                  selected ? 'border-ember/40' : 'border-hairline hover:border-hairline-strong'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h3 className="truncate text-[14.5px] font-semibold text-bone">
                      {project.title}
                    </h3>
                    {project.topic && (
                      <p className="mt-0.5 truncate text-[12px] text-ink-400">{project.topic}</p>
                    )}
                  </div>
                  {project.status === 'archived' && (
                    <span className="shrink-0 rounded-md bg-badge px-2 py-0.5 text-[10.5px] text-ink-400">
                      archived
                    </span>
                  )}
                </div>

                {project.description && (
                  <p className="mt-2 line-clamp-2 text-[12px] leading-relaxed text-ink-500">
                    {project.description}
                  </p>
                )}

                <div className="mt-3 flex flex-wrap gap-1.5">
                  <span className="rounded-md bg-badge px-2 py-0.5 text-[10.5px] text-ink-300">
                    {project.project_type.replace('_', ' ')}
                  </span>
                  <span className="rounded-md bg-surface-subtle px-2 py-0.5 text-[10.5px] text-ink-400">
                    {project.stage}
                  </span>
                  {project.field && (
                    <span className="rounded-md bg-surface-subtle px-2 py-0.5 text-[10.5px] text-ink-500">
                      {project.field}
                    </span>
                  )}
                </div>

                <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-hairline pt-3">
                  <button
                    type="button"
                    onClick={() => onSelectProject(project.id)}
                    className="btn btn-primary h-7 px-2.5 text-[11.5px]"
                  >
                    {selected ? 'Active in chat' : 'Open in chat'}
                  </button>
                  <button
                    type="button"
                    disabled={busyId === project.id}
                    onClick={() => void handleArchive(project)}
                    className="btn btn-secondary h-7 px-2.5 text-[11.5px]"
                  >
                    {project.status === 'archived' ? 'Restore' : 'Archive'}
                  </button>
                  <button
                    type="button"
                    disabled={busyId === project.id}
                    onClick={() => void handleDelete(project)}
                    className="ml-auto cursor-pointer text-[11.5px] text-ink-500 hover:text-rust disabled:opacity-50"
                  >
                    Delete
                  </button>
                </div>
              </article>
            )
          })}
        </div>
      )}
    </div>
  )
}
