import { describe, expect, it } from 'vitest'

import type { RunDetail } from './api'
import { suggestFollowUps } from './followUps'

function makeRun(overrides: Partial<RunDetail> = {}): RunDetail {
  return {
    id: 'r1',
    workflow_id: 'w1',
    run_number: 1,
    trigger: 'initial',
    status: 'completed',
    tokens_in: 100,
    tokens_out: 200,
    budgets_json: {},
    request_text: null,
    fallback_used: false,
    error_code: null,
    error_message: null,
    cancel_requested_at: null,
    started_at: null,
    completed_at: null,
    created_at: '2027-01-01T00:00:00Z',
    plan_json: null,
    final_output: null,
    steps: [],
    sources: [],
    findings: [],
    reviews: [],
    approvals: [],
    awaiting_approval: false,
    warnings: [],
    ...overrides,
  }
}

describe('suggestFollowUps', () => {
  it('returns crisp starter prompts for short casual greetings', () => {
    const items = suggestFollowUps(
      makeRun({ final_output: "Hey there! How's it going today?" }),
      'hello',
    )
    expect(items).toHaveLength(3)
    expect(items.map((item) => item.label)).toEqual([
      'Research a topic',
      'Compare two options',
      'Write or review code',
    ])
  })

  it('targets real headings in structured deep research answers', () => {
    const items = suggestFollowUps(
      makeRun({
        final_output:
          '## 1. Core Language Features\n\nTyped scalars and enums.\n\n## 2. Ecosystem & Tooling\n\nComposer and Laravel.',
      }),
      'PHP deep research',
    )
    expect(items.some((item) => item.label.includes('Core Language Features'))).toBe(true)
    expect(items.some((item) => item.label.includes('Ecosystem & Tooling'))).toBe(true)
  })

  it('suggests unit tests and production structure for code answers', () => {
    const items = suggestFollowUps(
      makeRun({
        final_output: '```python\nimport typer\napp = typer.Typer()\n```',
      }),
      'Typer CLI',
    )
    expect(items.some((item) => item.label === 'Add unit tests & edge cases')).toBe(true)
    expect(items.some((item) => item.label === 'Production-ready structure')).toBe(true)
  })

  it('prioritizes resolving open findings when present', () => {
    const items = suggestFollowUps(
      makeRun({
        status: 'completed_with_findings',
        final_output: '## Overview\n\nLong detailed body about networking protocols.',
        findings: [{ kind: 'citation', severity: 'high', detail: 'Missing citation', claim: '', source_ids: [] }],
      }),
      'Networking',
    )
    expect(items[0].label).toBe('Resolve open findings')
    expect(items[0].mode).toBe('deep')
  })
})
