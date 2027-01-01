export type ChatArtifactKind = 'code' | 'csv' | 'table' | 'document'

export interface ChatArtifact {
  id: string
  kind: ChatArtifactKind
  title: string
  content: string
  language?: string
  extension: string
}

const LANG_EXT: Record<string, string> = {
  python: 'py',
  py: 'py',
  typescript: 'ts',
  ts: 'ts',
  tsx: 'tsx',
  javascript: 'js',
  js: 'js',
  jsx: 'jsx',
  bash: 'sh',
  sh: 'sh',
  shell: 'sh',
  sql: 'sql',
  json: 'json',
  yaml: 'yml',
  yml: 'yml',
  html: 'html',
  css: 'css',
  go: 'go',
  rust: 'rs',
  rs: 'rs',
  php: 'php',
  markdown: 'md',
  md: 'md',
}

function slugTitle(raw: string): string {
  return raw
    .replace(/[*_`#]/g, '')
    .trim()
    .slice(0, 64)
}

/**
 * Detect a substantive artifact (CSV, table, code block, or structured document)
 * inside an assistant answer so the reader can open it in the right Canvas sidebar.
 */
export function extractChatArtifact(
  raw: string,
  fallbackTitle = 'Canvas artifact',
): ChatArtifact | null {
  const text = raw.trim()
  if (!text) return null

  const headingMatch = /^#{1,3}\s+(.+)$/m.exec(text)
  const headingTitle = headingMatch ? slugTitle(headingMatch[1]) : slugTitle(fallbackTitle)

  // 1. Fenced CSV block with at least 3 non-empty lines.
  const csvMatch = /```csv\s*\n([\s\S]*?)```/i.exec(text)
  if (csvMatch) {
    const csvLines = csvMatch[1].split('\n').filter((line) => line.trim() !== '')
    if (csvLines.length >= 3) {
      return {
        id: 'csv',
        kind: 'csv',
        title: headingTitle || 'CSV Table',
        content: csvMatch[1].trim(),
        language: 'csv',
        extension: 'csv',
      }
    }
  }

  // 2. Markdown table with heading or substantial content.
  const hasTable =
    /^\|.+\|\s*\n\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?/m.test(text)
  if (hasTable) {
    return {
      id: 'table',
      kind: 'table',
      title: headingTitle || 'Comparison Table',
      content: text,
      extension: 'md',
    }
  }

  // 3. Substantive fenced code block (>= 8 lines).
  const codeMatch = /```([a-zA-Z0-9_+-]*)\s*\n([\s\S]*?)```/.exec(text)
  if (codeMatch) {
    const codeLines = codeMatch[2].split('\n')
    if (codeLines.length >= 8) {
      const lang = (codeMatch[1] || 'code').toLowerCase()
      return {
        id: `code-${lang}`,
        kind: 'code',
        title: headingTitle || `Snippet.${LANG_EXT[lang] ?? 'txt'}`,
        content: codeMatch[2].trimEnd(),
        language: lang,
        extension: LANG_EXT[lang] ?? 'txt',
      }
    }
  }

  // 4. Structured document (heading + >= 10 lines, or >= 16 lines).
  const nonEmptyLines = text.split('\n').filter((line) => line.trim() !== '')
  if ((headingMatch && nonEmptyLines.length >= 10) || nonEmptyLines.length >= 16) {
    return {
      id: 'document',
      kind: 'document',
      title: headingTitle || 'Document',
      content: text,
      extension: 'md',
    }
  }

  return null
}
