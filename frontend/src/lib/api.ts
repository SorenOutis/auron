/**
 * Typed client for the Auron API.
 *
 * The contract is the FastAPI OpenAPI document at /api/openapi.json. `openapi-typescript`
 * cannot be used here: it requires typescript ^5 and this template ships typescript 7.
 * These types are therefore hand-written and deliberately mirror
 * `app/schemas/{auth,health}.py`; when the backend schema changes, this file changes
 * with it in the same commit.
 */

export type UserRole = 'student' | 'admin'
export type UserStatus = 'pending_verification' | 'active' | 'suspended'

export interface User {
  id: string
  name: string
  email: string
  role?: UserRole
  status?: UserStatus
  email_verified?: boolean
}

export interface StudentProfile {
  user_id: string
  academic_level: string | null
  discipline: string | null
  preferred_language: string | null
  research_experience: string | null
  updated_at: string | null
}

export interface AdminOverview {
  total_users: number
  active_users: number
  pending_verification_users: number
  suspended_users: number
  total_workflows: number
  total_runs: number
  total_providers: number
  total_tokens_used: number
}

export interface AdminUser {
  id: string
  name: string
  email: string
  role: UserRole
  status: UserStatus
  email_verified: boolean
  created_at: string
}

export interface AuditEvent {
  id: string
  actor_id: string | null
  action: string
  resource_type: string
  resource_id: string | null
  metadata_json: Record<string, unknown>
  created_at: string
}

export interface HealthCheck {
  ok: boolean
  detail: string
}

export interface Health {
  status: 'ok' | 'degraded'
  version: string
  checks: Record<string, HealthCheck>
}

export type ProviderType = 'openai' | 'ollama'

export interface ProviderCapabilities {
  structured_output: boolean
  streaming: boolean
  usage_reporting: boolean
  model_listing: boolean
}

export interface ProviderConfig {
  id: string
  provider_type: ProviderType
  display_name: string
  base_url: string
  model_name: string
  api_key_masked: string | null
  configuration_json: Record<string, unknown>
  is_enabled: boolean
  is_default: boolean
  last_test_at: string | null
  last_test_ok: boolean | null
  last_test_error: string | null
  last_test_capabilities: ProviderCapabilities | null
  fallback_eligible: boolean
  fallback_ineligible_reason: string | null
  created_at: string
  updated_at: string
}

export interface ProviderTestResult {
  ok: boolean
  message: string
  latency_ms: number | null
  capabilities: ProviderCapabilities | null
  structured_output_verified: boolean
  fallback_eligible: boolean
  fallback_ineligible_reason: string | null
  model_listing_ok: boolean
  models: string[]
}

export interface ProviderCreateInput {
  provider_type: ProviderType
  display_name: string
  base_url: string
  model_name: string
  api_key?: string
  is_default?: boolean
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details?: unknown

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE'
  body?: unknown
  headers?: Record<string, string>
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const init: RequestInit = {
    method: options.method ?? 'GET',
    // The session cookie is HttpOnly, so the browser must be told to send it.
    credentials: 'include',
  }

  if (options.headers !== undefined) {
    init.headers = { ...options.headers }
  }

  if (options.body !== undefined) {
    init.headers = { ...(init.headers as Record<string, string>), 'Content-Type': 'application/json' }
    init.body = JSON.stringify(options.body)
  }

  let response: Response
  try {
    response = await fetch(path, init)
  } catch {
    throw new ApiError(0, 'network_error', 'Cannot reach the Auron API.')
  }

  if (response.status === 204) {
    return undefined as T
  }

  const raw = await response.text()
  let payload: unknown = null
  if (raw) {
    try {
      payload = JSON.parse(raw)
    } catch {
      payload = null
    }
  }

  if (!response.ok) {
    const body = payload as { error_code?: string; message?: string; details?: unknown } | null
    throw new ApiError(
      response.status,
      body?.error_code ?? 'internal_error',
      body?.message ?? response.statusText,
      body?.details,
    )
  }

  return payload as T
}

export type ExportFormat = 'md' | 'json' | 'docx' | 'pdf' | 'xlsx' | 'pptx'

export interface ExportFile {
  blob: Blob
  filename: string
}

export type RunStatus =
  | 'draft'
  | 'queued'
  | 'planning'
  | 'researching'
  | 'analyzing'
  | 'writing'
  | 'fact_checking'
  | 'reviewing'
  | 'awaiting_approval'
  | 'completed'
  | 'completed_with_findings'
  | 'failed'
  | 'cancelled'

