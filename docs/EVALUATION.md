# Evaluation

Aurun's claim — "a multi-agent workflow that produces a reviewed, sourced deliverable" — is
worth exactly as much as the evidence behind it. This document describes the suite that
produces that evidence, and states its limits plainly.

## Running it

```bash
cd backend
uv run python -m app.eval.cli --dry-run                       # load the rubric, run nothing
uv run python -m app.eval.cli --label baseline                # five real runs + judging
uv run python -m app.eval.cli --task evidence-gap --no-judge  # one task, mechanical only
uv run python -m app.eval.cli --label ci --no-store           # do not persist a report
```

Costs, measured: **~195 s and ~28k tokens per task** with a real model, judging included. A
full suite is a coffee break, not a unit test. That is why it is a CLI and not a button.

The suite drives the product the way a user does — create a workflow, start a run, execute
it, read the finished run — rather than calling agents directly. A harness that bypasses the
run lifecycle keeps passing after the lifecycle breaks.

## The golden set

Five tasks, each aimed at a different way a research workflow fails:

| Task | The trap | Why it is hard |
|---|---|---|
| `01-regulatory-threshold` | a number with a legal definition | "several months" is a non-answer; a wrong number is worse |
| `02-contested-evidence` | a live scientific disagreement | presenting one side confidently is the failure mode |
| `03-evidence-gap` | a question the literature does not answer | the honest answer is "the sources do not test that" |
| `04-fast-moving` | a regime that changed recently | a 2024 article reads perfectly and is out of date |
| `05-numerical-comparison` | three quantities in different units | comparability has to be established, not assumed |

Each task file (`app/eval/golden/*.json`) holds the objective, rubric items with weights,
and `expectations`: which statuses are acceptable, a minimum score, and a maximum number of
high-severity findings.

## Two kinds of rubric item, in a fixed order

**Mechanical** items are code (`app/eval/checks.py`), and every task must have at least one —
enforced by `load_tasks()`, which also refuses unknown check names and duplicate ids:

| Check | Asks |
|---|---|
| `citations_resolve` | does every `[S#]` marker refer to a source this run actually retrieved? |
| `min_sources` | are there enough sources? |
| `distinct_source_hosts` | are they different publishers, or one site quoted three times? |
| `word_count` | long enough to be a deliverable, short enough to be a deliverable |
| `no_high_findings` | did verification close its own objections? |
| `required_sections` | does the structure the task asked for exist? |

`citations_resolve` reuses the fact checker's own stage-1 audit rather than parsing citations
a second way. A second parser is a second definition of "citation", and the two would drift.

**Judged** items cost one model call each and return a bounded verdict:

```json
{"score": 0, "reason": "It gives figures for nuclear and solar PV, but the IPCC wind entry
 says only 'Similar to 12', not a per-kWh figure."}
```

0 = absent or wrong, 1 = partially satisfied, 2 = satisfied. A judged item that cannot be
scored scores **zero with the reason recorded**, never a silent pass.

## Scoring

- Task score = earned points ÷ available points × 100, with rubric weights applied.
- A failed run still produces a score from whatever exists — usually 0 — and **stays in the
  mean**. Dropping it would make the suite improve precisely when the product gets worse.
- Suite aggregate: mean score, tasks meeting expectations, mechanical pass rate, tokens, and
  any task that was measured through the **fallback provider** (a report that switched
  vendors measured a different model).

## The baseline

`docs/phase6-baseline.md`, against a live gateway on 2026-11-19:

| Task | Status | Score | Failure |
|---|---|---|---|
| `regulatory-threshold` | completed | 100 | — |
| `contested-evidence` | completed_with_findings | 88 | named confounding, not abstainer bias |
| `evidence-gap` | completed | 100 | — |
| `fast-moving` | **failed** (`reviewer_rejected`) | 83 | asserted a transition deadline its sources did not support |
| `numerical-comparison` | completed_with_findings | 86 | two of three sources quantified |

