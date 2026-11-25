/**
 * The Auron mark: a four-point spark on a warm gradient tile. It is the one piece of
 * ornament in the product, and it always means "the agent is here" — never decoration.
 */
export function AuronMark({ size = 'md' }: { size?: 'sm' | 'md' | 'lg' }) {
  const tile = {
    sm: 'size-6 rounded-[8px]',
    md: 'size-7 rounded-[9px]',
    lg: 'size-11 rounded-[13px]',
  }[size]
  const glyph = { sm: 'size-3', md: 'size-3.5', lg: 'size-5' }[size]

  return (
    <span
      className={`flex shrink-0 items-center justify-center bg-gradient-to-br from-[#f7a27f] via-[#e8724c] to-[#a8492f] text-[#24110b] shadow-[0_1px_0_rgba(255,255,255,0.28)_inset,0_5px_16px_rgba(232,114,76,0.14)] ${tile}`}
      aria-hidden="true"
    >
      <svg viewBox="0 0 20 20" className={glyph} fill="currentColor">
        <path d="M10 2.2c.42 4.66 2.72 6.96 7.38 7.38-4.66.42-6.96 2.72-7.38 7.38-.42-4.66-2.72-6.96-7.38-7.38 4.66-.42 6.96-2.72 7.38-7.38Z" />
      </svg>
    </span>
  )
}
