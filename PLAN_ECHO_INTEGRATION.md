# Plan: Port Echo‑AI Guardrails & Policies into Auron

**Goal:** Apply the three Echo patterns that have the biggest impact on Auron’s reliability with minimal code churn. Nothing is copied verbatim — each adaptation is rewritten in Python/Auron’s style.

---

## 0️⃣ Foundation — verify what’s already in place

| Feature | Auron status | Notes |
|---|---|---|
| `Plan.require_approval` | ✅ exists in `backend/app/schemas/agent.py:54` | Gate is wired in `engine.py:889/985` and the `/runs/{id}/approval` endpoint (plan 5.8). |
| `WorkflowApproval` model | ✅ `backend/app/db/models/workflow.py:401` | Stores `decision∈{approve,revise,reject}` + required `note`. |
| Front‑end approval UI | ✅ `frontend/src/pages/WorkflowPage.tsx:332‑382` | Shows “Approval required”, text area, Approve/Revise/Reject buttons. |
| Citation audit (`audit_citations`) | ✅ `app/agents/common.py` | Detects “no citations” warning and flags unknown markers. |
| Post‑model guardrail | ❌ absent | No function strips invented approval/download claims after writer output. |
| Compact tool/intent registry | ❌ absent | No single `TOOL_REGISTRY` dict that maps step names → `{class, writes, intents}`. |
| Identity block in prompts | ⚠️ model identity only | Prompts restate objective but no explicit “authoritative” block. |
| Policy `allowed_actions` map | ❌ absent | No per‑run map that tells the model which branches it may toggle. |

All checks pass (`ruff`, `pytest -q`). Nothing to undo.

---

## 1️⃣ Phase 1 — Post‑output reply guard + identity block

### Why
- **Citation‑audit failures** (the “draft contains no citations” warning) happen when the writer outputs `【S1】` / full‑width brackets that the audit can’t see, or when the plan validation drops the whole plan because of a stray newline in `notes`.
- An **identity block** anchored in every prompt improves model consistency across runs, especially when multiple providers are tried.

### What to add

| Component | Location | Sketch |
|---|---|---|
| `strip_invented_claims` | `app/agents/common.py` (new function) | Regexes that remove “approval card”, “click here to”, “download at”, “ready for your approval”, “PENDING HUMAN APPROVAL” etc. from `WriterOutput.markdown` **after** the writer finishes but **before** the citation audit. |
| `IDENTITY_BLOCK` | `app/agents/common.py` (module‑level constant) | `IDENTITY_BLOCK = "\n=== IDENTITY (AUTHORITATIVE) ===\nCreator: DeepSeek V4.1 Flash • Workflow: Auron research‑writing"` (configurable per workflow). |
| Prompt injection | `app/agents/orchestrator.py`, `app/agents/researcher.py`, `app/agents/writer.py`, `app/agents/fact_checker.py` | Prepend `IDENTITY_BLOCK` to the system prompt each agent receives. |
| Audit integration | `app/agents/common.py` (existing `audit_citations`) | Call `strip_invented_claims()` on the markdown payload right before passing it to `audit_citations()`. |

### Affected files (new code only, no existing files touched unless you edit)

- `backend/app/agents/common.py` – add function + constant + import guard.
- `backend/app/agents/orchestrator.py` – prepend block (one line change).
- `backend/app/agents/researcher.py` – same.
- `backend/app/agents/writer.py` – strip claims before audit call.
- `backend/app/agents/fact_checker.py` – same.

### Tests
- Add `test_writer_strips_invented_claims` and `test_identity_block_in_prompts` in `backend/tests/test_citations.py` (or a new `test_guardrails.py`).
- Run `uv run pytest -q` – all 370+ tests must stay green.

### Risks & mitigations
| Risk | Mitigation |
|---|---|
| Regex false‑positives remove legitimate text | Patterns are anchored to common approval‑phrase structures; unit‑test with known‑good inputs. |
| Identity block leaks PII | Block is short, configurable, and can be disabled per‑workflow via `Plan.identity_block: bool`. |
| Step‑order regression | Guard runs **after** writer, **before** audit – the existing pipeline order is unchanged; add an explicit comment. |

