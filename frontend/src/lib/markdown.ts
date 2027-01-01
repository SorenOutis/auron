export type Block =
  | { kind: 'heading'; level: 1 | 2 | 3; text: string }
  | { kind: 'code'; language: string; code: string }
  | { kind: 'table'; headers: string[]; rows: string[][] }
  | { kind: 'list'; ordered: boolean; items: string[] }
  | { kind: 'blockquote'; text: string }
  | { kind: 'hr' }
  | { kind: 'paragraph'; text: string }

const HEADING = /^(#{1,3})\s+(.*)$/
const BULLET = /^\s*[-*]\s+(.*)$/
const ORDERED = /^\s*\d+\.\s+(.*)$/
const BLOCKQUOTE = /^\s*>\s?(.*)$/
const HR = /^\s*(?:---+|\*\*\*+)\s*$/
const FENCE = /^```([a-zA-Z0-9_+-]*)\s*$/
const TABLE_SEP = /^\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?$/

const KNOWN_LANGS =
  'python|py|bash|sh|shell|zsh|javascript|js|typescript|ts|tsx|jsx|json|sql|yaml|yml|toml|html|css|scss|go|rust|rs|php|java|kotlin|swift|c|cpp|csharp|cs|ruby|rb|markdown|md|diff|plaintext|text'

const INLINE_FENCE_OPEN = new RegExp(`\`\`\`(${KNOWN_LANGS})[ \\t]+(?=\\S)`, 'gi')
const COLLAPSED_TABLE_BOUNDARY = /\|\s+\|(?=\s*[:-]|\s*\w|\s*`|\s*\*)/g

/**
 * Defensively restore line breaks when a smaller/free model collapses code fences
 * or GFM table rows onto a single line.
 */
function normalizeMarkdown(source: string): string {
  let text = source.replace(/\r\n/g, '\n')
  // Put inline opening fences followed by code on separate lines: ```python import x
  text = text.replace(INLINE_FENCE_OPEN, '```$1\n')
  // Ensure closing/opening ``` that follows prose sits on its own line.
  text = text.replace(/([^\n`])[ \t]*(```)/g, '$1\n$2')
  // Split collapsed table rows only when a separator pattern (|---|) exists on the line.
  text = text
    .split('\n')
    .map((line) => {
      if (line.includes('|---') || line.includes('| ---') || line.includes('|:---')) {
        return line.replace(COLLAPSED_TABLE_BOUNDARY, '|\n|')
      }
      return line
    })
    .join('\n')
  return text
}

function splitTableRow(line: string): string[] {
  let trimmed = line.trim()
  if (trimmed.startsWith('|')) trimmed = trimmed.slice(1)
  if (trimmed.endsWith('|')) trimmed = trimmed.slice(0, -1)
  return trimmed.split('|').map((cell) => cell.trim())
}

/** Parse the block-level markdown emitted by Auron's writer and chat modes. */
export function parseMarkdown(source: string): Block[] {
  const blocks: Block[] = []
  const lines = normalizeMarkdown(source).split('\n')
  let paragraph: string[] = []
  let list: { ordered: boolean; items: string[] } | null = null
  let quote: string[] = []

  const flushParagraph = () => {
    if (paragraph.length > 0) {
      blocks.push({ kind: 'paragraph', text: paragraph.join(' ').trim() })
      paragraph = []
    }
  }
  const flushList = () => {
    if (list !== null && list.items.length > 0) {
      blocks.push({ kind: 'list', ordered: list.ordered, items: [...list.items] })
    }
    list = null
  }
  const flushQuote = () => {
    if (quote.length > 0) {
      blocks.push({ kind: 'blockquote', text: quote.join(' ').trim() })
      quote = []
    }
  }
  const flushAll = () => {
    flushParagraph()
    flushList()
    flushQuote()
  }

  let i = 0
  while (i < lines.length) {
    const rawLine = lines[i]
    const line = rawLine.trimEnd()
    const trimmed = line.trim()

    // Fenced code blocks preserve indentation and `#` comments verbatim.
    const fence = FENCE.exec(trimmed)
    if (fence !== null) {
      flushAll()
      const language = (fence[1] || '').toLowerCase()
      const codeLines: string[] = []
      i += 1
      while (i < lines.length && lines[i].trim() !== '```') {
        codeLines.push(lines[i])
        i += 1
      }
      blocks.push({ kind: 'code', language, code: codeLines.join('\n') })
      i += 1
      continue
    }

    if (trimmed === '') {
      flushAll()
      i += 1
      continue
    }

    // GFM tables: header row followed by separator row.
    if (
      trimmed.includes('|') &&
      i + 1 < lines.length &&
      TABLE_SEP.test(lines[i + 1].trim())
    ) {
      flushAll()
      const headers = splitTableRow(trimmed)
      const rows: string[][] = []
      i += 2
      while (i < lines.length && lines[i].trim() !== '' && lines[i].trim().includes('|')) {
        rows.push(splitTableRow(lines[i]))
        i += 1
      }
      blocks.push({ kind: 'table', headers, rows })
      continue
    }

    if (HR.test(trimmed)) {
      flushAll()
      blocks.push({ kind: 'hr' })
      i += 1
      continue
    }

    const heading = HEADING.exec(line)
    if (heading !== null) {
      flushAll()
      blocks.push({
        kind: 'heading',
        level: heading[1].length as 1 | 2 | 3,
        text: heading[2].trim(),
      })
      i += 1
      continue
    }

    const quoted = BLOCKQUOTE.exec(line)
    if (quoted !== null) {
      flushParagraph()
      flushList()
      quote.push(quoted[1].trim())
      i += 1
      continue
    }

    const bullet = BULLET.exec(line)
    if (bullet !== null) {
      flushParagraph()
      flushQuote()
      if (list === null || list.ordered) {
        flushList()
        list = { ordered: false, items: [] }
      }
      list.items.push(bullet[1].trim())
      i += 1
      continue
    }

    const ordered = ORDERED.exec(line)
    if (ordered !== null) {
      flushParagraph()
      flushQuote()
      if (list === null || !list.ordered) {
        flushList()
        list = { ordered: true, items: [] }
      }
      list.items.push(ordered[1].trim())
      i += 1
      continue
    }

    flushList()
    flushQuote()
    paragraph.push(trimmed)
    i += 1
  }

  flushAll()
  return blocks
}
