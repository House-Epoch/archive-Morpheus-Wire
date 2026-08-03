# Story Atom v1.2 — As-Built Plan, Operations, and Verification Record

## Document purpose

This document is the **execution and operations authority** for Story Atom **v1.2** in this repository. It is maintained to stay **reflective of the codebase and how the program is run**, not as a frozen pre-implementation wishlist.

| Authority | Role |
|---|---|
| Product northstar | `Story Atom (3).mmap` (workspace copy; product semantics, graph concepts, UX intent) |
| This document | Sequencing, contracts as implemented, ops commands, verification, residual limits |
| Live code + tests | Ground truth when docs lag; update this file when behavior deliberately changes |

**Do not treat older dual-version language as current.** Early drafts separated “app v1.2” from “graph v2.1.” That split was **retired**.

---

## 0. As-built release identity (binding)

| Item | Value |
|---|---|
| Application release | Story Atom **v1.2** |
| Wire / schema / graph format generation | **`schema_version: "1.2"`** everywhere |
| Final graph format | `storyatom.project_graph/v1.2` |
| Producer stamp | `storyatom-v1.2` |
| Schema directory | `schemas/v1.2/` (primary); `schemas/v2.1/` is an interim alias only |
| Python package for v1.2 services | `storyatom.v12` (module name is historical; version strings are 1.2) |
| Cost model | **LLM usage only** (`usage.json` / invoice SKUs). No image-render dollar estimates. |
| Geometry | Coarse six-sector 360° only (`0, 60, 120, 180, 240, 300`). No 3D blocker dependency. |

Constants in code:

```text
storyatom.v12.SCHEMA_VERSION   == "1.2"
storyatom.v12.PRODUCER_VERSION == "storyatom-v1.2"
```

---

## 1. Authority and precedence

1. Explicit operator instructions for the current task.
2. Product northstar map (`Story Atom (3).mmap`) for product semantics.
3. **This document** for ops, sequencing, and as-built contracts.
4. Live repository code and passing tests as evidence of current behavior.

If map and code diverge on product semantics, prefer the map and implement the target with explicit 1.2 versioning/migration. If this document diverges from code after a deliberate change, **update this document**.

### Binding product clarifications (unchanged)

- **Dialogue** is a single canonical `dialogue_turn` registry. Frames/scenes/beats carry **ids/roles only**. Agents own wording; the runtime does **not** mechanically kill runs over exact source-substring / curly-quote matching.
- **Cast/prop state** uses orthogonal axes and **intra-event checkpoints** bound to coverage slots (before/during/after mutations).

### Binding engineering clarifications (as-built)

- **Raw model output validates before normalization.** Invalid wire/payload fails closed.
- **Bad agent output is a prompt/example failure**, not a license to invent silent graph “heals.” Fix `agent_prompts/*` and schema examples; keep validators strict.
- **Dollar cost** is computed only from provider token usage (xAI / DeepSeek), never from fake render budgets.

---

## 2. Repository map (as-built)

### Entry points

| Surface | Path / command |
|---|---|
| CLI | `python -m storyatom` (`storyatom/cli.py`) |
| Web UI | `python -m storyatom serve` → default `http://localhost:8787` |
| Launcher | `launch.bat` (venv, serve, sample run, tests, fixtures A–F) |
| Pipeline | `storyatom/pipeline.py` → `PipelineOrchestrator` |
| Package | `storyatom/graph/coalesce.py` (fail-closed) |
| Sandboxes | `sandboxes/<project_id>/` |

### Phase order (DAG)

```text
world → story → enrich → scenes → beats → frames → package
```

Optional: `--from-phase <phase>` or `--phases …` (must respect DAG order).

### v1.2 service modules (`storyatom/v12/`)

| Module | Responsibility |
|---|---|
| `schema_registry.py` | Draft 2020-12 registry; model wire parse/validate |
| `findings.py` | Typed findings, `ContractError`, `PackageRejected` |
| `contracts.py` | Project contract, creative bundles, hashes, invalidation |
| `scope.py` | Deliverable compiler, selection, estimates, reconciliation |
| `budget.py` | Phase node ledger reserve/transfer/expansion |
| `canon.py` | Evidence, creative deltas, freeze, install |
| `dialogue.py` | Canonical turns, validation, medium projection |
| `state.py` | Temporal reducer, checkpoints, frame state resolve |
| `coverage.py` | Scene shot plan + multi-frame coverage planner |
| `context.py` | Dependency-closed frame context packets |
| `frame.py` | Writable decision vs locked fields |
| `rep.py` | Bounded REP coordination |
| `validation.py` | Soft cinematic findings + legal targeted repair |
| `package_validation.py` | Whole-package v1.2 hard validators |
| `integrity.py` | Ownership, closure, package acceptance gate |
| `prompts.py` | Hermetic prompt projection |
| `migration.py` / `artifacts.py` | Legacy → 1.2 migration and persisted wire validation |
| `publication.py` | Fail-closed publish flag in `status.json` |
| `manifest.py` | Run manifest + phase traces |
| `fixtures.py` | Deterministic fixtures A–F builders |

