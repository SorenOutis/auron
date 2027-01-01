import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { extractChatArtifact } from '../../lib/chatArtifacts'
import { CanvasPreview } from './CanvasPreview'

describe('extractChatArtifact', () => {
  it('detects fenced CSV blocks with at least 3 rows', () => {
    const artifact = extractChatArtifact('```csv\nname,score\nalpha,90\nbeta,85\n```', 'Scores')
    expect(artifact).not.toBeNull()
    expect(artifact?.kind).toBe('csv')
    expect(artifact?.extension).toBe('csv')
  })

  it('detects GFM comparison tables', () => {
    const artifact = extractChatArtifact(
      '### DB Comparison\n\n| DB | Type |\n| --- | --- |\n| Postgres | Client-server |',
    )
    expect(artifact).not.toBeNull()
    expect(artifact?.kind).toBe('table')
    expect(artifact?.title).toBe('DB Comparison')
  })

  it('detects substantive code blocks (>= 8 lines)', () => {
    const code = Array.from({ length: 10 }, (_, i) => `print(${i})`).join('\n')
    const artifact = extractChatArtifact(`\`\`\`python\n${code}\n\`\`\``, 'CLI example')
    expect(artifact).not.toBeNull()
    expect(artifact?.kind).toBe('code')
    expect(artifact?.extension).toBe('py')
  })

  it('ignores short casual replies', () => {
    expect(extractChatArtifact('Hello! How can I help you today?')).toBeNull()
  })
})

describe('CanvasPreview', () => {
  it('toggles between Preview and editable Raw mode', () => {
    const onClose = vi.fn()
    render(
      <CanvasPreview
        artifact={{
          id: 'doc',
          kind: 'document',
          title: 'Briefing',
          content: '# Heading\n\nOriginal paragraph.',
          extension: 'md',
        }}
        onClose={onClose}
      />,
    )

    expect(screen.getByRole('heading', { level: 1, name: 'Heading' })).toBeTruthy()
    fireEvent.click(screen.getByRole('tab', { name: 'Raw' }))
    const editor = screen.getByLabelText('Edit raw artifact content') as HTMLTextAreaElement
    fireEvent.change(editor, { target: { value: '# Updated\n\nEdited text.' } })
    fireEvent.click(screen.getByRole('tab', { name: 'Preview' }))
    expect(screen.getByRole('heading', { level: 1, name: 'Updated' })).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Close preview' }))
    expect(onClose).toHaveBeenCalledTimes(1)
  })
})
