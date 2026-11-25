import type { ArtifactFormat } from '../../lib/artifacts'

/** One glyph per file kind, so a document row is identifiable before it is read. */
export function ArtifactIcon({
  format,
  className = 'size-4',
}: {
  format: ArtifactFormat
  className?: string
}) {
  const common = {
    viewBox: '0 0 20 20',
    className,
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.5,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
    'aria-hidden': true,
  }

  if (format === 'xlsx') {
    return (
      <svg {...common}>
        <rect x="3" y="3.5" width="14" height="13" rx="2" />
        <path d="M3 7.5h14M8 7.5v9M13 7.5v9M3 12h14" />
      </svg>
    )
  }
  if (format === 'pptx') {
    return (
      <svg {...common}>
        <rect x="2.75" y="3.5" width="14.5" height="10" rx="1.8" />
        <path d="M10 13.5v3M7 16.5h6" />
        <path d="m8.5 6.5 3.5 2-3.5 2v-4Z" />
      </svg>
    )
  }
  if (format === 'pdf') {
    return (
      <svg {...common}>
        <path d="M5 2.75h7l3 3v11.5H5V2.75Z" />
        <path d="M12 2.75v3h3M7.5 10h5M7.5 13h5" />
      </svg>
    )
  }
  return (
    <svg {...common}>
      <path d="M5 2.75h7l3 3v11.5H5V2.75Z" />
      <path d="M12 2.75v3h3M7.5 9.5h5M7.5 12.5h5" />
    </svg>
  )
}