Legacy path modules still used: `storyatom/graph/normalize.py`, `staging.py`, `ingest/*`, `wiki/*`, `usage/*`, `agents/base.py`, `llm/*`.

### Schemas

- Runtime: `schemas/v1.2/*.schema.json` (20 files).
- Prompt examples: `schemas/*_graph_example.json` (must match selected payload schemas).
- Wire envelope: `schemas/v1.2/model-wire.schema.json` — top-level only: `schema_version`, `producer_version`, `phase`, `payload`.

### Agent prompts

**Product authority:** `Story Atom (3).mmap` SYSTEM PROMPT topics (verbatim).

| Repo file | Mmap topic |
|---|---|
| `output_mandate.md` | GLOBAL OUTPUT AND AUTHORITY MANDATE |
| `world_prompt.md` | WORLD AGENT |
| `story_agent.md` | STORY AGENT |
| `cast_agent.md` | CAST ENRICHMENT AGENT |
| `location_agent.md` / `location_prompt.md` | LOCATION ENRICHMENT AGENT (aliases) |
| `prop_agent.md` | PROP ENRICHMENT AGENT |
| `scene_agent.md` | SCENE AGENT |
| `beat_agent.md` | BEAT AND EVENT AGENT |
| `frame_agent.md` | FRAME DRAFT AGENT |
| `creative/{strict,balanced,creative}.md` | CREATIVE FREEDOM PRESET — * |
| plus TARGET agents | source evidence, coverage planner, REP aggregator, prompt projector, scope planner/reconciler, … |

Install/extract:

```powershell
.\.venv\Scripts\python.exe scripts\_extract_mmap_prompts.py
.\.venv\Scripts\python.exe scripts\_install_mmap_prompts.py
```

Extract dump: `docs/v1.2/mmap-prompt-extract/`.  
**Do not rewrite map prompts for implementation convenience.** If runtime wire differs, fix adapters/code or record a conflict.

Runtime still injects compiled `project_contract` JSON and `context_contract.md` around the map role prompt (slice labels / excerpts).

---

## 3. Non-negotiable as-built behavior

### 3.1 Shared pipeline / project modes

Modes `extraction` | `adaptation` | `original_authoring` route upstream authority, then converge on frozen canon and one cinematic pipeline:

```text
Intake + source grid
  → Project contract (mode, creative_policy, scope_contract, budget_ledger)
  → World → Story (dialogue_turns) → Enrich
  → Freeze canon
  → Scenes → Beats/Events → State checkpoints
  → Scene shot plan → Coverage slots (0..N frames/event)
  → Frame context packets → Frames
  → REP → soft repair → hermetic prompts
  → Fail-closed package → wiki/PDF only if accepted
```

### 3.2 Creative freedom

User chooses **Strict | Balanced | Creative**. Runtime expands to a full `creative_policy` (permissions matrix). Advanced overrides set `customized: true` and keep the preset name. Mandatory anchors override presets.

### 3.3 Scope is executable

Deliverable labels compile to `scope_contract` + `scope_plan` + phase `budget_ledger` (structural **nodes** / frame allocations).  
**Not** a render-dollar estimate. UI shows planning nodes/frame units; **Invoice total** is LLM usage.

### 3.4 Multiple frames per event

Hierarchy: Scene → Beat → Event → Coverage slot → Frame. Coverage planner may emit zero (waiver), one, or many slots per event.

### 3.5 Temporal truth

Deterministic reducer in `state.py`: ordered mutations → before/during/after checkpoints; coverage slots bind checkpoint ids.

### 3.6 REP bounded authority

`rep.py` may patch allowlisted cinematic fields only. Never dialogue, event order/outcome, holders, evidence, or coarse sector truth.

### 3.7 Six-sector geometry

Legal headings only; missing/illegal sector fails package (no silent north default on package path).

### 3.8 Fail-closed packaging

No final `project_graph` / wiki serving when hard findings remain. `package_publication.allowed` must be true for UI graph/wiki delivery.

### 3.9 Agent quality loop

If the model returns illegal wire or semantic dialogue:

