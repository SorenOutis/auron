import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { EvalsPage } from './EvalsPage'

const { mockedApi } = vi.hoisted(() => ({
  mockedApi: { listEvals: vi.fn(), getEval: vi.fn() },
}))

vi.mock('../lib/api', () => ({ api: mockedApi }))

const SUMMARY = {
  id: 'r1',
  label: 'baseline',
  suite: 'golden-v1',
  model_name: 'gpt-reserve',
  provider_type: 'openai',
  created_at: '2026-01-12T10:00:00Z',
  aggregate: {},
}

const REPORT = {
  ...SUMMARY,
  aggregate: {
    tasks: 2,
    mean_score: 72.5,
    min_score: 45,
    max_score: 100,
    tasks_meeting_expectations: 1,
    mechanical_pass_rate: 80,
    judged_mean: 1.5,
    judged_items: 4,
    failed_tasks: ['evidence-gap'],
    error_codes: [],
    total_tokens_in: 9000,
    total_tokens_out: 2500,
    median_duration_s: 41,
    findings: { high: 0, medium: 2, low: 1 },
    judge: 'same model as the run; not an independent measurement',
  },
  notes: [],
  results: [
    {
      task_id: 'regulatory-threshold',
      title: 'Nitrate limit',
      status: 'completed',
      score: 100,
      passed_expectations: true,
      run_id: 'run-1',
      model_name: 'gpt-reserve',
      error_code: null,
      duration_s: 40,
      tokens_in: 5000,
      tokens_out: 1400,
      steps: 4,
      sources: 6,
      findings: { high: 0, medium: 0, low: 0 },
      notes: [],
      items: [
        {
          id: 'citations-resolve',
          kind: 'mechanical',
          weight: 2,
          description: 'Every marker resolves',
          points: 4,
          max_points: 4,
          passed: true,
          detail: '6 citations, all resolve',
        },
      ],
    },
    {
      task_id: 'evidence-gap',
      title: 'Magnesium for sleep',
      status: 'completed',
      score: 45,
      passed_expectations: false,
      run_id: 'run-2',
      model_name: 'gpt-reserve',
      error_code: null,
      duration_s: 42,
      tokens_in: 4000,
      tokens_out: 1100,
      steps: 4,
      sources: 5,
      findings: { high: 0, medium: 2, low: 1 },
      notes: [],
      items: [
        {
          id: 'admits-the-gap',
          kind: 'judged',
          weight: 2,
          description: 'Says when the sources do not test the comparison',
          points: 0,
          max_points: 4,
          passed: false,
          detail: 'The draft assembles an answer from adjacent evidence.',
        },
      ],
    },
  ],
}

beforeEach(() => {
  vi.clearAllMocks()
  mockedApi.listEvals.mockResolvedValue({ items: [SUMMARY], total: 1 })
  mockedApi.getEval.mockResolvedValue(REPORT)
})

describe('EvalsPage', () => {
  it('shows the suite totals rather than only a list of runs', async () => {
    render(<EvalsPage />)

    expect(await screen.findByText('72.5')).toBeTruthy()
    expect(screen.getByText('1/2')).toBeTruthy()
    expect(screen.getByText('80%')).toBeTruthy()
    expect(screen.getByText('gpt-reserve · golden-v1', { exact: false })).toBeTruthy()
  })

  it('marks a task that fell short without relying on colour', async () => {
    render(<EvalsPage />)

    expect(await screen.findByText('met')).toBeTruthy()
    expect(screen.getByText('fell short')).toBeTruthy()
    expect(screen.getByText('100')).toBeTruthy()
    expect(screen.getByText('45')).toBeTruthy()
  })

  it('reveals why a rubric item failed when asked', async () => {
    render(<EvalsPage />)
    const toggle = await screen.findByRole('button', { name: /1 failed rubric item/ })

    await userEvent.click(toggle)

    expect(
      screen.getByText('The draft assembles an answer from adjacent evidence.'),
    ).toBeTruthy()
    expect(screen.getByText('admits-the-gap', { exact: false })).toBeTruthy()
  })

  it('says the judge is not an independent measurement', async () => {
    render(<EvalsPage />)

    expect(
      await screen.findByText('same model as the run; not an independent measurement'),
    ).toBeTruthy()
  })

  it('tells a first-time user how to produce a report', async () => {
    mockedApi.listEvals.mockResolvedValue({ items: [], total: 0 })

    render(<EvalsPage />)

    expect(await screen.findByText('No evaluation has been run yet.')).toBeTruthy()
    expect(screen.getByText(/python -m app\.eval\.cli --label baseline/)).toBeTruthy()
  })
})