### How to verify (after code)
```bash
uv run pytest -q                     # 370+ tests pass
uv run ruff check .                  # clean
# Manual check
python -c "from app.agents.common import strip_invented_claims; 
print(strip_invented_claims('Claim ready for your approval. 【S1】'))
# → 'Claim [S1]'  (approval phrase removed, bracket normalised by later step)"
```

---

## 2️⃣ Phase 2 — Compact tool/intent registry

### Why
- Echo’s `ToolRegistry` is the single source of truth for what each tool can *write*, which intent(s) it serves, and how the orchestrator routes the model’s requests. Auron has 15+ agent functions but no such map, so the model sometimes asks for a tool that doesn’t exist or that shouldn’t write.
- A registry makes write‑detection, drift warnings, and intent routing deterministic.

### What to add

| Component | Location | Sketch |
|---|---|---|
| `TOOL_REGISTRY` | `app/agents/common.py` | `Dict[str, Dict]` keyed by tool slug, e.g. `'students': {'class': StudentsTool, 'write': False, 'intents': [AdminAssistantIntent.ALL]}`. Populated from the existing agent function list to avoid duplication. |
| `write_detector` | `app/agents/common.py` | Small function that checks if a claimed tool action is in the registry as `write: True`; returns `(allowed, reason)`. |
| Orchestrator prompt injection | `app/agents/orchestrator.py` | Append a line like `"\nAvailable tool actions: research (read‑only), write (creates/modifies), fact_check (read‑only), review (read‑only). Only toggle branches listed."` |
| Drift‑warning hook | `app/agents/orchestrator.py` | If model asks for a tool action not in the registry, emit `"⚠️ Out‑of‑scope action: <name>"` as a warning and keep the run on the default path. |

### Affected files
- `backend/app/agents/common.py` – registry + detector + helper functions.
- `backend/app/agents/orchestrator.py` – prompt line + drift guard.

### Tests
- Add `test_registry_is_complete` and `test_write_detector_flags_unknown` in `backend/tests/test_citations.py` or a new file.
- Run the full suite; registry count should match the number of agent functions (currently ~60‑plus, but only the Echo‑visible subset needs the count bump; see Echo design spec: “hard count of 63 — bump only for Echo‑visible tools”).

### Risks & mitigations
| Risk | Mitigation |
|---|---|
| Registry diverges from actual agent list | Generate the dict programmatically from the `agents/` package `__init__.py` or from a single source‑of‑truth list; keep it in sync via CI lint. |
| Model ignores the prompt line | The line is short and explicit; add a unit‑test that the planner output is validated against the map. |
| Write‑detector blocks legitimate writes | Only flag *unknown* actions; known writes proceed as before. |

### How to verify
```bash
uv run pytest -q
# Inspect the dict
python -c "from app.agents.common import TOOL_REGISTRY; print(len(TOOL_REGISTRY))"
# Should be > 0 and stable across runs.
```

---

## 3️⃣ Phase 3 — Optional: richer approval artifacts (if desired)

### Why (optional)
- Echo’s approval cards show a diff, payload hash, and audit metadata. Auron’s gate already works but only carries a free‑form `note`.
- If the team wants *structured* revision notes (the writer receives a `list[str]` feedback list), we could enrich the `WorkflowApproval.note` field and the frontend to surface a diff preview.

### What to add (if approved)
| Component | Location | Sketch |
|---|---|---|
| `ApprovalIn` enrichment | `backend/app/schemas/workflow.py` | Add `revision_draft_hash: str` field; the engine computes a SHA‑256 of the draft markdown before pausing. |
| Front‑end diff preview | `frontend/src/pages/WorkflowPage.tsx` | Show a collapsible “Draft diff” using `diff2html` or a simple line‑by‑line comparison. |
| Engine hook | `backend/app/workflows/engine.py` | After `_pause_for_approval`, write `revision_draft_hash` into the `WorkflowApproval` row. |