1. **Fail** with exact path/code (do not invent content to pass).
2. **Fix** `agent_prompts/*` and/or schema examples.
3. Re-run phase.

Wire-envelope repair (truncated/invalid JSON) may re-ask for a correct envelope; it must not silently invent story facts.

---

## 4. Project contract (as-built shape)

```json
{
  "schema_version": "1.2",
  "producer_version": "storyatom-v1.2",
  "project_id": "…",
  "project_mode": "extraction|adaptation|original_authoring",
  "creative_freedom": "strict|balanced|creative",
  "creative_policy": { "preset": "…", "customized": false, "permissions": {}, "mandatory_anchor_ids": [], "locks": {} },
  "scope_contract": { "narrative_span": "…", "deliverable": "…", "medium": "…", "target_length": {}, "generation_budget": { "nodes": 1000 }, "…": "…" },
  "scope_plan": {},
  "budget_ledger": {},
  "contract_hash": "…"
}
```

`generation_budget` is **structural nodes only**. Money is never stored there.

Compiled summary in `status.json` includes `cost_model: "llm_usage_only"`, `planning_nodes`, `frame_allocation`.

---

## 5. Cost and usage (operations)

| Concern | Owner | Artifact |
|---|---|---|
| LLM call pricing | `storyatom/usage/*` | `sandboxes/<id>/usage.json` (format `storyatom.usage/v4`) |
| Live UI invoice | `status.usage_summary` | Tokens, SKU lines, total USD |
| CLI | `python -m storyatom usage --project <id> [--recompute]` | Invoice tables |

Providers: xAI Grok (world/story/scenes/beats), DeepSeek (enrich/frames) with possible DeepSeek→xAI fallback on balance failure.

---

## 6. Pipeline operations

### Environment

```powershell
cd "<repo root>"
.\.venv\Scripts\Activate.ps1   # or launch.bat
# .env: XAI_API_KEY, DEEPSEEK_API (and optional model overrides)
```

### Commands

```powershell
# Full run
python -m storyatom run path\to\source.docx --name my-run --freedom balanced --scope short_film --project-mode extraction

# Resume / partial
python -m storyatom run --project <project_id> --from-phase story
python -m storyatom run --project <project_id> --phases frames package

# Package only (no LLM)
python -m storyatom package --project <project_id>

# Status / usage
python -m storyatom status --project <project_id>
python -m storyatom usage --project <project_id> --recompute

# Web UI
python -m storyatom serve
# http://localhost:8787
```

`launch.bat` mirrors these (shell, serve, sample run with freedom/deliverable/mode, package, usage, full tests, fixtures A–F).

### Sandbox layout (typical)

```text
sandboxes/<id>/
  status.json
  usage.json
  intake/ …
  source/source_grid.json
  graph/
    project_contract.json
    world.json story.json entities.json scenes.json beats.json frames.json
    canon.json coverage.json state_checkpoints.json …
    project_graph.json story_atom.json   # only after acceptance
    package_rejection.json               # on fail-closed package
    run_manifest.json
  agents/phase_0N_*/raw/*.json prompt_bundle.md
  wiki/project_wiki.pdf                  # only when publication allowed
```

---

## 7. Validation and package gate

| Layer | When | Behavior |
|---|---|---|
| Model wire | After each LLM JSON | `parse_and_validate_model_wire` |
| Phase semantics | e.g. story dialogue | `validate_dialogue`, `validate_source_exactness` |
| Graph integrity | Package | ownership / dangling / wrong type |
| Package v1.2 | Package with frozen canon | `validate_v12_package` |
| Acceptance | End of package | `require_package_acceptance` → write graphs or reject |

Hard findings block publication. Soft cinematic findings may receive **legal** targeted repair in `validation.py` (camera/staging fields only).

---

## 8. Implementation slices (status)

Slices from the original build program are **complete as deterministic + package-path scope**, with live multi-provider full features still operational verification.

| Slice | Goal | Status | Primary proof |
|---|---|---|---|
| 0 | Baseline audit | done | `docs/v1.2/current-state-audit.md`, `tests/test_v12_baseline_audit.py` |
| 1 | Schema registry, fail-closed package, migration | done | `tests/test_v12_slice1_contracts.py` |
| 2 | Project contract, creative, scope, budget | done | `tests/test_v12_slice2_contracts.py` |
| 3–5 | Evidence/canon, dialogue, temporal state | done | `tests/test_v12_slices3_5.py` |
| 6–11 | Coverage, context, REP, validation, prompts, scope recon | done | `tests/test_v12_slices6_11.py` |
| 12 | CLI/UI, migration, manifest, docs | done | CLI flags, templates, README, `manifest.py` |
| Fixtures A–F | Mandatory package proofs | done | `tests/test_v12_fixtures_af.py` |

