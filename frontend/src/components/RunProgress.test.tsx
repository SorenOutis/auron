import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { RunProgress } from './RunProgress'
import { formatElapsed } from '../lib/timeline'
import type { WorkflowStep } from '../lib/api'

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

describe('RunProgress', () => {
  it('is indeterminate until the plan exists, rather than claiming 0%', () => {
    render(
      <RunProgress
        planned={[]}
        steps={[step('orchestrator', 'running')]}
        status="planning"
        startedAt="2026-01-01T10:00:00Z"
        completedAt={null}
      />,
    )

    const bar = screen.getByRole('progressbar', { name: 'Run progress' })
    // No plan means no honest denominator: the value is absent, not zero.
    expect(bar.getAttribute('aria-valuenow')).toBeNull()
    expect(bar.getAttribute('aria-valuetext')).toBe('planning has not finished')
    expect(screen.getByText('Starting')).toBeTruthy()
  })

  it('counts against the plan, and names the step that is running', () => {
    render(
      <RunProgress
        planned={['orchestrator', 'research', 'writer']}
        steps={[step('orchestrator', 'completed'), step('research', 'running')]}
        status="researching"
        startedAt="2026-01-01T10:00:00Z"
        completedAt={null}
      />,
    )

    expect(screen.getByText('1 of 3')).toBeTruthy()
    expect(screen.getByText(/retrieving sources/)).toBeTruthy()
    const bar = screen.getByRole('progressbar', { name: 'Run progress' })
    expect(bar.getAttribute('aria-valuenow')).toBe('1')
  })

  it('does not double-count a node that ran twice', () => {
    // A revision round repeats the same node; the plan still has five nodes. Counting
    // step rows would report 6 of 5 and then look "complete" before the run was.
    render(
      <RunProgress
        planned={['orchestrator', 'research', 'writer', 'fact_check', 'review']}
        steps={[
          step('orchestrator', 'completed'),
          step('research', 'completed'),
          step('writer.r0', 'completed'),
          step('writer.r1', 'completed'),
        ]}
        status="reviewing"
        startedAt="2026-01-01T10:00:00Z"
        completedAt={null}
      />,
    )

    expect(screen.getByText('3 of 5')).toBeTruthy()
  })

  it('says when it is parked instead of looking busy', () => {
    render(
      <RunProgress
        planned={['orchestrator', 'research', 'writer', 'fact_check', 'review']}
        steps={['orchestrator', 'research', 'writer.r0', 'fact_check.r0', 'review.r0'].map((key) =>
          step(key, 'completed'),
        )}
        status="awaiting_approval"
        startedAt="2026-01-01T10:00:00Z"
        completedAt={null}
      />,
    )

    expect(screen.getByText(/waiting for your decision/)).toBeTruthy()
    expect(screen.getByText('5 of 5')).toBeTruthy()
  })
})

describe('formatElapsed', () => {
  it('stays readable at every scale', () => {
    expect(formatElapsed(0)).toBe('0s')
    expect(formatElapsed(42)).toBe('42s')
    expect(formatElapsed(72)).toBe('1m 12s')
    expect(formatElapsed(3_725)).toBe('1h 02m')
  })
})
