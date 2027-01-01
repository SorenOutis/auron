import type { WorkflowSource } from './api'

/** The host shown beside a source. The server records it, but older runs may not. */
export function sourceHost(source: WorkflowSource): string {
  const recorded = source.source_metadata_json.host
  if (typeof recorded === 'string' && recorded.trim() !== '') {
    return recorded.replace(/^www\./, '')
  }
  try {
    return new URL(source.url).hostname.replace(/^www\./, '')
  } catch {
    return source.url
  }
}

/** The 280-character excerpt the engine stored when it read the page. */
export function sourcePreview(source: WorkflowSource): string | null {
  const preview = source.source_metadata_json.preview
  if (typeof preview !== 'string') return null
  const trimmed = preview.trim()
  return trimmed === '' ? null : trimmed
}

/** How much text was read, which can be more than the stored preview. */
export function sourceCharacters(source: WorkflowSource): number | null {
  const characters = source.source_metadata_json.characters
  return typeof characters === 'number' && Number.isFinite(characters) ? characters : null
}

export function sourceTruncated(source: WorkflowSource): boolean {
  return source.source_metadata_json.truncated === true
}

/** Allow only http/https external links from retrieved source metadata. */
export function safeExternalUrl(url: string): string | null {
  try {
    const parsed = new URL(url)
    return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? url : null
  } catch {
    return null
  }
}
