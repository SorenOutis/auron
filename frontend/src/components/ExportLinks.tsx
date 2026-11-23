import { api } from '../lib/api'

/**
 * The formats a reader can take away with them.
 *
 * Grouped by what the file is for, because "export" alone does not tell a person which of
 * five links they want: the Word and PDF files are the deliverable with its evidence, the
 * spreadsheet is the same run as data, and Markdown/JSON are the raw material. They are
 * plain links rather than fetches — the browser already holds the session cookie, so a
 * download needs no JavaScript.
 */
const GROUPS = [
  {
    label: 'document',
    description: 'the deliverable, its sources and its findings',
    links: [
      { format: 'docx', text: 'Word', suffix: '.docx' },
      { format: 'pdf', text: 'PDF', suffix: null },
      { format: 'md', text: 'Markdown', suffix: null },
    ],
  },
  {
    label: 'data',
    description: 'the run as a record: steps, sources, findings, decisions',
    links: [
      { format: 'xlsx', text: 'Excel', suffix: '.xlsx' },
      { format: 'json', text: 'JSON', suffix: 'full record' },
    ],
  },
] as const

export function ExportLinks({ runId }: { runId: string }) {
  return (
    <dl className="flex flex-col gap-3">
      {GROUPS.map((group) => (
        <div key={group.label} className="flex flex-col gap-1 sm:flex-row sm:gap-6">
          <dt className="label-micro shrink-0 text-ink-500 sm:w-20 sm:pt-1">{group.label}</dt>
          <dd className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-[12px]">
            {group.links.map((link, index) => (
              <span key={link.format} className="flex items-baseline gap-3">
                {index > 0 && (
                  <span className="text-ink-700" aria-hidden="true">
                    /
                  </span>
                )}
                <a
                  href={api.exportUrl(runId, link.format)}
                  className="underline decoration-ink-600 underline-offset-4 hover:text-bone"
                >
                  {link.text}
                  {link.suffix !== null && (
                    <span className="ml-1 font-mono text-[10px] text-ink-500">{link.suffix}</span>
                  )}
                </a>
              </span>
            ))}
            <span className="basis-full text-[11px] text-ink-500">{group.description}</span>
          </dd>
        </div>
      ))}
    </dl>
  )
}
