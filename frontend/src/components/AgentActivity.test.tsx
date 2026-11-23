import { describe, expect, it } from 'vitest'

import { buildTimeline } from '../lib/timeline'
import type { RunEvent, WorkflowSource } from '../lib/api'

function event(id: number, type: string, data: Record<string, unknown> = {}): RunEvent {
  return {
    id,
    type,
    message: null,
    step_id: null,
    created_at: `2026-01-01T10:00:${String(id).padStart(2, '0')}Z`,
    data,
  }
}

const SOURCE: WorkflowSource = {
  source_id: 'S1',
  title: 'Riverdale water quality report 2025',
  url: 'https://example.org/report',
  content_hash: 'abc',
  source_metadata_json: {},
  retrieved_at: '2026-01-01T10:00:01Z',
}

describe('buildTimeline', () => {
  it('tells the run in the order it happened, with the evidence on each node', () => {
    const items = buildTimeline(
      [
        event(2, 'step.started', { step_key: 'research', agent: 'researcher' }),
        event(1, 'plan.created', { steps: ['orchestrator', 'research', 'writer'] }),
        event(3, 'tool.called', { query: 'riverdale nitrate', results: 6 }),
        event(4, 'step.completed', {
          step_key: 'research',
          model: 'gpt-6-luna',
          latency_ms: 1276,
          tokens_out: 247,
        }),
        event(5, 'step.started', { step_key: 'fact_check', agent: 'fact_checker' }),
        event(6, 'findings.recorded', { count: 6, high: 1 }),
        event(7, 'step.completed', { step_key: 'fact_check', model: 'gpt-6-luna' }),
        event(8, 'step.started', { step_key: 'review', agent: 'reviewer' }),
        event(9, 'review.completed', { verdict: 'revise', notes: 2 }),
        event(10, 'step.completed', { step_key: 'review', model: 'gpt-6-luna' }),
        event(11, 'run.completed_with_findings', {}),
      ],
      { planned: ['orchestrator', 'research', 'writer', 'fact_check', 'review'], sources: [SOURCE] },
    )

    const titles = items.map((item) => item.title)
    expect(titles[0]).toBe('Planned the task')
    expect(titles).toContain('Retrieved sources')
    expect(titles.at(-1)).toBe('Delivered with findings')

    const research = items.find((item) => item.node === 'research')
    expect(research?.status).toBe('done')
    // The evidence is attached to the node that produced it, not dumped in a list.
    expect(research?.children).toContainEqual({
      kind: 'search',
      query: 'riverdale nitrate',
      results: 6,
    })
    expect(research?.children.some((child) => child.kind === 'sources')).toBe(true)
    expect(research?.detail).toBe('gpt-6-luna · 1,276 ms · 247 tokens out')

    const check = items.find((item) => item.node === 'fact_check')
    expect(check?.children).toContainEqual({
      kind: 'count',
      label: '6 findings',
      meta: '1 high severity',
    })

    const review = items.find((item) => item.node === 'review')
    expect(review?.children).toContainEqual({ kind: 'verdict', verdict: 'revise', notes: 2 })
  })

  it('shows planned work that has not started, so the plan is visible while it runs', () => {
    const items = buildTimeline([event(1, 'step.started', { step_key: 'research' })], {
      planned: ['orchestrator', 'research', 'writer'],
      sources: [],
    })

    expect(items.map((item) => [item.node, item.status])).toEqual([
      ['research', 'running'],
      ['orchestrator', 'idle'],
      ['writer', 'idle'],
    ])
  })

  it('reads a decision as a record, not as the button that made it', () => {
    const items = buildTimeline(
      [event(1, 'approval.decided', { decision: 'approve', note: '', round: 0 })],
      { planned: [], sources: [] },
    )

    expect(items[0].title).toBe('A person approved')
  })

  it('keeps the sources even when the event log has forgotten the step that found them', () => {
    // The monitor keeps a bounded number of events; the sources are run data. Losing the
    // list because a long run scrolled the research event out of the window would be a
    // citation disappearing from a document that still cites it.
    const items = buildTimeline([event(1, 'run.completed', {})], {
      planned: [],
      sources: [SOURCE],
    })

    const withSources = items.find((item) =>
      item.children.some((child) => child.kind === 'sources'),
    )
    expect(withSources?.title).toBe('Retrieved sources')
  })

  it('marks a failed step and keeps the reason', () => {
    const items = buildTimeline(
      [
        event(1, 'step.started', { step_key: 'writer' }),
        event(2, 'step.failed', { step_key: 'writer', message: 'provider_auth' }),
      ],
      { planned: ['writer'], sources: [] },
    )

    expect(items[0].status).toBe('failed')
    expect(items[0].children).toContainEqual({
      kind: 'note',
      text: 'provider_auth',
      tone: 'error',
    })
  })
})

describe('step wording', () => {
  it('does not say "again" on the first pass', () => {
    const items = buildTimeline(
      [
        event(1, 'step.started', { step_key: 'writer.r0' }),
        event(2, 'step.started', { step_key: 'fact_check.r0' }),
        event(3, 'step.started', { step_key: 'review.r0' }),
      ],
      { planned: [], sources: [] },
    )

    expect(items.map((item) => item.title)).toEqual([
      'Wrote the draft',
      'Checked the claims',
      'Reviewed the draft',
    ])
  })

  it('says "again" only when a later round actually redoes the work', () => {
    const items = buildTimeline([event(1, 'step.started', { step_key: 'writer.r1' })], {
      planned: [],
      sources: [],
    })

    expect(items[0].title).toBe('Wrote the draft again, round 1')
  })
})