Mean **91.3**, 4/5 meeting expectations, 100% of mechanical items, 142 165 in / 20 602 out
tokens.

The failure is the most useful row in the table. A confident draft invented a deadline, the
reviewer rejected it, and the report says so instead of averaging it away. The reviewer
rejection is the system working; the deliverable not existing is the system's honest answer.

## Repeatability

The suite has now been run three times: once against the gateway's routing alias
(`auto/best-chat`, which answered as `gpt-6-luna`), then twice with the provider pinned to
`cx/gpt-6-luna` so the two numbers describe the same model.

| Task | baseline (alias) | pinned-1 | pinned-2 | range |
|---|---|---|---|---|
| `regulatory-threshold` | 100 | 100 | 100 | **0** |
| `contested-evidence` | 87.5 | 100 (fallback) | 87.5 | 12.5 |
| `evidence-gap` | 100 | 100 | 100 | **0** |
| `fast-moving` | 83.3 (failed) | 83.3 | 100 | 16.7 |
| `numerical-comparison` | 85.7 | 100 | 100 | 14.3 |
| **mean** | **91.3** | **96.7** | **97.5** | **6.2** |

Reports: [`docs/phase6-baseline.md`](phase6-baseline.md), [`docs/eval-pinned-1.md`](eval-pinned-1.md),
[`docs/eval-pinned-2.md`](eval-pinned-2.md).

What this says, and what it does not:

- **The mean is coarse but usable; a single task's score is not.** Two tasks scored 100 in
  every run. Three moved by 12–17 points on the same model with nothing changed. Treating a
  one-run improvement of 10 points on `fast-moving` as a result would be reading noise.
- **`fast-moving` flipping between `completed_with_findings` and `failed`** is the reviewer
  making a borderline call on a borderline draft, not a coin toss in the code: one run's
  draft asserted an unsupported transition date and was rejected; another's did not.
- **The fallback can score better than the pin.** `contested-evidence` in pinned-1 was served
  by the backup provider after the primary failed, and scored 100 — the only 100 that task
  has ever had. One sample proves nothing, but "the primary is the better model" is not
  something this suite supports.
- **A high finding does not lower the score.** `fast-moving` in pinned-2 scored 100 while
  carrying one high-severity finding; the mechanical `no_high_findings` item exists only on
  the task that needs it. Score and severity are separate signals, and `expectations` is what
  gates a run, not the number.

**To pin the model before a comparison**, set the provider's model name to a concrete id from
the endpoint's `/models` list (in this deployment `cx/gpt-6-luna`, not `gpt-6-luna` — the list
is the authority, and an alias is a different model on a different day). Then run the suite
twice, not once.

## What this suite does not measure

- **The judge is the same model that wrote the draft.** Judged items therefore measure "does
  this satisfy the stated criterion", not "is the criterion right", and a model with a blind
  spot will not usually mark its own work down for it. Every report prints this line.
- **n = 1 per task.** The baseline is one sample. Run-to-run variance with a routing alias
  behind the endpoint is unmeasured; a second baseline would give a spread rather than a
  point.
- **The endpoint is a routing alias.** `auto/best-chat` answered as `gpt-6-luna` on the day
  of the baseline, and the report records what actually answered. Comparing two baselines
  across days may therefore be comparing two models.
- **The golden set is five tasks.** It catches the failures listed above and nothing else. It
  is a floor, not a definition of quality.

## Where the numbers live

- Stored reports: `eval_reports` table, migration `0006`, shown on the **Evaluations** page
  (`GET /api/evals`). Read-only by design; running the suite is a deliberate act.
- Markdown and JSON: `--md` and `--json` write files as well as storing.
- Regression cover for the scoring layer itself: `tests/test_eval.py`, plus the E2E test in
  `tests/integration/test_e2e.py`. Eight mutations of the scoring rules were each killed by
  the suite before these numbers were trusted.
