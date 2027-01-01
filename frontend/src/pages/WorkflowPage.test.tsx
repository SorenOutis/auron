import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../lib/api'
import type { RunDetail, RunEvent, WorkflowDetail } from '../lib/api'
import { subscribeToRun } from '../lib/events'
import type { RunStreamHandlers } from '../lib/events'
import { WorkflowPage } from './WorkflowPage'

vi.mock('../lib/api', async () => {
  const actual = await vi.importActual<typeof import('../lib/api')>('./../lib/api')
  return {
    ...actual,
    api: {
      getWorkflow: vi.fn(),
      getRun: vi.fn(),
      getRunEvents: vi.fn(),
      startRun: vi.fn(),
      cancelRun: vi.fn(),
      decideApproval: vi.fn(),
      // A pure URL builder, so the mock keeps the real implementation.
      exportUrl: (id: string, format: string) => `/api/runs/${id}/export?format=${format}`,
    },
  }
})

// The stream is mocked at the module boundary: jsdom has no EventSource, and a test
// wants to decide exactly which events arrive and when.
vi.mock('../lib/events', async () => {
  const actual = await vi.importActual<typeof import('../lib/events')>('../lib/events')
  return { ...actual, subscribeToRun: vi.fn(() => () => {}) }
})

const mockedApi = vi.mocked(api)
const mockedSubscribe = vi.mocked(subscribeToRun)

const WORKFLOW: WorkflowDetail = {
  id: 'w1',
  title: "Nitrate in Riverdale's water",
  objective: 'Explain nitrate levels in Riverdale and what drives them.',
  instructions: null,
  status: 'completed',
  primary_provider_id: 'p1',
  fallback_provider_id: 'p2',
  created_at: '2026-01-01T10:00:00Z',
  updated_at: '2026-01-01T10:04:00Z',
  runs: [
    {
      id: 'r1',
      workflow_id: 'w1',
      run_number: 1,
      trigger: 'initial',
      status: 'completed',
      budgets_json: { max_steps: 12 },
      fallback_used: false,
      tokens_in: 900,
      tokens_out: 400,
      error_code: null,
      error_message: null,
      created_at: '2026-01-01T10:00:00Z',
      started_at: '2026-01-01T10:00:01Z',
      completed_at: '2026-01-01T10:00:31Z',
      cancel_requested_at: null,
      request_text: null,
    },
  ],
}

const EVENT: RunEvent = {
  id: 12,
  type: 'step.completed',
  message: 'researcher finished',
  step_id: 's2',
  created_at: '2026-01-01T10:00:05Z',
  data: { step_key: 'research', model: 'gpt-4o-mini', source_count: 4 },
}

const RUN: RunDetail = {
  ...WORKFLOW.runs[0],
  plan_json: { objective_restated: 'Explain nitrate.' },
  final_output: "# Nitrate\n\nAverage nitrate was 4.1 mg/L [S1].",
  steps: [
    {
      id: 's1',
      step_key: 'orchestrator',
      agent_name: 'orchestrator',
      agent_version: 'v1',
      status: 'completed',
      attempt: 1,
      provider_config_id: 'p1',
      provider_type: 'openai',
      model_name: 'gpt-4o-mini',
      tokens_in: 300,
      tokens_out: 100,
      latency_ms: 900,
      fallback_triggered: false,
      fallback_reason: null,
      error_code: null,
      error_message: null,
      started_at: '2026-01-01T10:00:01Z',
      completed_at: '2026-01-01T10:00:02Z',
      output_json: { warnings: [] },
    },
    {
      id: 's2',
      step_key: 'research',
      agent_name: 'researcher',
      agent_version: 'v1',
      status: 'completed',
      attempt: 1,
      provider_config_id: 'p1',
      provider_type: 'openai',
      model_name: 'gpt-4o-mini',
      tokens_in: 400,
      tokens_out: 200,
      latency_ms: 2100,
      fallback_triggered: false,
      fallback_reason: null,
      error_code: null,
      error_message: null,
      started_at: '2026-01-01T10:00:02Z',
      completed_at: '2026-01-01T10:00:05Z',
      output_json: { warnings: [] },
    },
  ],
  sources: [
    {
      source_id: 'S1',
      title: 'Riverdale water quality report 2025',
      url: 'https://example.org/report',
      content_hash: 'a'.repeat(64),
      source_metadata_json: { characters: 200 },
      retrieved_at: '2026-01-01T10:00:03Z',
    },
  ],
  findings: [],
  reviews: [
    {
      round: 0,
      verdict: 'approve',
      reviewer_agent: 'reviewer',
      feedback: [],
      created_at: '2026-01-01T10:00:04Z',
    },
  ],
  approvals: [],
  awaiting_approval: false,
  warnings: [],
}

