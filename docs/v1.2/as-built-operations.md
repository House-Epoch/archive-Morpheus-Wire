# Story Atom v1.2 — as-built operations quickref

Companion to `story_atom_v1.2.md`. Keep this short and operational.

## Version

- Everything: **`schema_version` / format generation = 1.2**
- Final graph: `storyatom.project_graph/v1.2`
- Schemas: `schemas/v1.2/`
- Producer: `storyatom-v1.2`

## Cost

- **Only LLM usage** priced (`usage.json`, UI invoice, `storyatom usage`).
- Planning “nodes / frame units” are structural budgets, not dollars.

## Run

```powershell
.\.venv\Scripts\Activate.ps1
python -m storyatom run <sources> --name <name> --freedom balanced --scope short_film --project-mode extraction
python -m storyatom serve
python -m storyatom package --project <id>
python -m storyatom usage --project <id> --recompute
```

Or `launch.bat`.

## Test

```powershell
python -m compileall -q storyatom
python -m unittest discover -s tests -v
python -m unittest tests.test_v12_fixtures_af -v
```

## Agent quality

Invalid agent output → fix `agent_prompts/*` and schema examples. Do not silently rewrite dialogue or invent required fields.

## Traceability

`docs/v1.2/requirements-traceability.md`

## AI-first authority (post-PR correction)

- **AI owns** semantic interpretation, coverage density, dialogue performance, state meaning, camera/REP/prompt art.
- **Runtime owns** phase order, IDs, references, persistence, hashes, scheduled-job completion, review-round bounds.
- Package publication uses `technical_status` + `ai_review`; semantic findings never alone reject packaging.
- Support roles: scope_planner, scope_reconciler, event_state_inference_agent, scene_cinematography_director, coverage_planner, rep_textual_aggregator, continuity_repair_agent, prompt_projector (materialized under `graph/ai_roles/`).
