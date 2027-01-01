import { useState } from 'react'
import type { ReactNode } from 'react'

import { parseMarkdown } from '../lib/markdown'

/**
 * React-safe markdown block renderer.
 *
 * The deliverable is markdown produced by a model, so it is treated as untrusted text:
 * every string is passed to React as a child, which escapes it. There is no
 * `dangerouslySetInnerHTML` here and no raw HTML pass-through, so a draft containing
 * `<img onerror=...>` renders as visible text rather than as an executed tag.
 */

const INLINE = /(\*\*[^*]+\*\*|\*[^*\n]+\*|`[^`]+`|\[S\d{1,3}\])/g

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
    } else if (token.startsWith('*')) {
      parts.push(
        <em key={`i${match.index}`} className="italic text-ink-200">
          {token.slice(1, -1)}
        </em>,
      )
    } else if (token.startsWith('`')) {
      parts.push(
        <code
          key={`c${match.index}`}
          className="rounded-[5px] bg-badge px-1.5 py-0.5 font-mono text-[12px] text-ink-200"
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
          className="mx-0.5 inline-flex items-center rounded-[4px] bg-ember/10 px-1 py-0.5 font-mono text-[11px] leading-none text-ember-soft"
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

function CodeBlock({ language, code }: { language: string; code: string }) {
  const [copied, setCopied] = useState(false)

  const copy = async () => {
    try {
      await navigator.clipboard?.writeText(code)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1600)
    } catch {
      // Clipboard may be unavailable in restricted contexts.
    }
  }

  return (
    <div className="overflow-hidden rounded-card border border-hairline bg-canvas-subtle">
      <div className="flex items-center justify-between border-b border-hairline bg-surface-subtle px-3 py-1.5">
        <span className="font-mono text-[11px] text-ink-500">{language || 'code'}</span>
        <button
          type="button"
          onClick={() => void copy()}
          aria-label="Copy code"
          className="btn-quiet h-6 px-2 py-0 text-[10.5px]"
        >
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre className="chat-scroll overflow-x-auto px-4 py-3 font-mono text-[12.5px] leading-[1.6] text-ink-200">
        <code>{code}</code>
      </pre>
    </div>
  )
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

        if (block.kind === 'code') {
          return <CodeBlock key={index} language={block.language} code={block.code} />
        }

        if (block.kind === 'table') {
          return (
            <div
              key={index}
              className="chat-scroll overflow-x-auto rounded-card border border-hairline bg-surface"
            >
              <table className="w-full border-collapse text-left text-[13px]">
                <thead className="bg-surface-subtle">
                  <tr>
                    {block.headers.map((header, cellIndex) => (
                      <th
                        key={cellIndex}
                        scope="col"
                        className="border-b border-hairline px-3.5 py-2 text-[12px] font-semibold text-bone"
                      >
                        {renderInline(header)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-hairline">
                  {block.rows.map((row, rowIndex) => (
                    <tr key={rowIndex} className="hover:bg-surface-hover/40">
                      {row.map((cell, cellIndex) => (
                        <td
                          key={cellIndex}
                          className="px-3.5 py-2 align-top tabular-nums text-ink-200"
                        >
                          {renderInline(cell)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }

        if (block.kind === 'list') {
          if (block.ordered) {
            return (
              <ol key={index} className="space-y-1.5 pl-5">
                {block.items.map((item, itemIndex) => (
                  <li key={itemIndex} className="list-decimal text-ink-200 marker:text-ink-500">
                    {renderInline(item)}
                  </li>
                ))}
              </ol>
            )
          }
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

        if (block.kind === 'blockquote') {
          return (
            <blockquote
              key={index}
              className="border-l-2 border-hairline-strong pl-4 italic text-ink-400"
            >
              {renderInline(block.text)}
            </blockquote>
          )
        }

        if (block.kind === 'hr') {
          return <hr key={index} className="border-hairline" />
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