beforeEach(() => {
  vi.clearAllMocks()
  mockedApi.getWorkflow.mockResolvedValue(WORKFLOW)
  mockedApi.getRun.mockResolvedValue(RUN)
  mockedApi.getRunEvents.mockResolvedValue([])
  mockedSubscribe.mockReturnValue(() => {})
})

describe('WorkflowPage', () => {
  it('shows which model produced each step', async () => {
    render(<WorkflowPage workflowId="w1" />)

    expect(await screen.findByText("Nitrate in Riverdale's water")).toBeTruthy()
    expect(screen.getAllByText('gpt-4o-mini')).toHaveLength(2)
    expect(screen.getAllByText('openai')).toHaveLength(2)
    expect(screen.getByText('orchestrator')).toBeTruthy()
    expect(screen.getByText('research')).toBeTruthy()
  })

  it('lists the retrieved sources with their labels', async () => {
    render(<WorkflowPage workflowId="w1" />)

    // The list lives inside the research node of the activity timeline, where a reader
    // watching the run would look for it, rather than in a section of its own.
    expect(await screen.findByText(/sources · 1 retrieved/i)).toBeTruthy()
    expect(screen.getByText('S1')).toBeTruthy()
    expect(screen.getByText('Riverdale water quality report 2025')).toBeTruthy()
    expect(screen.getByText('example.org')).toBeTruthy()
  })

  it('renders the deliverable with its citation markers', async () => {
    render(<WorkflowPage workflowId="w1" />)

    // The markdown renderer splits the paragraph around the citation, so the assertion
    // is on the rendered parts rather than on one contiguous string.
    expect(await screen.findByText(/Average nitrate was 4\.1 mg\/L/)).toBeTruthy()
    expect(screen.getByRole('heading', { level: 1, name: 'Nitrate' })).toBeTruthy()
    expect(screen.getByText('[S1]')).toBeTruthy()
  })

  it('calls a parked draft a draft, not a deliverable', async () => {
    // `final_output` holds the writer's draft as soon as it exists, so a run waiting at
    // the gate has text there. Labelling it "Deliverable" would tell the reader the work
    // is finished at the exact moment they are being asked to judge it.
    mockedApi.getRun.mockResolvedValue({
      ...RUN,
      status: 'awaiting_approval',
      awaiting_approval: true,
    })

    render(<WorkflowPage workflowId="w1" />)

    expect(await screen.findByText(/Draft — awaiting your decision/)).toBeTruthy()
    expect(screen.queryByText('Deliverable')).toBeNull()
  })

  it('calls an unfinished draft a draft too', async () => {
    mockedApi.getRun.mockResolvedValue({ ...RUN, status: 'fact_checking' })

    render(<WorkflowPage workflowId="w1" />)

    expect(await screen.findByText('Draft so far')).toBeTruthy()
    expect(screen.queryByText('Deliverable')).toBeNull()
  })

  it('reports a failed run with its error code and message', async () => {
    mockedApi.getRun.mockResolvedValue({
      ...RUN,
      status: 'failed',
      error_code: 'search_unavailable',
      error_message: 'TAVILY_API_KEY is not set',
      steps: [{ ...RUN.steps[0], status: 'failed', error_code: 'search_unavailable' }],
    })

    render(<WorkflowPage workflowId="w1" />)

    expect(await screen.findByText(/Run failed · search_unavailable/)).toBeTruthy()
    expect(screen.getByText('TAVILY_API_KEY is not set')).toBeTruthy()
  })

  it('surfaces a fallback switch rather than hiding it', async () => {
    mockedApi.getRun.mockResolvedValue({
      ...RUN,
      fallback_used: true,
      steps: [
        {
          ...RUN.steps[0],
          fallback_triggered: true,
          fallback_reason: 'openai:gpt-4o-mini failed with connection; ollama:llama3 answered',
        },
      ],
    })

    render(<WorkflowPage workflowId="w1" />)

    expect(await screen.findByText('fallback used')).toBeTruthy()
    expect(
      screen.getByText(/failed with connection; ollama:llama3 answered/),
    ).toBeTruthy()
  })

  it('starts a run with an idempotency key', async () => {
    mockedApi.getWorkflow.mockResolvedValue({ ...WORKFLOW, status: 'draft', runs: [] })
    mockedApi.startRun.mockResolvedValue({
      run: { ...WORKFLOW.runs[0], status: 'planning' },
      created: true,
    })
    mockedApi.getRun.mockResolvedValue({ ...RUN, status: 'planning' })

    render(<WorkflowPage workflowId="w1" />)

    fireEvent.click(await screen.findByRole('button', { name: 'Start run' }))

    await waitFor(() => expect(mockedApi.startRun).toHaveBeenCalledTimes(1))
    const [, key] = mockedApi.startRun.mock.calls[0]
    // A UUID, because the server rejects a missing or empty key outright.
    expect(key).toMatch(/^[0-9a-f-]{36}$/)
  })

  it('offers cancellation only while a run is in flight', async () => {
    mockedApi.getRun.mockResolvedValue({ ...RUN, status: 'researching' })
    mockedApi.cancelRun.mockResolvedValue({
      run: { ...WORKFLOW.runs[0], status: 'researching' },
      cancellation_requested: true,
    })

    render(<WorkflowPage workflowId="w1" />)

    const cancel = await screen.findByRole('button', { name: 'Cancel run' })
    fireEvent.click(cancel)

    await waitFor(() => expect(mockedApi.cancelRun).toHaveBeenCalledWith('r1'))
  })

  it('does not offer cancellation once the run is terminal', async () => {
    render(<WorkflowPage workflowId="w1" />)

    // "completed" also appears in each step's status cell, so waiting on the title is
    // the unambiguous signal that the run has loaded.
    await screen.findByText("Nitrate in Riverdale's water")
    expect(screen.queryByRole('button', { name: 'Cancel run' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Run again' })).toBeTruthy()
  })
  it('shows the recorded event log for a finished run', async () => {
    mockedApi.getRunEvents.mockResolvedValue([EVENT])

    render(<WorkflowPage workflowId="w1" />)

    expect(await screen.findByText('Recorded activity')).toBeTruthy()
    // The log arrives with its own fetch, so it is awaited: the timeline above it can
    // render from the run's sources before a single event has been read back.
    expect(await screen.findByText('step.completed')).toBeTruthy()
    expect(screen.getByText('researcher finished')).toBeTruthy()
    // The tool/model detail is the reason the log exists, not just the event name.
    expect(screen.getByText(/gpt-4o-mini · 4 sources/)).toBeTruthy()
    expect(mockedApi.getRunEvents).toHaveBeenCalledWith('r1')
  })

  it('appends live events while the run is in flight', async () => {
    mockedApi.getRun.mockResolvedValue({ ...RUN, status: 'researching' })
    let handlers: RunStreamHandlers | undefined
    mockedSubscribe.mockImplementation((_runId, passed) => {
      handlers = passed
      return () => {}
    })

    render(<WorkflowPage workflowId="w1" />)

    await waitFor(() => expect(mockedSubscribe).toHaveBeenCalled())
    expect(mockedSubscribe.mock.calls[0][0]).toBe('r1')
    handlers?.onOpen?.()
    expect(await screen.findByText('live')).toBeTruthy()

    handlers?.onEvent({ ...EVENT, id: 99, message: 'writer started', type: 'step.started' })

    expect(await screen.findByText('writer started')).toBeTruthy()
    expect(screen.getByText('step.started')).toBeTruthy()
  })

  it('refetches the run record when the stream reports a terminal event', async () => {
    mockedApi.getRun.mockResolvedValue({ ...RUN, status: 'writing' })
    let handlers: RunStreamHandlers | undefined
    mockedSubscribe.mockImplementation((_runId, passed) => {
      handlers = passed
      return () => {}
    })

    render(<WorkflowPage workflowId="w1" />)
    await waitFor(() => expect(mockedSubscribe).toHaveBeenCalled())
    expect(mockedApi.getRun).toHaveBeenCalledTimes(1)

    // Streaming is advisory: the terminal event must trigger an authoritative refetch
    // rather than being trusted as the final state.
    handlers?.onEvent({
      ...EVENT,
      id: 100,
      type: 'run.completed',
      message: 'run completed',
      data: { status: 'completed' },
    })

    await waitFor(() => expect(mockedApi.getRun).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(mockedApi.getWorkflow).toHaveBeenCalledTimes(2))
  })

  it('refetches when a run finishes with findings, not only on a clean finish', async () => {
    // `completed_with_findings` is the most common honest outcome. It used to be missing
    // from the terminal list, so the most likely ending left the page claiming "live".
    mockedApi.getRun.mockResolvedValue({ ...RUN, status: 'writing' })
    let handlers: RunStreamHandlers | undefined
    mockedSubscribe.mockImplementation((_runId, passed) => {
      handlers = passed
      return () => {}
    })

    render(<WorkflowPage workflowId="w1" />)
    await waitFor(() => expect(mockedSubscribe).toHaveBeenCalled())

    handlers?.onEvent({
      ...EVENT,
      id: 101,
      type: 'run.completed_with_findings',
      message: 'run completed with findings',
      data: { status: 'completed_with_findings' },
    })

    await waitFor(() => expect(mockedApi.getRun).toHaveBeenCalledTimes(2))
  })

  it('shows progress against the planned steps, not an invented percentage', async () => {
    mockedApi.getRunEvents.mockResolvedValue([
      {
        ...EVENT,
        id: 1,
        type: 'plan.created',
        message: 'the orchestrator planned the task',
        data: { steps: ['orchestrator', 'research', 'writer'] },
      },
    ])

    render(<WorkflowPage workflowId="w1" />)

    // Three planned, two recorded and completed: the denominator comes from the plan,
    // so a masked or added branch changes the number rather than the percentage.
    expect(await screen.findByText('2 of 3')).toBeTruthy()

    const bar = screen.getByRole('progressbar', { name: 'Run progress' })
    expect(bar.getAttribute('aria-valuenow')).toBe('2')
    expect(bar.getAttribute('aria-valuemax')).toBe('3')
    expect(bar.getAttribute('aria-valuetext')).toBe('2 of 3 planned steps finished')
  })

  it('offers every export format for a finished run', async () => {
    render(<WorkflowPage workflowId="w1" />)

    const expected: [string, string][] = [
      ['Word', 'docx'],
      ['PDF', 'pdf'],
      ['Markdown', 'md'],
      ['Excel', 'xlsx'],
      ['JSON', 'json'],
    ]
    for (const [name, format] of expected) {
      const link = await screen.findByRole('link', { name: new RegExp(`^${name}`) })
      expect(link.getAttribute('href')).toBe(`/api/runs/r1/export?format=${format}`)
    }
  })

  it('opens an earlier run from the history', async () => {
    const earlier = { ...WORKFLOW.runs[0], id: 'r0', run_number: 0, status: 'failed' as const }
    mockedApi.getWorkflow.mockResolvedValue({
      ...WORKFLOW,
      runs: [WORKFLOW.runs[0], earlier],
    })
    mockedApi.getRun.mockImplementation(async (id: string) =>
      id === 'r0'
        ? { ...RUN, id: 'r0', run_number: 0, status: 'failed', error_code: 'provider_connection' }
        : RUN,
    )

    render(<WorkflowPage workflowId="w1" />)

    fireEvent.click(await screen.findByRole('button', { name: 'open run 0' }))

    await waitFor(() => expect(mockedApi.getRun).toHaveBeenCalledWith('r0'))
    expect(await screen.findByText(/Run failed · provider_connection/)).toBeTruthy()
  })

  it('says cancellation was requested while the run is still winding down', async () => {
    mockedApi.getRun.mockResolvedValue({
      ...RUN,
      status: 'researching',
      cancel_requested_at: '2026-01-01T10:00:10Z',
    })

    render(<WorkflowPage workflowId="w1" />)

    expect(await screen.findByText('cancellation requested')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Cancelling…' })).toBeTruthy()
  })
  it('shows the reviewer verdict and its notes per round', async () => {
    mockedApi.getRun.mockResolvedValue({
      ...RUN,
      reviews: [
        {
          round: 0,
          verdict: 'revise' as const,
          reviewer_agent: 'reviewer',
          feedback: ['State explicitly that treatment costs are not covered.'],
          created_at: '2026-01-01T10:00:04Z',
        },
        {
          round: 1,
          verdict: 'approve' as const,
          reviewer_agent: 'reviewer',
          feedback: [],
          created_at: '2026-01-01T10:00:09Z',
        },
      ],
    })

    render(<WorkflowPage workflowId="w1" />)

    expect(await screen.findByText('round 0')).toBeTruthy()
    expect(screen.getByText('revise')).toBeTruthy()
    expect(
      screen.getByText('State explicitly that treatment costs are not covered.'),
    ).toBeTruthy()
    expect(screen.getByText('no changes requested')).toBeTruthy()
  })

  it('reports a finished run that did not clear verification', async () => {
    mockedApi.getRun.mockResolvedValue({
      ...RUN,
      status: 'completed_with_findings',
      findings: [
        {
          kind: 'citation' as const,
          severity: 'high' as const,
          detail: "the draft cites [S7], which is not one of this run's sources",
          claim: '',
          source_ids: ['S7'],
        },
      ],
      reviews: [
        {
          round: 0,
          verdict: 'revise' as const,
          reviewer_agent: 'reviewer',
          feedback: ['resolve the unresolved citation or support problem'],
          created_at: '2026-01-01T10:00:04Z',
        },
      ],
    })

    render(<WorkflowPage workflowId="w1" />)

    expect(await screen.findByText('Delivered with 1 unresolved finding')).toBeTruthy()
    // The severity and the mechanical/probabilistic distinction are words on the page,
    // not tones of colour: a reader who cannot see the colour still gets the judgement.
    expect(screen.getByText('high')).toBeTruthy()
    // The finding's kind is labelled on its own line, separate from the detail.
    expect(screen.getByText(/^citation$/)).toBeTruthy()
    expect(screen.getByText(/not one of this run's sources/)).toBeTruthy()
  })

  it('marks a plain success without a verification warning', async () => {
    render(<WorkflowPage workflowId="w1" />)

    await screen.findByText("Nitrate in Riverdale's water")
    expect(screen.queryByText(/unresolved finding/)).toBeNull()
  })
  it('asks for a decision when a run is parked at the gate', async () => {
    mockedApi.getRun.mockResolvedValue({
      ...RUN,
      status: 'awaiting_approval',
      awaiting_approval: true,
    })

    render(<WorkflowPage workflowId="w1" />)

    expect(await screen.findByText('Approval required')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Approve and deliver' })).toBeTruthy()
    // The header's Run button would 409 while a run is parked, so it is gone rather than
    // disabled: two ember primaries on one screen is also one accent too many.
    expect(screen.queryByRole('button', { name: /Run again|Running/ })).toBeNull()
  })

  it('will not request a revision without a note', async () => {
    mockedApi.getRun.mockResolvedValue({
      ...RUN,
      status: 'awaiting_approval',
      awaiting_approval: true,
    })

    render(<WorkflowPage workflowId="w1" />)

    const revise = await screen.findByRole('button', { name: 'Request revision' })
    expect((revise as HTMLButtonElement).disabled).toBe(true)

    fireEvent.change(screen.getByLabelText('Note'), {
      target: { value: 'Say what the evidence does not cover.' },
    })
    expect((revise as HTMLButtonElement).disabled).toBe(false)
  })

  it('shows the draft hash and preview, and sends the hash with the decision', async () => {
    const hash = 'a'.repeat(64)
    mockedApi.getRun.mockResolvedValue({
      ...RUN,
      status: 'awaiting_approval',
      awaiting_approval: true,
      draft_hash: hash,
      draft_preview: {
        characters: 42,
        words: 7,
        excerpt: '# Draft\n\nA paragraph. [S1]',
        round: 0,
      },
    })
    mockedApi.decideApproval.mockResolvedValue({ run: RUN, recorded: true })
    mockedApi.getWorkflow.mockResolvedValue(WORKFLOW)

    render(<WorkflowPage workflowId="w1" />)

    expect(await screen.findByText(`sha256 ${hash.slice(0, 12)}…`)).toBeTruthy()
    expect(screen.getByText(/7 words/)).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Approve and deliver' }))

    await waitFor(() => {
      expect(mockedApi.decideApproval).toHaveBeenCalledWith('r1', 'approve', '', hash)
    })
  })

  it('shows the delta recorded by a requested revision', async () => {
    mockedApi.getRun.mockResolvedValue({
      ...RUN,
      final_output: '# Nitrate\n\nAverage nitrate was 4.1 mg/L, below the limit.',
      steps: [
        ...RUN.steps,
        {
          ...RUN.steps[1],
          id: 's3',
          step_key: 'writer.r1',
          agent_name: 'writer',
          output_json: {
            revision_diff: {
              from_round: 0,
              to_round: 1,
              added: 1,
              removed: 1,
              truncated: false,
              lines: [
                { kind: 'context', text: '# Nitrate' },
                { kind: 'removed', text: 'Average nitrate was 4.1 mg/L.' },
                { kind: 'added', text: 'Average nitrate was 4.1 mg/L, below the limit.' },
              ],
            },
          },
        },
      ],
      approvals: [
        {
          actor: 'human',
          decision: 'revise',
          note: 'Add the limit.',
          round: 0,
          created_at: '2026-01-01T10:00:20Z',
        },
      ],
    })

    render(<WorkflowPage workflowId="w1" />)

    expect(await screen.findByRole('heading', { name: 'Revision' })).toBeTruthy()
    expect(screen.getByText('What changed in round 1 compared with round 0.')).toBeTruthy()
    expect(screen.getByText('+1')).toBeTruthy()
    expect(screen.getByText('−1')).toBeTruthy()
    expect(screen.getByRole('list', { name: 'Changes in revision round 1' })).toBeTruthy()
    expect(
      screen.getAllByText('Average nitrate was 4.1 mg/L, below the limit.').length,
    ).toBeGreaterThan(0)
  })

  it('sends the decision and the note, then reloads the run', async () => {
    mockedApi.getRun.mockResolvedValue({
      ...RUN,
      status: 'awaiting_approval',
      awaiting_approval: true,
    })
    mockedApi.decideApproval.mockResolvedValue({ run: RUN, recorded: true })
    mockedApi.getWorkflow.mockResolvedValue(WORKFLOW)

    render(<WorkflowPage workflowId="w1" />)

    const before = mockedApi.getRun.mock.calls.length
    fireEvent.change(await screen.findByLabelText('Note'), {
      target: { value: 'Name the source you could not cite.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Reject' }))

    await waitFor(() => {
      expect(mockedApi.decideApproval).toHaveBeenCalledWith(
        'r1',
        'reject',
        'Name the source you could not cite.',
        null,
      )
    })
    // Reloaded rather than assumed: approve and reject finish on the server, a revision
    // only starts there. The count is read rather than pinned, because the page refetches
    // from more than one place (the decision, the refresh, and the stream's terminal
    // event) and pinning it would make this test fail the next time one is added.
    await waitFor(() =>
      expect(mockedApi.getRun.mock.calls.length).toBeGreaterThan(before),
    )
  })

  it('shows the human decision once it has been made', async () => {
    mockedApi.getRun.mockResolvedValue({
      ...RUN,
      approvals: [
        {
          actor: 'human',
          decision: 'approve' as const,
          note: 'Checked the figures myself.',
          round: 0,
          created_at: '2026-01-01T10:00:05Z',
        },
      ],
    })

    render(<WorkflowPage workflowId="w1" />)

    expect(await screen.findByText('Checked the figures myself.')).toBeTruthy()
    // A record reads as a record: the button says "Approve", the log says "approved".
    expect(screen.getByText('approved')).toBeTruthy()
    expect(screen.queryByText('Approval required')).toBeNull()
  })

  it('reloads events and resubscribes when the stream requests resync', async () => {
    const activeRun: RunDetail = {
      ...RUN,
      status: 'researching',
      completed_at: null,
    }
    const activeWorkflow: WorkflowDetail = {
      ...WORKFLOW,
      status: 'researching',
      runs: [{ ...WORKFLOW.runs[0], status: 'researching', completed_at: null }],
    }
    mockedApi.getWorkflow.mockResolvedValue(activeWorkflow)
    mockedApi.getRun.mockResolvedValue(activeRun)
    mockedApi.getRunEvents.mockResolvedValue([EVENT])

    let captured: RunStreamHandlers | null = null
    mockedSubscribe.mockImplementation((_id, handlers) => {
      captured = handlers
      return () => {}
    })

    render(<WorkflowPage workflowId="w1" />)

    await waitFor(() => expect(captured).not.toBeNull())
    const eventsBefore = mockedApi.getRunEvents.mock.calls.length
    const subscribeBefore = mockedSubscribe.mock.calls.length

    captured!.onResync?.()

    await waitFor(() => {
      expect(mockedApi.getRunEvents.mock.calls.length).toBeGreaterThan(eventsBefore)
      expect(mockedSubscribe.mock.calls.length).toBeGreaterThan(subscribeBefore)
    })
  })

  it('keeps polling every 3 seconds while a run stays active', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      const activeRun: RunDetail = {
        ...RUN,
        status: 'researching',
        completed_at: null,
      }
      const activeWorkflow: WorkflowDetail = {
        ...WORKFLOW,
        status: 'researching',
        runs: [{ ...WORKFLOW.runs[0], status: 'researching', completed_at: null }],
      }
      mockedApi.getWorkflow.mockResolvedValue(activeWorkflow)
      mockedApi.getRun.mockResolvedValue(activeRun)
      mockedApi.getRunEvents.mockResolvedValue([])

      render(<WorkflowPage workflowId="w1" />)

      await waitFor(() => expect(mockedApi.getWorkflow).toHaveBeenCalledTimes(1))

      vi.advanceTimersByTime(3100)
      await waitFor(() => expect(mockedApi.getWorkflow.mock.calls.length).toBeGreaterThanOrEqual(2))

      vi.advanceTimersByTime(3100)
      await waitFor(() => expect(mockedApi.getWorkflow.mock.calls.length).toBeGreaterThanOrEqual(3))
    } finally {
      vi.useRealTimers()
    }
  })

})