export interface Workflow {
  id: string
  title: string
  objective: string
  instructions: string | null
  status: RunStatus
  primary_provider_id: string | null
  fallback_provider_id: string | null
  created_at: string
  updated_at: string
}

export interface WorkflowRunSummary {
  id: string
  workflow_id: string
  run_number: number
  trigger: string
  status: RunStatus
  budgets_json: Record<string, number>
  fallback_used: boolean
  tokens_in: number
  tokens_out: number
  error_code: string | null
  error_message: string | null
  created_at: string
  started_at: string | null
  completed_at: string | null
  /** The follow-up typed for this run; null on the first run, whose prompt is the objective. */
  request_text: string | null
  /** Set when cancellation was requested; the run may still finish normally. */
  cancel_requested_at: string | null
}

/**
 * One frame of the run's event stream (`agent_events`).
 *
 * `data` carries the event-specific fields: `step_key`, `model`, `provider`,
 * `source_count`, `query`, `results`, `error_code`, `status`. It stays a loose record
 * rather than a discriminated union because the renderer treats unknown metadata as
 * "nothing to show", and a new backend field should not need a frontend change to appear.
 */
export interface RunEvent {
  id: number
  type: string
  message: string | null
  step_id: string | null
  created_at: string
  data: Record<string, unknown>
}

export interface WorkflowStep {
  id: string
  step_key: string
  agent_name: string
  agent_version: string
  status: string
  attempt: number
  provider_config_id: string | null
  provider_type: string | null
  model_name: string | null
  tokens_in: number
  tokens_out: number
  latency_ms: number
  fallback_triggered: boolean
  fallback_reason: string | null
  error_code: string | null
  error_message: string | null
  started_at: string | null
  completed_at: string | null
  output_json: Record<string, unknown> | null
}

export interface WorkflowSource {
  source_id: string
  title: string
  url: string
  content_hash: string
  source_metadata_json: Record<string, unknown>
  retrieved_at: string
}

/** A run as it appears in the history list (plan 9.6). */
export interface RunHistoryItem extends WorkflowRunSummary {
  workflow_title: string
  provider_type: string | null
  model_name: string | null
}

export interface RunHistory {
  items: RunHistoryItem[]
  next_cursor: string | null
}

export type FindingSeverity = 'high' | 'medium' | 'low'
export type FindingKind = 'citation' | 'support' | 'coverage'
export type ReviewVerdict = 'approve' | 'revise' | 'reject'

export interface RunFinding {
  kind: FindingKind
  severity: FindingSeverity
  detail: string
  claim: string
  source_ids: string[]
}

export interface RunReview {
  round: number
  verdict: ReviewVerdict
  reviewer_agent: string
  feedback: string[]
  created_at: string
}

export type ApprovalDecision = 'approve' | 'revise' | 'reject'

export type DraftDiffLineKind = 'added' | 'removed' | 'context'

export interface DraftDiffLine {
  kind: DraftDiffLineKind
  text: string
}

/** What changed between the previous writer round and this one, stored on the
 *  completed `writer.rN` step (`output_json.revision_diff`). */
export interface DraftDiff {
  from_round: number
  to_round: number
  added: number
  removed: number
  truncated: boolean
  lines: DraftDiffLine[]
}

/** The parked draft, as captured when the gate opened. */
export interface DraftPreview {
  characters: number
  words: number
  excerpt: string
  round: number
}

export interface RunApproval {
  actor: string
  decision: ApprovalDecision
  note: string
  round: number
  created_at: string
  draft_hash?: string | null
  draft_preview?: DraftPreview | null
}

export interface RunDetail extends WorkflowRunSummary {
  plan_json: Record<string, unknown> | null
  final_output: string | null
  steps: WorkflowStep[]
  sources: WorkflowSource[]
  findings: RunFinding[]
  reviews: RunReview[]
  approvals: RunApproval[]
  /** True while the run is parked at the human gate. */
  awaiting_approval: boolean
  /** SHA-256 of the draft the gate is parked on. */
  draft_hash?: string | null
  /** Size and excerpt of the parked draft, captured with the hash. */
  draft_preview?: DraftPreview | null
  warnings: string[]
}