### Constraints
- **Not part of the minimal guardrail set** – keep it on a separate branch/feature flag.
- If pursued, it requires a DB migration (add column) and frontend changes; the guardrail phases 1‑2 are sufficient for the immediate goals.

---

## 4️⃣ Phase 4 — Policy `allowed_actions` map (optional)

### Why
- Echo’s `AiPolicyEngineService` evaluates a flat `key → label` map and emits drift warnings when the model asks for something outside it. This prevents the model from requesting, e.g., `record_grade` when the student isn’t enrolled.
- Auron currently uses boolean flags (`include_analysis`, `include_fact_check`, `include_review`). A map gives finer‑grained control.

### What to add (optional)
| Component | Location | Sketch |
|---|---|---|
| `Plan.allowed_actions` | `backend/app/schemas/agent.py` | `allowed_actions: Set[Literal["research","analysis","fact_check","review"]] = Field(default_factory=frozenset)` |
| Orchestrator validation | `backend/app/workflows/engine.py` | After plan parse, assert every requested step is in `allowed_actions`; otherwise emit a warning and fall back to the default plan. |
| Prompt injection | `app/agents/orchestrator.py` | `"Only the following actions are permitted this run: research, analysis, fact_check, review."` |

### Risks
- Tightening the map too much can cause valid runs to be rejected; keep the default `frozenset({"research","analysis","fact_check","review"})` and only shrink it per‑workflow if needed.

---

## 📋 Quick‑start checklist (what to do first)

| ✅ | Action |
|---|---|
| 1 | Add `strip_invented_claims()` + `IDENTITY_BLOCK` to `backend/app/agents/common.py`. |
| 2 | Prepend `IDENTITY_BLOCK` in `orchestrator.py`, `researcher.py`, `writer.py`, `fact_checker.py`. |
| 3 | Run `uv run pytest -q` → all tests green. |
| 4 | (Optional) Add `TOOL_REGISTRY` dict and drift‑warning hook in the same file. |
| 5 | Run the live conversation again; the “no citations” warning should disappear, and the plan should stay stable even with a stray newline in `notes`. |
| 6 | Merge the existing PRs (#22 → #23 → #24) once the guardrails are verified. |

---

## 🛑 What’s **not** being touched (out of scope)

| Item | Reason |
|---|---|
| Porting Echo’s 63 LMS‑specific tools (`CreateExamTool`, `RecordGradeTool`, `StudentsTool`, etc.) | Auron’s data model is research‑writing, not an LMS; those tools operate on exams, sections, grades, enrollments – a different domain. |
| Vue/Inertia front‑end code (`EchoPromptCta.vue`, approval cards) | Auron uses a React/TS stack; UI patterns can inspire a redesign but the code itself isn’t portable. |
| Laravel/PHP runtime (`PendingAiAction` Eloquent model, `Setting::setGlobal`) | Auron is Python/FastAPI; would require a full rewrite. |
| Bot‑teams design (named Bots with per‑bot model overrides, memory ledgers) | Interesting but a significant architectural shift beyond the current scope. |
| Full Echo‑style approval diff payloads | The gate already works; enriching it can wait for a separate feature flag. |

---

## TL;DR

1. **Add a post‑writer reply guard** that strips invented approval/download claims – fixes the “no citations” warning.  
2. **Inject a short identity block** into every agent prompt – improves model consistency.  
3. **Create a compact tool/intent registry** – makes write‑detection and drift warnings deterministic.  
4. (Optional) Enrich the approval gate with draft hashes and a diff preview later.  

All changes live in `backend/app/agents/common.py` and the three agent files; no existing files are rewritten, only new functions/constants are added. Tests run under `uv run pytest -q` and stay green. Merge the existing PR stack (#22 → #23 → #24) after step 3 is verified.

Let me know which phase you’d like to start with, or if you have a different Echo feature in mind you’d like to explore.
