import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { ThinkingPanel } from './ThinkingPanel'
import type { WorkflowStep } from '../../lib/api'
import type { Status, TimelineItem } from '../../lib/timeline'

function step(stepKey: string, status: string): WorkflowStep {
  return {
    id: stepKey,
    step_key: stepKey,
    agent_name: stepKey.split('.')[0],
    agent_version: '1',
    status,
    attempt: 1,
    provider_config_id: null,
    provider_type: null,
    model_name: null,
    tokens_in: 0,
    tokens_out: 0,
    latency_ms: 0,
    fallback_triggered: false,
    fallback_reason: null,
    error_code: null,
    error_message: null,
    started_at: null,
    completed_at: null,
    output_json: null,
  }
}

function item(title: string, status: Status): TimelineItem {
  return {
    key: `node:${title}`,
    node: title,
    title,
    subject: `node_${title.replace(/\s+/g, '_')}`,
    status,
    detail: null,
    at: null,
    children: [],
  }
}

const PLANNED = ['orchestrator', 'research', 'writer']
const STEPS = [step('orchestrator', 'completed'), step('research', 'running')]

function panel(overrides: Partial<Parameters<typeof ThinkingPanel>[0]> = {}) {
  return (
    <ThinkingPanel
      timeline={[item('Planned the task', 'done'), item('Retrieved sources', 'running')]}
      planned={PLANNED}
      steps={STEPS}
      status="researching"
      startedAt="2026-01-01T10:00:00Z"
      completedAt={null}
      tokens={1204}
      {...overrides}
    />
  )
}

describe('ThinkingPanel', () => {
  it('stays open while the engine works and counts against the plan', () => {
    render(panel())

    const toggle = screen.getByRole('button', { name: /Thinking/ })
    expect(toggle.getAttribute('aria-expanded')).toBe('true')
    expect(screen.getByText(/1 of 3 steps/)).toBeTruthy()
    expect(screen.getByText(/tokens/)).toBeTruthy()
    expect(screen.getByText('Retrieved sources')).toBeTruthy()

    const bar = screen.getByRole('progressbar', { name: 'Run progress' })
    expect(bar.getAttribute('aria-valuenow')).toBe('1')
    expect(bar.getAttribute('aria-valuemax')).toBe('3')
  })

  it('folds into a receipt once the run finishes', () => {
    const { rerender } = render(panel())
    expect(screen.getByText('Retrieved sources')).toBeTruthy()

    rerender(
      panel({
        status: 'completed',
        completedAt: '2026-01-01T10:04:12Z',
        timeline: [item('Planned the task', 'done'), item('Retrieved sources', 'done')],
        steps: PLANNED.map((key) => step(key, 'completed')),
      }),
    )

    expect(screen.getByRole('button', { name: /Thought for 4m 12s/ })).toBeTruthy()
    expect(screen.queryByText('Retrieved sources')).toBeNull()
    expect(screen.queryByRole('progressbar')).toBeNull()
  })

  it('keeps a panel the reader opened by hand open', () => {
    const done = panel({ status: 'completed', completedAt: '2026-01-01T10:04:12Z' })
    const { rerender } = render(done)
    expect(screen.queryByText('Retrieved sources')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: /Thought for/ }))
    expect(screen.getByText('Retrieved sources')).toBeTruthy()

    rerender(done)
    expect(screen.getByText('Retrieved sources')).toBeTruthy()
  })

  it('stops the clock while the run is parked for a decision', () => {
    render(panel({ status: 'awaiting_approval', steps: [step('orchestrator', 'completed')] }))

    expect(screen.getByRole('button', { name: /Paused for your decision/ })).toBeTruthy()
    // No duration: the wait belongs to the reader, not to the run.
    expect(screen.queryByText(/Thought for/)).toBeNull()
    const bar = screen.getByRole('progressbar', { name: 'Run progress' })
    expect(bar.getAttribute('aria-valuetext')).toBe('1 of 3 planned steps finished')
  })

  it('renders nothing for a finished run with no record to show', () => {
    const { container } = render(
      panel({ timeline: [], steps: [], planned: [], status: 'completed', completedAt: '2026-01-01T10:04:12Z' }),
    )
    expect(container.firstChild).toBeNull()
  })
})