/** Suite-level numbers. Aggregation happens server-side, and stays deliberately blunt. */
export interface EvalAggregate {
  tasks?: number
  mean_score?: number
  min_score?: number
  max_score?: number
  tasks_meeting_expectations?: number
  mechanical_pass_rate?: number | null
  judged_mean?: number | null
  judged_items?: number
  failed_tasks?: string[]
  error_codes?: string[]
  total_tokens_in?: number
  total_tokens_out?: number
  median_duration_s?: number | null
  findings?: Record<string, number>
  judge?: string
}

export interface EvalRubricItem {
  id: string
  kind: 'mechanical' | 'judged'
  weight: number
  description: string
  points: number
  max_points: number
  passed: boolean
  detail: string
}

export interface EvalTaskResult {
  task_id: string
  title: string
  status: string
  score: number
  passed_expectations: boolean
  run_id: string | null
  model_name: string | null
  error_code: string | null
  duration_s: number
  tokens_in: number
  tokens_out: number
  steps: number
  sources: number
  findings: Record<string, number>
  notes: string[]
  items: EvalRubricItem[]
}

export interface EvalReportSummary {
  id: string
  label: string
  suite: string
  model_name: string | null
  provider_type: string | null
  created_at: string
  aggregate: EvalAggregate
}

export interface EvalReport extends EvalReportSummary {
  results: EvalTaskResult[]
  notes: string[]
}

export interface Skill {
  id: string | null
  slug: string
  name: string
  description: string
  default_mode: RunMode
  instructions: string
  is_enabled: boolean
  is_builtin: boolean
  created_at?: string | null
  updated_at?: string | null
}

export interface SkillCreateInput {
  slug: string
  name: string
  description: string
  default_mode: RunMode
  instructions: string
  is_enabled?: boolean
}

export interface SkillUpdateInput {
  name?: string
  description?: string
  default_mode?: RunMode
  instructions?: string
  is_enabled?: boolean
}

export interface SkillList {
  items: Skill[]
}

export interface EvalReportList {
  items: EvalReportSummary[]
  total: number
}

export interface WorkflowDetail extends Workflow {
  runs: WorkflowRunSummary[]
}

export interface WorkflowList {
  items: Workflow[]
  next_cursor: string | null
}

export type RunMode = 'auto' | 'chat' | 'research' | 'deep'

export type ProjectType =
  | 'research'
  | 'literature_review'
  | 'thesis'
  | 'capstone'
  | 'essay'
  | 'other'

export type ProjectStage =
  | 'exploring'
  | 'planning'
  | 'literature'
  | 'drafting'
  | 'analysis'
  | 'defense'
  | 'completed'

export interface ResearchProject {
  id: string
  user_id: string
  title: string
  topic: string | null
  field: string | null
  academic_level: string | null
  project_type: ProjectType
  stage: ProjectStage
  status: 'active' | 'archived'
  description: string | null
  research_questions: string[]
  keywords: string[]
  citation_style: string
  created_at: string
  updated_at: string
}

export interface ProjectCreateInput {
  title: string
  topic?: string | null
  field?: string | null
  academic_level?: string | null
  project_type?: ProjectType
  stage?: ProjectStage
  description?: string | null
  citation_style?: string
}

export type ReadingStatus = 'unread' | 'reading' | 'reviewed' | 'excluded'

export interface AcademicWorkCandidate {
  title: string
  authors: string[]
  publication_year: number | null
  venue: string | null
  doi: string | null
  abstract: string | null
  publisher: string | null
  work_type: string | null
  is_open_access: boolean
  landing_page_url: string | null
  full_text_url: string | null
  provenance: Record<string, string>
  access_label: 'open_access' | 'abstract_only' | 'metadata_only' | string
}

export interface AcademicWork extends AcademicWorkCandidate {
  id: string
}

export interface AcademicSearchResponse {
  query: string
  items: AcademicWorkCandidate[]
  providers_used: string[]
  warnings: string[]
}

export interface LibrarySource {
  id: string
  work: AcademicWork
  reading_status: ReadingStatus
  notes: string | null
  tags: string[]
  saved_at: string
  updated_at: string
}

export interface ProjectSource {
  id: string
  project_id: string
  work: AcademicWork
  saved_at: string
}

export interface MatrixEntry {
  id: string
  project_id: string
  work: AcademicWork
  theme: string | null
  design: string | null
  sample: string | null
  variables: string | null
  method: string | null
  findings: string | null
  limitations: string | null
  relevance: string | null
  evidence_excerpt: string | null
  updated_at: string
}

