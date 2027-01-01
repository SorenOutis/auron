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
      { kind: 'list', ordered: false, items: ['one', 'two'] },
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

  it('renders fenced code blocks without turning # comments into headings', () => {
    render(
      <Markdown
        source={'```bash\n# greet Alice\npython cli.py greet Alice\n```'}
      />,
    )
    expect(screen.queryByRole('heading')).toBeNull()
    expect(screen.getByText('bash')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Copy code' })).toBeTruthy()
    expect(screen.getByText(/# greet Alice/)).toBeTruthy()
  })

  it('renders GFM tables with inline citations', () => {
    render(
      <Markdown
        source={
          '| Database | Best for |\n| --- | --- |\n| Postgres | Multi-tenant SaaS [S1] |\n| SQLite | Single-node apps [S2] |'
        }
      />,
    )
    expect(screen.getByRole('table')).toBeTruthy()
    expect(screen.getByRole('columnheader', { name: 'Database' })).toBeTruthy()
    expect(screen.getByText('[S1]').tagName).toBe('SPAN')
    expect(screen.getByText('[S2]').tagName).toBe('SPAN')
  })

  it('recovers collapsed inline code fences and table rows from flaky models', () => {
    const blocks = parseMarkdown(
      '```python import typer\nprint("hi") ```\n\n| A | B | | --- | --- | | 1 | 2 |',
    )
    expect(blocks[0]).toEqual({
      kind: 'code',
      language: 'python',
      code: 'import typer\nprint("hi")',
    })
    expect(blocks[1]).toEqual({
      kind: 'table',
      headers: ['A', 'B'],
      rows: [['1', '2']],
    })
  })

  it('renders ordered lists, blockquotes, and horizontal rules', () => {
    const { container } = render(
      <Markdown source={'1. first\n2. second\n\n> quoted thought\n\n---'} />,
    )
    expect(container.querySelector('ol')).toBeTruthy()
    expect(container.querySelector('blockquote')?.textContent).toBe('quoted thought')
    expect(container.querySelector('hr')).toBeTruthy()
  })
})
