import type { ReactNode } from 'react'

/**
 * Minimal markdown block renderer.
 *
 * The deliverable is markdown produced by a model, so it is treated as untrusted text:
 * every string is passed to React as a child, which escapes it. There is no
 * `dangerouslySetInnerHTML` here and no raw HTML pass-through, so a draft containing
 * `<img onerror=...>` renders as visible text rather than as an executed tag.
 *
 * It handles what the writer prompt actually asks for — headings, bullet lists, bold,
 * inline code — and joins hard-wrapped lines inside a paragraph, because a model writing
 * to a fixed column width otherwise produces ragged breaks in a `pre-wrap` container.
 */

type Block =
  | { kind: 'heading'; level: 1 | 2 | 3; text: string }
  | { kind: 'list'; items: string[] }
  | { kind: 'paragraph'; text: string }

const HEADING = /^(#{1,3})\s+(.*)$/
const BULLET = /^\s*[-*]\s+(.*)$/
const INLINE = /(\*\*[^*]+\*\*|`[^`]+`|\[S\d{1,3}\])/g

export function parseMarkdown(source: string): Block[] {
  const blocks: Block[] = []
  let paragraph: string[] = []
  let list: string[] = []

  const flushParagraph = () => {
    if (paragraph.length > 0) {
      blocks.push({ kind: 'paragraph', text: paragraph.join(' ').trim() })
      paragraph = []
    }
  }
  const flushList = () => {
    if (list.length > 0) {
      blocks.push({ kind: 'list', items: [...list] })
      list = []
    }
  }

  for (const rawLine of source.split(/\r?\n/)) {
    const line = rawLine.trimEnd()

    if (line.trim() === '') {
      flushParagraph()
      flushList()
      continue
    }

    const heading = HEADING.exec(line)
    if (heading !== null) {
      flushParagraph()
      flushList()
      blocks.push({
        kind: 'heading',
        level: heading[1].length as 1 | 2 | 3,
        text: heading[2].trim(),
      })
      continue
    }

    const bullet = BULLET.exec(line)
    if (bullet !== null) {
      flushParagraph()
      list.push(bullet[1].trim())
      continue
    }

    flushList()
    paragraph.push(line.trim())
  }

  flushParagraph()
  flushList()
  return blocks
}

function renderInline(text: string): ReactNode[] {
  const parts: ReactNode[] = []
  let cursor = 0
  let match: RegExpExecArray | null

  INLINE.lastIndex = 0
  while ((match = INLINE.exec(text)) !== null) {
    if (match.index > cursor) parts.push(text.slice(cursor, match.index))
    const token = match[0]

    if (token.startsWith('**')) {
      parts.push(
        <strong key={`b${match.index}`} className="font-semibold text-bone">
          {token.slice(2, -2)}
        </strong>,
      )
    } else if (token.startsWith('`')) {
      parts.push(
        <code
          key={`c${match.index}`}
          className="rounded-[5px] bg-white/[0.06] px-1 py-0.5 font-mono text-[12px] text-ink-200"
        >
          {token.slice(1, -1)}
        </code>,
      )
    } else {
      // Source markers are the audit trail, so they are visually distinct from prose
      // rather than buried in it.
      parts.push(
        <span
          key={`s${match.index}`}
          className="mx-0.5 rounded-[4px] bg-ember/10 px-1 py-0.5 font-mono text-[11px] text-ember-soft"
        >
          {token}
        </span>,
      )
    }

    cursor = match.index + token.length
  }

  if (cursor < text.length) parts.push(text.slice(cursor))
  return parts
}

export function Markdown({ source }: { source: string }) {
  const blocks = parseMarkdown(source)

  return (
    <div className="space-y-4">
      {blocks.map((block, index) => {
        if (block.kind === 'heading') {
          const className =
            block.level === 1
              ? 'text-[22px] font-semibold leading-tight tracking-[-0.025em] text-bone'
              : block.level === 2
                ? 'text-[17px] font-semibold leading-snug tracking-[-0.015em] text-bone'
                : 'text-[15px] font-semibold leading-snug text-ink-200'
          const Tag = (`h${block.level}` as unknown) as 'h1'
          return (
            <Tag key={index} className={`${className} pt-2 first:pt-0`}>
              {renderInline(block.text)}
            </Tag>
          )
        }

        if (block.kind === 'list') {
          return (
            <ul key={index} className="space-y-1.5 pl-5">
              {block.items.map((item, itemIndex) => (
                <li key={itemIndex} className="list-disc text-ink-200 marker:text-ink-600">
                  {renderInline(item)}
                </li>
              ))}
            </ul>
          )
        }

        return (
          <p key={index} className="text-ink-200">
            {renderInline(block.text)}
          </p>
        )
      })}
    </div>
  )
}
