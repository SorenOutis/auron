import type { ExportFormat } from './api'

export type ArtifactFormat = Extract<ExportFormat, 'docx' | 'pdf' | 'xlsx' | 'pptx'>

export interface ArtifactFormatInfo {
  format: ArtifactFormat
  label: string
  noun: string
  extension: string
  mime: string
}

export const ARTIFACT_FORMATS: ArtifactFormatInfo[] = [
  {
    format: 'docx',
    label: 'Word',
    noun: 'Document',
    extension: '.docx',
    mime: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  },
  {
    format: 'pdf',
    label: 'PDF',
    noun: 'PDF',
    extension: '.pdf',
    mime: 'application/pdf',
  },
  {
    format: 'pptx',
    label: 'PowerPoint',
    noun: 'Presentation',
    extension: '.pptx',
    mime: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
  },
  {
    format: 'xlsx',
    label: 'Excel',
    noun: 'Spreadsheet',
    extension: '.xlsx',
    mime: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  },
]

export interface Artifact {
  format: ArtifactFormat
  title: string
  filename: string
  url: string
  size: number
}

export function artifactFormat(format: ArtifactFormat): ArtifactFormatInfo {
  return ARTIFACT_FORMATS.find((item) => item.format === format) ?? ARTIFACT_FORMATS[0]
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes < 10240 ? 1 : 0)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export interface DeckSlide {
  title: string
  lines: string[]
  cover: boolean
}

/** A lightweight slide outline for the preview; the real deck is generated server-side. */
export function deckSlides(
  title: string,
  objective: string,
  output: string,
  extras: {
    warnings?: string[]
    sources?: { source_id: string; title: string }[]
    findings?: { severity: string; detail: string }[]
  } = {},
): DeckSlide[] {
  const slides: DeckSlide[] = [{ title, lines: objective ? [objective] : [], cover: true }]
  let current: DeckSlide | null = null

  const flush = () => {
    if (current !== null && current.lines.length > 0) slides.push(current)
    current = null
  }

  for (const raw of output.split(/\r?\n/)) {
    const line = raw.trim()
    if (line === '') continue
    const heading = /^#{1,3}\s+(.*)$/.exec(line)
    if (heading !== null) {
      flush()
      current = { title: heading[1].trim(), lines: [], cover: false }
      continue
    }
    if (/^\|?[-: ]+\|[-: ]+\|?$/.test(line)) continue
    let text = line
      .replace(/^[-*+]\s+/, '')
      .replace(/^\d+[.)]\s+/, '')
      .replace(/\*\*([^*]+)\*\*/g, '$1')
      .replace(/`([^`]+)`/g, '$1')
      .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
      .trim()
    if (text.startsWith('|')) {
      text = text
        .replace(/^\|/, '')
        .replace(/\|$/, '')
        .split('|')
        .map((cell) => cell.trim())
        .filter(Boolean)
        .join(' · ')
    }
    if (text === '') continue
    if (current === null) current = { title: 'Overview', lines: [], cover: false }
    if (current.lines.length >= 5) {
      slides.push(current)
      current = { title: `${current.title} (continued)`, lines: [], cover: false }
    }
    current.lines.push(text)
  }
  flush()
  if (extras.warnings !== undefined && extras.warnings.length > 0) {
    slides.push({ title: 'Warnings', lines: extras.warnings, cover: false })
  }
  if (extras.sources !== undefined && extras.sources.length > 0) {
    slides.push({
      title: 'Sources',
      lines: extras.sources.map((source) => `${source.source_id} · ${source.title}`),
      cover: false,
    })
  }
  if (extras.findings !== undefined && extras.findings.length > 0) {
    slides.push({
      title: 'Verification findings',
      lines: extras.findings.map(
        (finding) => `${finding.severity.toUpperCase()} · ${finding.detail}`,
      ),
      cover: false,
    })
  }
  return slides
}