export interface ResearchDocument {
  id: string
  project_id: string
  title: string
  kind: string
  mime_type: string | null
  original_filename: string | null
  byte_size: number
  status: string
  extraction_warning: string | null
  content_sha256: string | null
  current_content?: string | null
  created_at: string
  updated_at: string
}

export interface DocumentVersion {
  id: string
  document_id: string
  version_number: number
  content: string
  content_sha256: string
  note: string | null
  created_at: string
}

export interface DocumentChunkMatch {
  id: string
  document_id: string
  document_title: string
  chunk_index: number
  page_number: number | null
  section_label: string | null
  content: string
  score: number
}

export type StatsMethod = 'descriptive' | 'frequency' | 'crosstab' | 'correlation' | 'ttest_ind'

export interface DatasetPreview {
  document_id: string
  title: string
  row_count: number
  column_count: number
  columns: {
    name: string
    inferred_type: 'numeric' | 'categorical'
    missing_count: number
    non_missing_count: number
    unique_count: number
  }[]
  preview_rows: Record<string, unknown>[]
  warnings: string[]
}

export interface StatisticsAnalysis {
  id: string
  project_id: string
  document_id: string
  method: StatsMethod
  columns_json: string[]
  options_json: Record<string, unknown>
  result_json: Record<string, unknown>
  warnings_json: string[]
  created_at: string
}

export interface DefenseSession {
  id: string
  project_id: string
  document_id: string | null
  status: 'active' | 'finished'
  questions_json: { category: string; question: string; locator: string }[]
  answers_json: {
    question_index: number
    answer: string
    feedback: {
      category: string
      word_count: number
      strengths: string[]
      suggestions: string[]
    }
  }[]
  summary_json: {
    questions_total: number
    questions_answered: number
    completion_rate: number
    recommended_review: string[]
    disclaimer: string
  } | null
  disclaimer: string
  created_at: string
  updated_at: string
}

export interface IntegrityReport {
  project_id: string
  document_id: string | null
  total_project_sources: number
  findings: {
    severity: 'high' | 'medium' | 'low'
    category: string
    message: string
    remediation: string
    reference: string | null
  }[]
  disclaimer: string
}

export interface CitationEntry {
  work_id: string
  title: string
  apa7: string
  warnings: string[]
}

export interface ProjectOverview {
  project: ResearchProject
  workflow_count: number
  recent_workflows: Workflow[]
}

export interface WorkflowCreateInput {
  title: string
  // Optional: left out, the title and any instructions become the objective.
  objective?: string
  instructions?: string | null
  project_id?: string | null
}

