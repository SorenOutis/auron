import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from './lib/api'
import type { Health, RunDetail, Workflow, WorkflowDetail } from './lib/api'
import { App } from './App'

vi.mock('./lib/api', async () => {
  const actual = await vi.importActual<typeof import('./lib/api')>('./lib/api')
  return {
    ...actual,
    api: {
      me: vi.fn(),
      login: vi.fn(),
      logout: vi.fn(),
      health: vi.fn(),
      listWorkflows: vi.fn(),
      listProviders: vi.fn(),
      createWorkflow: vi.fn(),
      startRun: vi.fn(),
      getWorkflow: vi.fn(),
      deleteWorkflow: vi.fn(),
      getRun: vi.fn(),
      getRunEvents: vi.fn(),
      fetchExport: vi.fn(),
      exportUrl: vi.fn((id: string, format: string) => `/api/runs/${id}/export.${format}`),
      decideApproval: vi.fn(),
    },
  }
})

const mockedApi = vi.mocked(api)

const HEALTHY: Health = {
  status: 'ok',
  version: '0.2.0',
  checks: { database: { ok: true, detail: 'connection established' } },
}

const DEGRADED: Health = {
  status: 'degraded',
  version: '0.2.0',
  checks: { database: { ok: false, detail: 'ConnectionRefusedError' } },
}

const USER = { id: 'u1', name: 'Administrator', email: 'admin@auron.local' }

const PROVIDER = {
  id: 'p1',
  provider_type: 'openai' as const,
  display_name: 'KOAMISHIN',
  base_url: 'https://api.example.test/v1',
  model_name: 'auto/best-chat',
  api_key_masked: 'sk-…abcd',
  configuration_json: {},
  is_enabled: true,
  is_default: true,
  last_test_at: '2026-01-01T09:00:00Z',
  last_test_ok: true,
  last_test_error: null,
  last_test_capabilities: null,
  fallback_eligible: true,
  fallback_ineligible_reason: null,
  created_at: '2026-01-01T09:00:00Z',
  updated_at: '2026-01-01T09:00:00Z',
}

const NOW = new Date().toISOString()

const WORKFLOW: Workflow = {
  id: 'w1',
  title: 'Computer networking',
  objective: 'Explain how TCP congestion control works.',
  instructions: null,
  status: 'completed',
  primary_provider_id: 'p1',
  fallback_provider_id: null,
  created_at: NOW,
  updated_at: NOW,
}

const RUN_SUMMARY: WorkflowDetail['runs'][number] = {
  id: 'r1',
  workflow_id: 'w1',
  run_number: 1,
  trigger: 'initial',
  status: 'completed',
  budgets_json: { max_steps: 12 },
  fallback_used: false,
  tokens_in: 36000,
  tokens_out: 601,
  error_code: null,
  error_message: null,
  created_at: NOW,
  started_at: NOW,
  completed_at: NOW,
  cancel_requested_at: null,
  request_text: null,
}

const WORKFLOW_DETAIL: WorkflowDetail = { ...WORKFLOW, runs: [RUN_SUMMARY] }

const RUN: RunDetail = {
  ...RUN_SUMMARY,
  plan_json: { steps: ['orchestrator', 'research', 'writer'] },
  final_output: '# Answer\n\nCongestion control keeps the network stable [S1].',
  steps: [],
  sources: [
    {
      source_id: 'S1',
      title: 'TCP congestion control explained',
      url: 'https://example.org/tcp',
      content_hash: 'a'.repeat(64),
      source_metadata_json: {
        host: 'example.org',
        characters: 420,
        truncated: false,
        preview:
          'Congestion control keeps the network stable by adapting the send rate to the capacity it observes.',
        retrieved_at: NOW,
      },
      retrieved_at: NOW,
    },
  ],
  findings: [],
  reviews: [],
  approvals: [],
  awaiting_approval: false,
  warnings: [],
}

