import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { Markdown } from './Markdown'
import { parseMarkdown } from '../lib/markdown'

describe('parseMarkdown', () => {
  it('recognises headings, bullets, and paragraphs', () => {
    const blocks = parseMarkdown('# Title\n\nSome prose.\n\n## Section\n\n- one\n- two\n')

    expect(blocks).toEqual([
      { kind: 'heading', level: 1, text: 'Title' },
      { kind: 'paragraph', text: 'Some prose.' },
      { kind: 'heading', level: 2, text: 'Section' },
      { kind: 'list', items: ['one', 'two'] },
    ])
  })

  it('joins hard-wrapped lines inside a paragraph', () => {
    // A model writing to a fixed column width would otherwise leave ragged breaks.
    const blocks = parseMarkdown('The average was 4.1 mg/L\nagainst a limit of 10 mg/L.')
    expect(blocks).toEqual([
      { kind: 'paragraph', text: 'The average was 4.1 mg/L against a limit of 10 mg/L.' },
    ])
  })
})

describe('Markdown', () => {
  it('renders headings as headings', () => {
    render(<Markdown source={'# Nitrate\n\nBody text.'} />)
    expect(screen.getByRole('heading', { level: 1, name: 'Nitrate' })).toBeTruthy()
  })

  it('renders bold and citations distinctly', () => {
    render(<Markdown source={'Average nitrate was **4.1 mg/L** [S1].'} />)

    expect(screen.getByText('4.1 mg/L').tagName).toBe('STRONG')
    expect(screen.getByText('[S1]').tagName).toBe('SPAN')
  })

  it('does not execute markup embedded in the draft', () => {
    // The writer is a model reading untrusted pages; a draft that echoes a hostile tag
    // must render as text, not as an element.
    const { container } = render(
      <Markdown source={'Look: <img src=x onerror="alert(1)"> and <script>bad()</script>'} />,
    )

    expect(container.querySelector('img')).toBeNull()
    expect(container.querySelector('script')).toBeNull()
    expect(container.textContent).toContain('<img src=x')
  })

  it('renders bullet lists as lists', () => {
    render(<Markdown source={'- alpha\n- beta'} />)
    expect(screen.getAllByRole('listitem')).toHaveLength(2)
  })
})
