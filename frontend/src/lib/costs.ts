/**
 * Lightweight USD cost estimates per 1M tokens (input / output).
 * `:free` models and local Ollama runtimes always report $0.00.
 */
const PRICING: { match: RegExp; inputPerM: number; outputPerM: number }[] = [
  { match: /:free$/i, inputPerM: 0, outputPerM: 0 },
  { match: /gpt-4o-mini/i, inputPerM: 0.15, outputPerM: 0.6 },
  { match: /gpt-4o/i, inputPerM: 2.5, outputPerM: 10 },
  { match: /claude.*haiku/i, inputPerM: 0.8, outputPerM: 4 },
  { match: /claude.*sonnet/i, inputPerM: 3, outputPerM: 15 },
  { match: /claude.*opus/i, inputPerM: 15, outputPerM: 75 },
  { match: /gemini.*flash/i, inputPerM: 0.1, outputPerM: 0.4 },
  { match: /gemini.*pro/i, inputPerM: 1.25, outputPerM: 5 },
  { match: /deepseek/i, inputPerM: 0.27, outputPerM: 1.1 },
]

export function estimateCostUsd(
  modelName: string | undefined,
  providerType: string | undefined,
  tokensIn: number,
  tokensOut: number,
): number | null {
  if (providerType === 'ollama') return 0
  if (!modelName) return null
  const rule = PRICING.find((entry) => entry.match.test(modelName))
  if (rule === undefined) return null
  return (tokensIn / 1_000_000) * rule.inputPerM + (tokensOut / 1_000_000) * rule.outputPerM
}

export function formatCostUsd(cost: number | null): string {
  if (cost === null) return '—'
  if (cost === 0) return '$0.00'
  if (cost < 0.01) return `<$0.01`
  return `$${cost.toFixed(2)}`
}