beforeEach(() => {
  vi.clearAllMocks()
  // The workspace reads its view from the address bar; a hash left behind by the previous
  // test would open a conversation this one never asked for.
  window.history.replaceState(null, '', '/')
  Object.defineProperty(URL, 'createObjectURL', {
    configurable: true,
    value: vi.fn(() => 'blob:artifact'),
  })
  Object.defineProperty(URL, 'revokeObjectURL', {
    configurable: true,
    value: vi.fn(),
  })
  mockedApi.health.mockResolvedValue(HEALTHY)
  mockedApi.listProviders.mockResolvedValue([PROVIDER])
  // The dashboard asks for the list on mount; default to the honest empty state.
  mockedApi.listWorkflows.mockResolvedValue({ items: [], next_cursor: null })
  mockedApi.getWorkflow.mockResolvedValue(WORKFLOW_DETAIL)
  mockedApi.getRun.mockResolvedValue(RUN)
  mockedApi.getRunEvents.mockResolvedValue([])
})

describe('App routing', () => {
  it('shows the login page when there is no session', async () => {
    mockedApi.me.mockRejectedValue(new ApiError(401, 'unauthenticated', 'Authentication required'))

    render(<App />)

    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeTruthy()
    expect(screen.queryByText('What should we work through?')).toBeNull()
  })

  it('opens a conversation from a shared link', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listWorkflows.mockResolvedValue({ items: [WORKFLOW], next_cursor: null })
    window.location.hash = '#/chat/w1'

    render(<App />)

    expect(await screen.findByText(WORKFLOW.objective)).toBeTruthy()
    await waitFor(() => expect(document.title).toBe('Computer networking · Auron'))
  })

  it('writes the open conversation into the address bar', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listWorkflows.mockResolvedValue({ items: [WORKFLOW], next_cursor: null })

    render(<App />)

    fireEvent.click(await screen.findByRole('button', { name: /^Computer networking/ }))
    await waitFor(() => expect(window.location.hash).toBe('#/chat/w1'))
  })

  it('opens the full record from a link and returns to its conversation', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listWorkflows.mockResolvedValue({ items: [WORKFLOW], next_cursor: null })
    window.location.hash = '#/record/w1'

    render(<App />)

    const back = await screen.findByRole('button', { name: '← Back to conversation' })
    expect(window.location.hash).toBe('#/record/w1')
    fireEvent.click(back)
    await waitFor(() => expect(window.location.hash).toBe('#/chat/w1'))
  })

  it('follows the address bar when the reader navigates by history', async () => {
    mockedApi.me.mockResolvedValue(USER)

    render(<App />)

    expect(await screen.findByText('What should we work through?')).toBeTruthy()
    window.location.hash = '#/providers'
    expect(await screen.findByRole('heading', { name: 'Model providers' })).toBeTruthy()
  })

  it('shows the chat dashboard and the conversation sidebar when a session exists', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listWorkflows.mockResolvedValue({ items: [WORKFLOW], next_cursor: null })

    render(<App />)

    expect(await screen.findByText('What should we work through?')).toBeTruthy()
    // The workflow list is the sidebar's conversation history.
    expect(await screen.findByRole('button', { name: /^Computer networking/ })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Sign in' })).toBeNull()
  })
})

