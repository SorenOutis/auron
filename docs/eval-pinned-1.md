# Eval — pinned-1

- Suite: `golden-v1`
- Model: `gpt-6-luna` (openai)
- Mean score: **96.7** of 100 across 5 tasks
- Tasks meeting expectations: 5/5
- Mechanical items passed: 100.0%
- Tokens: 113628 in / 17461 out

| Task | Status | Score | Findings (h/m/l) | Meets |
|---|---|---|---|---|
| regulatory-threshold | completed | 100 | 0/0/0 | yes |
| contested-evidence | completed | 100 | 0/0/0 | yes |
| evidence-gap | completed | 100 | 0/0/0 | yes |
| fast-moving | completed_with_findings | 83 | 0/2/1 | yes |
| numerical-comparison | completed_with_findings | 100 | 0/2/0 | yes |

## Failed rubric items

- **fast-moving** / `dates-its-claims` (judged): It correctly distinguishes the GPAI duties’ 2 August 2025 start date from the 2 August 2027 transition for pre-existing models, but gives an unsupported 2 December 2026 date for part of Article 50 instead of the governing application date.

_same model as the run; not an independent measurement_
