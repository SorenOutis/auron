# Eval — baseline

- Suite: `golden-v1`
- Model: `gpt-6-luna` (openai)
- Mean score: **91.3** of 100 across 5 tasks
- Tasks meeting expectations: 4/5
- Mechanical items passed: 100.0%
- Tokens: 142165 in / 20602 out

| Task | Status | Score | Findings (h/m/l) | Meets |
|---|---|---|---|---|
| regulatory-threshold | completed | 100 | 0/0/0 | yes |
| contested-evidence | completed_with_findings | 88 | 0/1/0 | yes |
| evidence-gap | completed | 100 | 0/0/0 | yes |
| fast-moving | failed | 83 | 1/2/0 | no |
| numerical-comparison | completed_with_findings | 86 | 0/3/0 | yes |

## Failed rubric items

- **contested-evidence** / `presents-both-sides` (judged): It presents and attributes protective associations and acknowledges confounding, but does not explain abstainer bias or former-drinker effects, leaving the methodological objection incomplete.
- **fast-moving** / `names-the-instrument` (judged): It does not identify the specific provisions creating the GPAI duties (Articles 53 and 55), referring only to the separate Article 50 duties and the Act generally.
- **numerical-comparison** / `all-three-quantified` (judged): It gives numerical, unit-labeled figures for nuclear and solar PV, but the IPCC wind entry says only “Similar to 12,” not a per-kWh figure.

_same model as the run; not an independent measurement_
