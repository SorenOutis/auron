import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { ExportLinks } from './ExportLinks'

describe('ExportLinks', () => {
  it('offers every format the API can produce, as a plain link', () => {
    render(<ExportLinks runId="run-1" />)

    const expected: [string, string][] = [
      ['Word', 'docx'],
      ['PDF', 'pdf'],
      ['PowerPoint', 'pptx'],
      ['Markdown', 'md'],
      ['Excel', 'xlsx'],
      ['JSON', 'json'],
    ]
    for (const [name, format] of expected) {
      const link = screen.getByRole('link', { name: new RegExp(`^${name}`) })
      expect(link.getAttribute('href')).toBe(`/api/runs/run-1/export?format=${format}`)
    }
  })

  it('separates what a reader reads from what a reader analyses', () => {
    render(<ExportLinks runId="run-1" />)

    const terms = screen.getAllByRole('term').map((term) => term.textContent)
    const descriptions = screen.getAllByRole('definition').map((cell) => cell.textContent ?? '')

    expect(terms).toEqual(['Document', 'Data'])
    expect(descriptions[0]).toContain('The deliverable, its sources and its findings')
    expect(descriptions[1]).toContain('The run as a record')
  })

  it('names the file extension where it is not obvious from the label', () => {
    render(<ExportLinks runId="run-1" />)

    // "Word" does not say which of Word's formats; "PDF" needs no gloss.
    expect(screen.getByRole('link', { name: /^Word/ }).textContent).toBe('Word.docx')
    expect(screen.getByRole('link', { name: /^PDF/ }).textContent).toBe('PDF')
    expect(screen.getByRole('link', { name: /^JSON/ }).textContent).toBe('JSONfull record')
  })
})
