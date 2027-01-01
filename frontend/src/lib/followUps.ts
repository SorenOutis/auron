import type { RunDetail, RunMode } from './api'

export interface FollowUpSuggestion {
  label: string
  prompt: string
  mode?: RunMode
}

const GENERIC_HEADINGS = new Set([
  'overview',
  'introduction',
  'intro',
  'summary',
  'conclusion',
  'sources',
  'references',
  'deliverable',
  'answer',
  'notes',
  'quick facts',
  'quick facts & history',
])

function cleanHeading(raw: string): string {
  return raw
    .replace(/[*_`#]/g, '')
    .replace(/^\d+[.)]\s+/, '')
    .trim()
}

function extractHeadings(markdown: string): string[] {
  const results: string[] = []
  const regex = /^#{2,3}\s+(.+)$/gm
  let match: RegExpExecArray | null
  while ((match = regex.exec(markdown)) !== null) {
    const cleaned = cleanHeading(match[1])
    if (cleaned.length < 4 || cleaned.length > 48) continue
    if (GENERIC_HEADINGS.has(cleaned.toLowerCase())) continue
    if (!results.includes(cleaned)) results.push(cleaned)
    if (results.length >= 3) break
  }
  return results
}

function wordCount(text: string): number {
  return text.split(/\s+/).filter(Boolean).length
}

/**
 * Generate up to 3 contextual, zero-latency follow-up suggestions from the turn's
 * actual structure, code blocks, headings, sources, and findings.
 */
export function suggestFollowUps(run: RunDetail, workflowTitle: string): FollowUpSuggestion[] {
  if (run.status !== 'completed' && run.status !== 'completed_with_findings') return []
  const text = (run.final_output ?? '').trim()
  if (text === '') return []

  const words = wordCount(text)
  const hasCode = /```[a-zA-Z0-9_+-]*\s*\n[\s\S]*?```/.test(text)
  const hasTable = /^\|.+\|\s*\n\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?/m.test(text)
  const headings = extractHeadings(text)
  const suggestions: FollowUpSuggestion[] = []

  const push = (item: FollowUpSuggestion) => {
    if (suggestions.some((existing) => existing.label === item.label)) return
    if (suggestions.length < 3) suggestions.push(item)
  }

  // 1. Short casual greeting -> crisp starter actions.
  if (
    words < 35 &&
    run.findings.length === 0 &&
    run.sources.length === 0 &&
    !hasCode &&
    headings.length === 0
  ) {
    return [
      {
        label: 'Research a topic',
        prompt: 'Explain a recent technical topic with cited sources.',
        mode: 'research',
      },
      {
        label: 'Compare two options',
        prompt: 'Compare Postgres and SQLite for a small multi-tenant SaaS.',
        mode: 'research',
      },
      {
        label: 'Write or review code',
        prompt: 'Help me design a clean, testable Python module.',
        mode: 'chat',
      },
    ]
  }

  // 2. Unresolved findings -> offer deep verification pass first.
  if (run.findings.length > 0) {
    push({
      label: 'Resolve open findings',
      prompt: `Re-verify and address the ${run.findings.length} unresolved finding(s) in this answer using fresh sources.`,
      mode: 'deep',
    })
  }

  // 3. Code response -> tests & production architecture.
  if (hasCode) {
    const langMatch = /```([a-zA-Z0-9_+-]+)\s*\n/.exec(text)
    const lang = langMatch ? langMatch[1] : 'code'
    push({
      label: 'Add unit tests & edge cases',
      prompt: `Write unit tests and list subtle edge cases for the ${lang} code above.`,
      mode: 'chat',
    })
    push({
      label: 'Production-ready structure',
      prompt: `Show how to structure the ${lang} solution above for a real production project.`,
      mode: 'chat',
    })
  }

  // 4. Structured headings -> targeted deep dives into the actual sections.
  if (headings.length > 0) {
    push({
      label: `Go deeper on ${headings[0]}`,
      prompt: `Go deeper on "${headings[0]}" with concrete examples, nuances, and trade-offs.`,
    })
  }
  if (headings.length > 1) {
    push({
      label: `Practical example: ${headings[1]}`,
      prompt: `Show a concise, practical example covering "${headings[1]}".`,
    })
  }

  // 5. Table -> concrete recommendation.
  if (hasTable) {
    push({
      label: 'Recommend for a small team',
      prompt: 'Based on the comparison above, recommend the best option for a small team and explain why.',
      mode: 'chat',
    })
  }

  // 6. Researched answer -> executive brief.
  if (run.sources.length > 0) {
    push({
      label: '5-bullet executive brief',
      prompt: 'Distill this answer into a crisp 5-bullet executive summary with key takeaways.',
      mode: 'chat',
    })
  }

  // 7. Fallbacks so we always offer helpful next steps.
  const topic = workflowTitle.trim() && workflowTitle.length <= 42 ? workflowTitle.trim() : 'this'
  push({
    label: 'Concrete real-world example',
    prompt: `Give a concrete real-world example applying ${topic}.`,
    mode: 'chat',
  })
  push({
    label: 'Key risks & gotchas',
    prompt: `What are the main risks, pitfalls, or gotchas to watch out for with ${topic}?`,
  })

  return suggestions.slice(0, 3)
}