Ledger: `docs/v1.2/requirements-traceability.md`.

---

## 9. Mandatory fixtures A–F (provider-independent)

Implemented via `storyatom/v12/fixtures.py` and `tests/test_v12_fixtures_af.py`.

| Fixture | Proves |
|---|---|
| A | Lantern handoff: exact dialogue, checkpoints, multi-frame, REP, projections, package + wiki |
| B | Rain condition mid-event + wardrobe stability + persistence |
| C | Strict/Balanced/Creative package outcomes / policy matrix |
| D | Trailer vs short film vs comic selection/grammar differences |
| E | Five hard faults fail package with owner + repair route |
| F | REP convergence + forced oscillation freeze |

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_v12_fixtures_af -v
```

---

## 10. Test and build commands (actual)

No separate formatter/linter/type-checker is configured in-repo.

```powershell
.\.venv\Scripts\python.exe -m compileall -q storyatom
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Observed baseline after v1.2 cutover work: **183** tests OK (re-run after local changes).

Dialogue fail-closed:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_dialogue_self_repair -v
```

Logs for long runs: `C:\Users\Nikoles\Dropbox\01-Central-Docs\story-atom\logs\`.

---

## 11. Migration

| Source | Behavior |
|---|---|
| Unversioned phase roots | Validate, stamp 1.2, migration report under `graph/migrations/` |
| Final `storyatom.story_atom/v1` / `project_graph/v1` | Require explicit project contract; emit `storyatom.project_graph/v1.2` |
| Interim dual stamp `project_graph/v2.1` or `schema_version: "2.1"` | Restamp to **1.2** and revalidate |

Ambiguous invented fields are rejected, not guessed.

---

## 12. Live-provider residual

Deterministic contracts and fixtures are CI-complete without paid keys.

Remaining operational check:

```powershell
python -m storyatom run samples\short_story.txt --name v12-live-smoke --freedom balanced --scope short_film --project-mode extraction
# or a real source, e.g. a local .docx
```

Requires `XAI_API_KEY` and `DEEPSEEK_API`. Failures on live runs should be diagnosed as **prompt/example** or true code bugs — not patched by inventing dialogue or defaults.

---

## 13. Completion rubric (as-built)

| Category | As-built expectation |
|---|---|
| Architecture | One pipeline; evidence/canon/cinematic split in final graph |
| Contracts | 1.2 schemas + wire validation before normalize |
| Creative freedom | Three presets + overrides + anchors |
| Scope | Compiler changes selection/allocations; planning nodes not render $ |
| Dialogue | One registry; exact source text; refs downstream |
| State | Axes + checkpoints + package replay checks |
| Cinematic | Multi-frame coverage; sealed plan; context packets |
| REP | Bounded allowlist; max rounds; oscillation exit |
| Prompting | Hermetic projections; no locked lettering in art prompt |
| Reliability | Fail-closed package; fixtures A–F; LLM invoice only |
| Agent quality | Bad output → fix prompts/examples; validators stay strict |

---

## 14. Final report checklist (Section 23 legacy)

When reporting a v1.2 implementation or ops change, include:

1. Outcome summary  
2. Architecture touched  
3. Design decisions  
4. Files/modules  
5. Schema/migration impact  
6. Test commands + exact totals  
7. Fixture A–F if package-relevant  
8. Critic findings if used  
9. Limits outside scope  
10. Live-provider residual  
11. Run instructions  
12. Ledger path: `docs/v1.2/requirements-traceability.md`

---

## 15. Historical note (retired)

The following language is **obsolete** and must not be reintroduced:

- Separate “canonical generation v2.1” vs “app v1.2” as current dual identity  
- UI “estimated renders · $25” as program cost  
- Silent normalization of missing required dialogue fields into plausible values  
- Prompt mandate still advertising `schema_version: 2.1`

---

## 16. Paste-in operating prompt (current)

```text
You are the Story Atom v1.2 implementation/ops agent in this repository.

Authority: Story Atom (3).mmap (product) + story_atom_v1.2.md (as-built ops).
Canon/wire version is 1.2 for all. Cost is LLM usage only.

Preserve dirty worktree changes. Use .venv\Scripts\python.exe.
Commands: unittest discover -s tests; compileall storyatom; storyatom CLI/serve.

Fail closed on invalid model wire and unresolved hard findings.
If agents return bad JSON/fields, fix agent_prompts and schema examples — do not invent story content to pass validators.
Keep six-sector geometry; no 3D dependency.
Update docs/v1.2/requirements-traceability.md when behavior changes.
```
