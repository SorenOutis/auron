import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { ProviderConfig, RunDetail, WorkflowSource } from '../../lib/api'
import { ConversationInspector } from './ConversationInspector'

const NOW = '2026-01-01T09:00:00Z'

function source(id: string, title: string, url: string): WorkflowSource {
  return {
    source_id: id,
    title,
    url,
    content_hash: 'a'.repeat(64),
    source_metadata_json: { host: new URL(url).hostname },
    retrieved_at: NOW,
  }
}

function run(id: string, tokensIn: number, tokensOut: number, sources: WorkflowSource[] = []): RunDetail {
  return {
    id,
    workflow_id: 'w1',
    run_number: Number(id.slice(1)),
    trigger: 'manual',
    status: 'completed',
    budgets_json: {},
    fallback_used: false,
    tokens_in: tokensIn,
    tokens_out: tokensOut,
    error_code: null,
    error_message: null,
    created_at: NOW,
    started_at: NOW,
    completed_at: NOW,
    request_text: null,
    cancel_requested_at: null,
    plan_json: null,
    final_output: null,
    steps: [],
    sources,
    findings: [],
    reviews: [],
    approvals: [],
    awaiting_approval: false,
    warnings: [],
  }
}

const PROVIDER: ProviderConfig = {
  id: 'p1',
  provider_type: 'openai',
  display_name: 'KOAMISHIN',
  base_url: 'https://api.example.test/v1',
  model_name: 'auto/best-chat',
  api_key_masked: null,
  configuration_json: {},
  is_enabled: true,
  is_default: true,
  last_test_at: NOW,
  last_test_ok: true,
  last_test_error: null,
  last_test_capabilities: null,
  fallback_eligible: true,
  fallback_ineligible_reason: null,
  created_at: NOW,
  updated_at: NOW,
}

const A = source('S1', 'TCP congestion control explained', 'https://example.org/tcp')
const B = source('S2', 'RFC 5681', 'https://www.rfc-editor.org/rfc/rfc5681')

const DEFAULT_RUNS = [run('r1', 100, 40, [A]), run('r2', 20, 10, [A, B])]

function renderInspector({
  runs = DEFAULT_RUNS,
  provider,
  providersLoaded = true,
  onPreviewSource = vi.fn(),
  onClose = vi.fn(),
}: {
  runs?: RunDetail[]
  provider?: ProviderConfig
  providersLoaded?: boolean
  onPreviewSource?: (source: WorkflowSource) => void
  onClose?: () => void
} = {}) {
  render(
    <ConversationInspector
      runs={runs}
      details={runs}
      provider={provider}
      providersLoaded={providersLoaded}
      onPreviewSource={onPreviewSource}
      onClose={onClose}
    />,
  )
  return { onPreviewSource, onClose }
}

/** The stat card's value, so "2 turns" and "2 sources" cannot be confused. */
function stat(label: string): string {
  return screen.getByText(label).parentElement?.querySelector('dd')?.textContent ?? ''
}

describe('ConversationInspector', () => {
  it('totals the conversation from the runs it is given', () => {
    renderInspector({ provider: PROVIDER })

    expect(stat('Turns')).toBe('2')
    expect(stat('Sources')).toBe('2')
    expect(stat('Tokens in')).toBe('120')
    expect(stat('Tokens out')).toBe('50')
  })

  it('lists each source once, in the order it was read', () => {
    renderInspector({ provider: PROVIDER })

    const items = screen.getAllByRole('button', { name: /TCP congestion control|RFC 5681/ })
    expect(items).toHaveLength(2)
    expect(items[0].textContent).toContain('TCP congestion control explained')
    expect(items[0].textContent).toContain('example.org')
  })

  it('opens a source preview and keeps the rail behind it', () => {
    const { onPreviewSource } = renderInspector({ provider: PROVIDER })

    fireEvent.click(screen.getByRole('button', { name: /RFC 5681/ }))

    expect(onPreviewSource).toHaveBeenCalledWith(B)
  })

  it('names the model and warns when its last test failed', () => {
    renderInspector({ provider: { ...PROVIDER, last_test_ok: false } })

    expect(screen.getByText('KOAMISHIN')).toBeTruthy()
    expect(screen.getByText('auto/best-chat')).toBeTruthy()
    expect(screen.getByText('The last connection test failed.')).toBeTruthy()
  })

  it('says a provider is missing rather than showing a blank section', () => {
    renderInspector({ provider: undefined })

    expect(screen.getByText('No provider configured.')).toBeTruthy()
  })

  it('explains an empty source list instead of drawing an empty box', () => {
    renderInspector({ runs: [run('r1', 0, 0)], provider: PROVIDER })

    expect(screen.getByText(/No sources retrieved yet/)).toBeTruthy()
  })

  it('closes on request', () => {
    const { onClose } = renderInspector({ provider: PROVIDER })

    fireEvent.click(screen.getByRole('button', { name: 'Close sources and usage' }))

    expect(onClose).toHaveBeenCalled()
  })
})