describe('DashboardPage', () => {
  it('reports a healthy system with the database check detail', async () => {
    mockedApi.me.mockResolvedValue(USER)

    render(<App />)

    expect(await screen.findByText('Healthy')).toBeTruthy()
    expect(screen.getByText(/connection established/)).toBeTruthy()
    expect(screen.getByText('0.2.0')).toBeTruthy()
  })

  it('reports a degraded system rather than claiming success', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.health.mockResolvedValue(DEGRADED)

    render(<App />)

    expect(await screen.findByText('Degraded')).toBeTruthy()
    expect(screen.getByText(/ConnectionRefusedError/)).toBeTruthy()
  })

  it('surfaces a health request failure', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.health.mockRejectedValue(new ApiError(0, 'network_error', 'Cannot reach the Auron API.'))

    render(<App />)

    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('Cannot reach the Auron API.')
  })

  it('warns when the configured provider failed its last test', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listProviders.mockResolvedValue([{ ...PROVIDER, last_test_ok: false }])

    render(<App />)

    expect(await screen.findByText(/last connection test .* failed/i)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Check provider' })).toBeTruthy()
  })

  it('shows honest empty states instead of placeholder data', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listProviders.mockResolvedValue([])

    render(<App />)

    expect(await screen.findByText(/No provider is configured yet/)).toBeTruthy()
    expect(await screen.findByText(/No conversations yet/)).toBeTruthy()
    expect(screen.getByText('What should we work through?')).toBeTruthy()
  })

  it('opens a conversation from the sidebar and shows the run as chat turns', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listWorkflows.mockResolvedValue({ items: [WORKFLOW], next_cursor: null })

    render(<App />)

    fireEvent.click(await screen.findByRole('button', { name: /^Computer networking/ }))

    await waitFor(() => expect(mockedApi.getWorkflow).toHaveBeenCalledWith('w1'))
    // The reader's own task is the user turn; the run's draft is the assistant turn.
    expect(await screen.findByText(WORKFLOW.objective)).toBeTruthy()
    expect(
      await screen.findByRole('heading', { level: 1, name: 'Answer' }),
    ).toBeTruthy()
    expect(screen.getAllByText(/Congestion control keeps the network stable/).length).toBeGreaterThan(0)
    // The title appears in the sources strip and in the research step of the work log.
    expect(screen.getAllByText('TCP congestion control explained').length).toBeGreaterThan(0)
    expect(screen.getAllByRole('button', { name: 'Full record' }).length).toBeGreaterThan(0)
    expect(await screen.findByText('Take this answer with you?')).toBeTruthy()
  })

  it('shows every turn of a conversation, oldest first', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listWorkflows.mockResolvedValue({ items: [WORKFLOW], next_cursor: null })
    const followUp = {
      ...RUN_SUMMARY,
      id: 'r2',
      run_number: 2,
      trigger: 'manual',
      request_text: 'What about bufferbloat?',
    }
    mockedApi.getWorkflow.mockResolvedValue({ ...WORKFLOW, runs: [followUp, RUN_SUMMARY] })
    mockedApi.getRun.mockImplementation(async (id: string) =>
      id === 'r2'
        ? {
            ...RUN,
            ...followUp,
            final_output: '# Follow-up\n\nBufferbloat is queue delay in the uplink [S1].',
          }
        : RUN,
    )

    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: /^Computer networking/ }))

    // Both questions, in the order they were asked, and both answers under them.
    const firstQuestion = await screen.findByText(WORKFLOW.objective)
    const secondQuestion = await screen.findByText('What about bufferbloat?')
    expect(
      firstQuestion.compareDocumentPosition(secondQuestion) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
    const firstAnswer = await screen.findByRole('heading', { level: 1, name: 'Answer' })
    const secondAnswer = await screen.findByRole('heading', { level: 1, name: 'Follow-up' })
    expect(
      firstAnswer.compareDocumentPosition(secondAnswer) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()

    // Only the newest turn offers to run again or take the answer with you; the earlier
    // turns are history, not a second live run.
    const runAgain = screen.getByRole('button', { name: /Run again/ })
    expect(screen.getAllByText('Take this answer with you?')).toHaveLength(1)

    // Retrying a follow-up re-sends that turn's request_text rather than Turn 1.
    mockedApi.startRun.mockResolvedValue({
      run: { ...RUN_SUMMARY, id: 'r3', run_number: 3, request_text: 'What about bufferbloat?' },
      created: true,
    })
    fireEvent.click(runAgain)
    await waitFor(() => expect(mockedApi.startRun).toHaveBeenCalledTimes(1))
    expect(mockedApi.startRun.mock.calls[0][2]).toBe('What about bufferbloat?')
  })

  it('says so when an earlier turn cannot be loaded', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listWorkflows.mockResolvedValue({ items: [WORKFLOW], next_cursor: null })
    const followUp = {
      ...RUN_SUMMARY,
      id: 'r2',
      run_number: 2,
      trigger: 'manual',
      request_text: 'What about bufferbloat?',
    }
    mockedApi.getWorkflow.mockResolvedValue({ ...WORKFLOW, runs: [followUp, RUN_SUMMARY] })
    mockedApi.getRun.mockImplementation(async (id: string) => {
      if (id === 'r1') throw new Error('earlier turn unavailable')
      return { ...RUN, ...followUp, final_output: '# Follow-up\n\nQueue delay.' }
    })

    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: /^Computer networking/ }))

    expect(await screen.findByText(/could not be loaded here/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Open the full record' })).toBeTruthy()
    // The newest answer is unaffected by the unreadable turn behind it.
    expect(await screen.findByRole('heading', { level: 1, name: 'Follow-up' })).toBeTruthy()
  })

  it('generates a document from the answer and previews the file', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listWorkflows.mockResolvedValue({ items: [WORKFLOW], next_cursor: null })
    mockedApi.fetchExport.mockResolvedValue({
      blob: new Blob(['word bytes'], {
        type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      }),
      filename: 'auron-computer-networking-run1.docx',
    })

    render(<App />)

    fireEvent.click(await screen.findByRole('button', { name: /^Computer networking/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Word' }))

    await waitFor(() =>
      expect(mockedApi.fetchExport).toHaveBeenCalledWith('r1', 'docx'),
    )

    const preview = await screen.findByRole('dialog', { name: 'Document preview' })
    expect(
      within(preview).getByText('auron-computer-networking-run1.docx'),
    ).toBeTruthy()
    const download = within(preview).getByRole('link', { name: 'Download Word' })
    expect(download.getAttribute('href')).toBe('blob:artifact')
    expect(download.getAttribute('download')).toBe('auron-computer-networking-run1.docx')
  })

  it('keeps the conversation\'s sources and usage in a rail beside it', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listWorkflows.mockResolvedValue({ items: [WORKFLOW], next_cursor: null })

    render(<App />)

    fireEvent.click(await screen.findByRole('button', { name: /^Computer networking/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Sources & usage' }))

    const rail = await screen.findByRole('complementary', { name: 'Sources and usage' })
    expect(await within(rail).findByText('TCP congestion control explained')).toBeTruthy()

    fireEvent.click(
      within(rail).getByRole('button', { name: /TCP congestion control explained/ }),
    )
    const preview = await screen.findByRole('dialog', { name: 'Source preview' })
    fireEvent.click(within(preview).getByRole('button', { name: 'Close source preview' }))

    expect(screen.getByRole('complementary', { name: 'Sources and usage' })).toBeTruthy()
  })

  it('opens the retrieved excerpt in the source preview', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listWorkflows.mockResolvedValue({ items: [WORKFLOW], next_cursor: null })

    render(<App />)

    fireEvent.click(await screen.findByRole('button', { name: /^Computer networking/ }))

    const source = await screen.findByRole('button', {
      name: 'Preview S1: TCP congestion control explained',
    })
    fireEvent.click(source)

    const preview = await screen.findByRole('dialog', { name: 'Source preview' })
    expect(
      within(preview).getByRole('heading', { name: 'TCP congestion control explained' }),
    ).toBeTruthy()
    expect(
      within(preview).getByText(/Congestion control keeps the network stable/),
    ).toBeTruthy()
    expect(within(preview).getByText(/420 characters read/)).toBeTruthy()

    fireEvent.click(within(preview).getByRole('button', { name: 'Close source preview' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it('sends a message by creating a workflow and starting its run', async () => {
    mockedApi.me.mockResolvedValue(USER)
    const task = 'Computer programming Java'
    const created: Workflow = {
      ...WORKFLOW,
      id: 'w-new',
      title: task,
      objective: task,
      status: 'draft',
      created_at: NOW,
      updated_at: NOW,
    }
    mockedApi.createWorkflow.mockResolvedValue(created)
    mockedApi.getWorkflow.mockResolvedValue({ ...created, runs: [] })
    mockedApi.startRun.mockResolvedValue({
      run: { ...RUN_SUMMARY, id: 'r-new', workflow_id: 'w-new', status: 'planning' },
      created: true,
    })
    mockedApi.getRun.mockResolvedValue({
      ...RUN,
      id: 'r-new',
      workflow_id: 'w-new',
      status: 'planning',
      final_output: null,
      steps: [],
      sources: [],
    })

    render(<App />)

    fireEvent.change(await screen.findByLabelText('Message Auron'), {
      target: { value: task },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Send message' }))

    await waitFor(() => expect(mockedApi.createWorkflow).toHaveBeenCalledTimes(1))
    expect(mockedApi.createWorkflow.mock.calls[0][0]).toEqual({
      title: task,
      objective: task,
    })

    await waitFor(() => expect(mockedApi.startRun).toHaveBeenCalledTimes(1))
    expect(mockedApi.startRun.mock.calls[0][0]).toBe('w-new')
    // A UUID, because the server rejects a missing or empty idempotency key outright.
    expect(mockedApi.startRun.mock.calls[0][1]).toMatch(/^[0-9a-f-]{36}$/)
  })

  it('omits objective for short greetings like "hello" so backend validation passes', async () => {
    const task = 'hello'
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listWorkflows.mockResolvedValue({ items: [], next_cursor: null })
    mockedApi.listProviders.mockResolvedValue([PROVIDER])
    const created: Workflow = {
      ...WORKFLOW,
      id: 'w-hello',
      title: task,
      objective: task,
      status: 'draft',
      created_at: NOW,
      updated_at: NOW,
    }
    mockedApi.createWorkflow.mockResolvedValue(created)
    mockedApi.getWorkflow.mockResolvedValue({ ...created, runs: [] })
    mockedApi.startRun.mockResolvedValue({
      run: { ...RUN_SUMMARY, id: 'r-hello', workflow_id: 'w-hello', status: 'planning' },
      created: true,
    })
    mockedApi.getRun.mockResolvedValue({
      ...RUN,
      id: 'r-hello',
      workflow_id: 'w-hello',
      status: 'planning',
      final_output: null,
      steps: [],
      sources: [],
    })

    render(<App />)

    fireEvent.change(await screen.findByLabelText('Message Auron'), {
      target: { value: task },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Send message' }))

    await waitFor(() => expect(mockedApi.createWorkflow).toHaveBeenCalledTimes(1))
    expect(mockedApi.createWorkflow.mock.calls[0][0]).toEqual({ title: task })
    await waitFor(() => expect(mockedApi.startRun).toHaveBeenCalledTimes(1))
  })

  it('shows a floating Latest button when scrolled up and jumps back to the bottom', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listWorkflows.mockResolvedValue({ items: [WORKFLOW], next_cursor: null })
    mockedApi.getWorkflow.mockResolvedValue({ ...WORKFLOW, runs: [RUN_SUMMARY] })
    mockedApi.getRun.mockResolvedValue(RUN)
    mockedApi.listProviders.mockResolvedValue([PROVIDER])

    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: /^Computer networking/ }))
    const answerHeading = await screen.findByRole('heading', { level: 1, name: 'Answer' })

    const scroller = answerHeading.closest('.chat-scroll') as HTMLDivElement
    expect(scroller).toBeTruthy()
    Object.defineProperty(scroller, 'scrollHeight', { value: 1200, configurable: true })
    Object.defineProperty(scroller, 'clientHeight', { value: 400, configurable: true })
    Object.defineProperty(scroller, 'scrollTop', { value: 100, writable: true, configurable: true })
    fireEvent.scroll(scroller)

    const jump = await screen.findByRole('button', { name: 'Scroll to latest message' })
    fireEvent.click(jump)
    expect(scroller.scrollTop).toBe(1200)
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: 'Scroll to latest message' })).toBeNull(),
    )
  })

  it('hides the export card and delivered pill on short casual greetings', async () => {
    const greetingWorkflow: Workflow = {
      ...WORKFLOW,
      id: 'w-greet',
      title: 'hello',
      objective: 'hello',
      status: 'completed',
    }
    const greetingRun = {
      ...RUN,
      id: 'r-greet',
      workflow_id: 'w-greet',
      status: 'completed' as const,
      final_output: "Hey there! How's it going? Let me know what you're curious about today.",
      sources: [],
    }
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listWorkflows.mockResolvedValue({ items: [greetingWorkflow], next_cursor: null })
    mockedApi.getWorkflow.mockResolvedValue({
      ...greetingWorkflow,
      runs: [{ ...RUN_SUMMARY, id: 'r-greet', workflow_id: 'w-greet', status: 'completed' }],
    })
    mockedApi.getRun.mockResolvedValue(greetingRun)
    mockedApi.listProviders.mockResolvedValue([PROVIDER])

    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: /^hello/ }))

    expect(await screen.findByText(/Hey there! How's it going/)).toBeTruthy()
    expect(screen.queryByText('Take this answer with you?')).toBeNull()
    expect(screen.getByRole('button', { name: 'Copy answer' })).toBeTruthy()
  })

  it('asks for a human decision inside the conversation', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listWorkflows.mockResolvedValue({
      items: [{ ...WORKFLOW, status: 'awaiting_approval' }],
      next_cursor: null,
    })
    mockedApi.getWorkflow.mockResolvedValue({
      ...WORKFLOW_DETAIL,
      status: 'awaiting_approval',
      runs: [{ ...RUN_SUMMARY, status: 'awaiting_approval' }],
    })
    mockedApi.getRun.mockResolvedValue({
      ...RUN,
      status: 'awaiting_approval',
      awaiting_approval: true,
    })
    mockedApi.decideApproval.mockResolvedValue({ run: RUN, recorded: true })

    render(<App />)

    fireEvent.click(await screen.findByRole('button', { name: /^Computer networking/ }))

    expect(await screen.findByText('Your decision is required')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Note'), {
      target: { value: 'Name the source you could not cite.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Request revision' }))

    await waitFor(() => {
      expect(mockedApi.decideApproval).toHaveBeenCalledWith(
        'r1',
        'revise',
        'Name the source you could not cite.',
        null,
      )
    })
  })

  it('deletes a conversation from the sidebar after confirmation', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listWorkflows.mockResolvedValue({ items: [WORKFLOW], next_cursor: null })
    mockedApi.deleteWorkflow.mockResolvedValue(undefined)

    render(<App />)

    fireEvent.click(await screen.findByRole('button', { name: 'Delete Computer networking' }))
    expect(await screen.findByText('Delete this conversation?')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Delete' }))

    await waitFor(() => expect(mockedApi.deleteWorkflow).toHaveBeenCalledWith('w1'))
    expect(screen.queryByRole('button', { name: /^Computer networking/ })).toBeNull()
  })

  it('keeps a conversation and explains why when deletion is refused', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listWorkflows.mockResolvedValue({ items: [WORKFLOW], next_cursor: null })
    mockedApi.deleteWorkflow.mockRejectedValue(
      new ApiError(
        409,
        'conflict',
        'This conversation has a run in progress. Cancel it before deleting.',
      ),
    )

    render(<App />)

    fireEvent.click(await screen.findByRole('button', { name: 'Delete Computer networking' }))
    fireEvent.click(screen.getByRole('button', { name: 'Delete' }))

    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('Cancel it before deleting')
    expect(screen.getByRole('button', { name: /^Computer networking/ })).toBeTruthy()
  })

  it('filters the conversation list by title or objective', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listWorkflows.mockResolvedValue({ items: [WORKFLOW], next_cursor: null })

    render(<App />)

    await screen.findByRole('button', { name: /^Computer networking/ })
    fireEvent.change(screen.getByLabelText('Search conversations'), {
      target: { value: 'nitrate' },
    })

    expect(await screen.findByText(/No conversations match/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: /^Computer networking/ })).toBeNull()
  })

  it('toggles the desktop sidebar with the hide and show buttons', async () => {
    mockedApi.me.mockResolvedValue(USER)
    mockedApi.listWorkflows.mockResolvedValue({ items: [WORKFLOW], next_cursor: null })

    render(<App />)

    const hideButton = await screen.findByRole('button', { name: 'Hide sidebar' })
    fireEvent.click(hideButton)

    const showButton = await screen.findByRole('button', { name: 'Show sidebar' })
    fireEvent.click(showButton)

    expect(await screen.findByRole('button', { name: 'Hide sidebar' })).toBeTruthy()
  })
})
