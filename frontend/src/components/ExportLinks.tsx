import { api } from '../lib/api'

/**
 * The formats a reader can take away with them.
 *
 * Grouped by what the file is for, because "export" alone does not tell a person which of
 * six links they want: the Word, PDF and PowerPoint files are the deliverable with its
 * evidence, the spreadsheet is the same run as data, and Markdown/JSON are the raw
 * material. They are plain links rather than fetches — the browser already holds the
 * session cookie, so a download needs no JavaScript.
 */
const GROUPS = [
  {
    label: 'Document',
    description: 'The deliverable, its sources and its findings.',
    links: [
      { format: 'docx', text: 'Word', suffix: '.docx' },
      { format: 'pdf', text: 'PDF', suffix: null },
      { format: 'pptx', text: 'PowerPoint', suffix: '.pptx' },
      { format: 'md', text: 'Markdown', suffix: null },
    ],
  },
  {
    label: 'Data',
    description: 'The run as a record: steps, sources, findings, decisions.',
    links: [
      { format: 'xlsx', text: 'Excel', suffix: '.xlsx' },
      { format: 'json', text: 'JSON', suffix: 'full record' },
    ],
  },
] as const

export function ExportLinks({ runId }: { runId: string }) {
  return (
    <dl className="grid gap-3 sm:grid-cols-2">
      {GROUPS.map((group) => (
        <div
          key={group.label}
          className="rounded-xl border border-hairline bg-white/[0.02] p-3.5"
        >
          <dt className="text-[10px] font-semibold uppercase tracking-[0.07em] text-ink-600">
            {group.label}
          </dt>
          <dd className="mt-2">
            <div className="flex flex-wrap items-center gap-1.5">
              {group.links.map((link) => (
                <a
                  key={link.format}
                  href={api.exportUrl(runId, link.format)}
                  className="inline-flex h-7 items-center gap-1 rounded-full border border-hairline bg-white/[0.04] px-2.5 text-[11.5px] font-medium text-ink-300 transition-colors hover:border-hairline-strong hover:bg-white/[0.08] hover:text-bone"
                >
                  {link.text}
                  {link.suffix !== null && (
                    <span className="font-mono text-[9.5px] text-ink-600">{link.suffix}</span>
                  )}
                </a>
              ))}
            </div>
            <p className="mt-2 text-[10.5px] leading-relaxed text-ink-600">
              {group.description}
            </p>
          </dd>
        </div>
      ))}
    </dl>
  )
}