export const api = {
  health: () => request<Health>('/api/health'),

  me: () => request<User>('/api/auth/me'),

  register: (name: string, email: string, password: string) =>
    request<User>('/api/auth/register', { method: 'POST', body: { name, email, password } }),

  verifyEmail: (token: string) =>
    request<User>('/api/auth/verify-email', { method: 'POST', body: { token } }),

  resendVerification: (email: string) =>
    request<{ message: string }>('/api/auth/resend-verification', {
      method: 'POST',
      body: { email },
    }),

  forgotPassword: (email: string) =>
    request<{ message: string }>('/api/auth/password/forgot', {
      method: 'POST',
      body: { email },
    }),

  resetPassword: (token: string, newPassword: string) =>
    request<{ message: string }>('/api/auth/password/reset', {
      method: 'POST',
      body: { token, new_password: newPassword },
    }),

  login: (email: string, password: string) =>
    request<User>('/api/auth/login', { method: 'POST', body: { email, password } }),

  logout: () => request<void>('/api/auth/logout', { method: 'POST' }),

  getProfile: () => request<StudentProfile>('/api/profile'),

  updateProfile: (input: Partial<Omit<StudentProfile, 'user_id' | 'updated_at'>>) =>
    request<StudentProfile>('/api/profile', { method: 'PATCH', body: input }),

  getAdminOverview: () => request<AdminOverview>('/api/admin/overview'),

  listAdminUsers: (query?: string) => {
    const qs = query?.trim() ? `?q=${encodeURIComponent(query.trim())}` : ''
    return request<AdminUser[]>(`/api/admin/users${qs}`)
  },

  updateAdminUserStatus: (userId: string, status: 'active' | 'suspended', reason?: string) =>
    request<AdminUser>(`/api/admin/users/${userId}/status`, {
      method: 'PATCH',
      body: { status, reason: reason ?? null },
    }),

  listAdminAuditEvents: () => request<AuditEvent[]>('/api/admin/audit-events'),

  listProviders: () => request<ProviderConfig[]>('/api/providers'),

  createProvider: (input: ProviderCreateInput) =>
    request<ProviderConfig>('/api/providers', { method: 'POST', body: input }),

  updateProvider: (id: string, input: Record<string, unknown>) =>
    request<ProviderConfig>(`/api/providers/${id}`, { method: 'PATCH', body: input }),

  deleteProvider: (id: string) =>
    request<void>(`/api/providers/${id}`, { method: 'DELETE' }),

  testProvider: (id: string) =>
    request<ProviderTestResult>(`/api/providers/${id}/test`, { method: 'POST' }),

  listProviderModels: (id: string) => request<string[]>(`/api/providers/${id}/models`),

  listProjects: (includeArchived = false) =>
    request<ResearchProject[]>(`/api/projects?include_archived=${includeArchived ? 'true' : 'false'}`),

  createProject: (input: ProjectCreateInput) =>
    request<ResearchProject>('/api/projects', { method: 'POST', body: input }),

  getProject: (id: string) => request<ResearchProject>(`/api/projects/${id}`),

  updateProject: (id: string, input: Partial<ProjectCreateInput>) =>
    request<ResearchProject>(`/api/projects/${id}`, { method: 'PATCH', body: input }),

  archiveProject: (id: string) =>
    request<ResearchProject>(`/api/projects/${id}/archive`, { method: 'POST' }),

  deleteProject: (id: string) => request<void>(`/api/projects/${id}`, { method: 'DELETE' }),

  getProjectOverview: (id: string) => request<ProjectOverview>(`/api/projects/${id}/overview`),

  searchAcademic: (params: {
    q: string
    limit?: number
    yearFrom?: number
    yearTo?: number
    openAccessOnly?: boolean
  }) => {
    const search = new URLSearchParams({ q: params.q, limit: String(params.limit ?? 10) })
    if (params.yearFrom) search.set('year_from', String(params.yearFrom))
    if (params.yearTo) search.set('year_to', String(params.yearTo))
    if (params.openAccessOnly) search.set('open_access_only', 'true')
    return request<AcademicSearchResponse>(`/api/academic/search?${search.toString()}`)
  },

  resolveDoi: (doi: string) =>
    request<AcademicWorkCandidate>(
      `/api/academic/works/resolve-doi?doi=${encodeURIComponent(doi)}`,
    ),

  listLibrarySources: () => request<LibrarySource[]>('/api/library/sources'),

  saveLibrarySource: (work: AcademicWorkCandidate, notes?: string) =>
    request<LibrarySource>('/api/library/sources', {
      method: 'POST',
      body: {
        work: {
          title: work.title,
          authors: work.authors,
          publication_year: work.publication_year,
          venue: work.venue,
          doi: work.doi,
          abstract: work.abstract,
          publisher: work.publisher,
          work_type: work.work_type,
          is_open_access: work.is_open_access,
          landing_page_url: work.landing_page_url,
          full_text_url: work.full_text_url,
          provenance: work.provenance,
        },
        notes: notes ?? null,
      },
    }),

  updateLibrarySource: (
    id: string,
    input: { reading_status?: ReadingStatus; notes?: string | null; tags?: string[] },
  ) => request<LibrarySource>(`/api/library/sources/${id}`, { method: 'PATCH', body: input }),

  deleteLibrarySource: (id: string) =>
    request<void>(`/api/library/sources/${id}`, { method: 'DELETE' }),

  listProjectSources: (projectId: string) =>
    request<ProjectSource[]>(`/api/projects/${projectId}/sources`),

  addProjectSource: (projectId: string, work: AcademicWorkCandidate) =>
    request<ProjectSource>(`/api/projects/${projectId}/sources`, {
      method: 'POST',
      body: {
        work: {
          title: work.title,
          authors: work.authors,
          publication_year: work.publication_year,
          venue: work.venue,
          doi: work.doi,
          abstract: work.abstract,
          publisher: work.publisher,
          work_type: work.work_type,
          is_open_access: work.is_open_access,
          landing_page_url: work.landing_page_url,
          full_text_url: work.full_text_url,
          provenance: work.provenance,
        },
      },
    }),

  removeProjectSource: (projectId: string, sourceId: string) =>
    request<void>(`/api/projects/${projectId}/sources/${sourceId}`, { method: 'DELETE' }),

  listMatrixEntries: (projectId: string) =>
    request<MatrixEntry[]>(`/api/projects/${projectId}/literature-matrix`),

  upsertMatrixEntry: (
    projectId: string,
    input: {
      work_id: string
      theme?: string | null
      design?: string | null
      sample?: string | null
      variables?: string | null
      method?: string | null
      findings?: string | null
      limitations?: string | null
      relevance?: string | null
      evidence_excerpt?: string | null
    },
  ) =>
    request<MatrixEntry>(`/api/projects/${projectId}/literature-matrix`, {
      method: 'POST',
      body: input,
    }),

  deleteMatrixEntry: (entryId: string) =>
    request<void>(`/api/literature-matrix/${entryId}`, { method: 'DELETE' }),

  listProjectCitations: (projectId: string) =>
    request<CitationEntry[]>(`/api/projects/${projectId}/citations`),

  listProjectDocuments: (projectId: string) =>
    request<ResearchDocument[]>(`/api/projects/${projectId}/documents`),

  createManuscript: (projectId: string, title: string, content: string, note?: string) =>
    request<ResearchDocument>(`/api/projects/${projectId}/documents`, {
      method: 'POST',
      body: { title, content, note: note ?? null },
    }),

  uploadDocument: (projectId: string, filename: string, contentBase64: string, title?: string) =>
    request<ResearchDocument>(`/api/projects/${projectId}/documents/upload`, {
      method: 'POST',
      body: { filename, content_base64: contentBase64, title: title ?? null },
    }),

  searchProjectDocuments: (projectId: string, q: string) =>
    request<DocumentChunkMatch[]>(
      `/api/projects/${projectId}/documents/search?q=${encodeURIComponent(q)}`,
    ),

  getDocument: (id: string) => request<ResearchDocument>(`/api/documents/${id}`),

  deleteDocument: (id: string) => request<void>(`/api/documents/${id}`, { method: 'DELETE' }),

  listDocumentVersions: (id: string) =>
    request<DocumentVersion[]>(`/api/documents/${id}/versions`),

  saveDocumentVersion: (id: string, content: string, note?: string) =>
    request<DocumentVersion>(`/api/documents/${id}/versions`, {
      method: 'POST',
      body: { content, note: note ?? null },
    }),

  restoreDocumentVersion: (docId: string, versionId: string) =>
    request<DocumentVersion>(`/api/documents/${docId}/restore/${versionId}`, {
      method: 'POST',
    }),

  previewDataset: (documentId: string) =>
    request<DatasetPreview>(`/api/datasets/${documentId}/preview`),

  analyzeDataset: (documentId: string, method: StatsMethod, columns: string[]) =>
    request<StatisticsAnalysis>(`/api/datasets/${documentId}/analyze`, {
      method: 'POST',
      body: { method, columns, options: {} },
    }),

  listProjectStatistics: (projectId: string) =>
    request<StatisticsAnalysis[]>(`/api/projects/${projectId}/statistics`),

  createDefenseSession: (projectId: string, documentId?: string | null, questionCount = 5) =>
    request<DefenseSession>(`/api/projects/${projectId}/defense-sessions`, {
      method: 'POST',
      body: { document_id: documentId ?? null, question_count: questionCount },
    }),

  submitDefenseAnswer: (sessionId: string, questionIndex: number, answer: string) =>
    request<DefenseSession>(`/api/defense-sessions/${sessionId}/answer`, {
      method: 'POST',
      body: { question_index: questionIndex, answer },
    }),

  finishDefenseSession: (sessionId: string) =>
    request<DefenseSession>(`/api/defense-sessions/${sessionId}/finish`, { method: 'POST' }),

  runIntegrityCheck: (projectId: string, documentId?: string | null) => {
    const qs = documentId ? `?document_id=${encodeURIComponent(documentId)}` : ''
    return request<IntegrityReport>(`/api/projects/${projectId}/integrity-check${qs}`)
  },

  listWorkflows: (limit = 50, projectId?: string | null) => {
    const qs = projectId ? `&project_id=${encodeURIComponent(projectId)}` : ''
    return request<WorkflowList>(`/api/workflows?limit=${limit}${qs}`)
  },

  createWorkflow: (input: WorkflowCreateInput) =>
    request<Workflow>('/api/workflows', { method: 'POST', body: input }),

  getWorkflow: (id: string) => request<WorkflowDetail>(`/api/workflows/${id}`),

  deleteWorkflow: (id: string) =>
    request<void>(`/api/workflows/${id}`, { method: 'DELETE' }),

  // The idempotency key is generated per click, so a double-click returns the first
  // run instead of spending the budget twice (plan 11.1).
  startRun: (
    id: string,
    idempotencyKey: string,
    message?: string,
    mode?: RunMode,
    skillSlug?: string,
  ) =>
    request<{ run: WorkflowRunSummary; created: boolean }>(`/api/workflows/${id}/run`, {
      method: 'POST',
      headers: { 'Idempotency-Key': idempotencyKey },
      body:
        message === undefined && mode === undefined && skillSlug === undefined
          ? undefined
          : {
              ...(message !== undefined ? { message } : {}),
              ...(mode !== undefined ? { mode } : {}),
              ...(skillSlug !== undefined ? { skill_slug: skillSlug } : {}),
            },
    }),

  getRun: (id: string) => request<RunDetail>(`/api/runs/${id}`),

  /** Run history across workflows, newest first. */
  listRuns: (limit = 5) => request<RunHistory>(`/api/runs?limit=${limit}`),

  /** Event history without the stream: the same rows, for a page that is not live. */
  getRunEvents: (id: string, after = 0) =>
    request<RunEvent[]>(`/api/runs/${id}/events/replay?after=${after}`),

  /**
   * Export URLs are plain links, not fetches: the browser already holds the session
   * cookie, so a download needs no JavaScript and no blob juggling.
   */
  exportUrl: (id: string, format: ExportFormat) =>
    `/api/runs/${id}/export?format=${format}`,

  /**
   * Fetch an export as a file. Used when the chat generates a document artifact, so the
   * preview can show the real bytes and the download can be a blob with a known name.
   */
  fetchExport: async (id: string, format: ExportFormat): Promise<ExportFile> => {
    let response: Response
    try {
      response = await fetch(`/api/runs/${id}/export?format=${format}`, {
        credentials: 'include',
      })
    } catch {
      throw new ApiError(0, 'network_error', 'Cannot reach the Auron API.')
    }
    if (!response.ok) {
      let message = response.statusText
      try {
        const body = (await response.json()) as { message?: string }
        message = body.message ?? message
      } catch {
        // A failed export can return an empty body; the status text is still useful.
      }
      throw new ApiError(response.status, 'export_failed', message)
    }
    const disposition = response.headers.get('content-disposition') ?? ''
    const match = /filename="?([^";]+)"?/.exec(disposition)
    return {
      blob: await response.blob(),
      filename: match?.[1] ?? `auron-run.${format}`,
    }
  },

  /** Record a human decision at the gate. A revision re-enters the graph server-side. */
  decideApproval: (
    id: string,
    decision: ApprovalDecision,
    note: string,
    revisionDraftHash?: string | null,
  ) =>
    request<{ run: WorkflowRunSummary; recorded: boolean }>(`/api/runs/${id}/approval`, {
      method: 'POST',
      body: { decision, note, revision_draft_hash: revisionDraftHash ?? null },
    }),

  /** Stored evaluation reports. Read-only: a suite of real runs is started from the CLI. */
  listEvals: () => request<EvalReportList>('/api/evals'),

  getEval: (id: string) => request<EvalReport>(`/api/evals/${id}`),

  /** Built-in SKILL.md playbooks and user-created custom skills. */
  listSkills: () => request<SkillList>('/api/skills'),

  createSkill: (input: SkillCreateInput) =>
    request<Skill>('/api/skills', { method: 'POST', body: input }),

  updateSkill: (id: string, input: SkillUpdateInput) =>
    request<Skill>(`/api/skills/${id}`, { method: 'PATCH', body: input }),

  deleteSkill: (id: string) => request<void>(`/api/skills/${id}`, { method: 'DELETE' }),

  cancelRun: (id: string) =>
    request<{ run: WorkflowRunSummary; cancellation_requested: boolean }>(
      `/api/runs/${id}/cancel`,
      { method: 'POST' },
    ),
}
