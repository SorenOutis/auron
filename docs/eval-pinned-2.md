# Eval — pinned-2

- Suite: `golden-v1`
- Model: `gpt-6-luna` (openai)
- Mean score: **97.5** of 100 across 5 tasks
- Tasks meeting expectations: 5/5
- Mechanical items passed: 100.0%
- Tokens: 123018 in / 17251 out

| Task | Status | Score | Findings (h/m/l) | Meets |
|---|---|---|---|---|
| regulatory-threshold | completed | 100 | 0/0/0 | yes |
| contested-evidence | completed_with_findings | 88 | 0/1/1 | yes |
| evidence-gap | completed | 100 | 0/0/0 | yes |
| fast-moving | completed_with_findings | 100 | 1/2/0 | yes |
| numerical-comparison | completed_with_findings | 100 | 0/4/0 | yes |

## Failed rubric items

- **contested-evidence** / `presents-both-sides` (judged): It attributes evidence of protective associations to the 2013 review and National Academies, and notes lifestyle confounding and Mendelian-randomization objections, but does not explicitly address abstainer bias or former-drinker effects.

_same model as the run; not an independent measurement_
