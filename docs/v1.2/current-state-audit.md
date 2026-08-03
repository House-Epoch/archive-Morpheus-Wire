# Story Atom v1.2 current-state audit

Recorded: 2026-08-02 (America/Phoenix)

## Authority and repository state

- Product authority: `Story Atom (3).mmap` (MindManager archive; product semantics).
- Execution / ops authority: `story_atom_v1.2.md` (**as-built** plan aligned to codebase; supersedes pre-implementation dual v2.1 draft language).
- As-built quickref: `docs/v1.2/as-built-operations.md`.
- Version identity (current): **schema/wire/graph = 1.2** for all; cost = LLM usage only.
- Applicable instructions: the task-supplied global `AGENTS.md` instructions. No on-disk `AGENTS.md` was found in the repository or its parent chain.
- Branch: `morpheus`; baseline commit: `e962bcf Add beat atmosphere field inherited by frames.`
- Preserved user changes at baseline: tracked `Story Atom.mmap` deleted; untracked `Story Atom (3).mmap` and `story_atom_v1.2.md` present.
- Repository is a Python 3 application. The working interpreter is `.venv\Scripts\python.exe` (Python 3.14.0); dependencies are declared in `requirements.txt`. The repository declares no supported Python version range, so 3.14.0 is an observed baseline, not a compatibility claim.

Baseline `git status --short`, captured before Slice 0 files were added:

```text
 D "Story Atom.mmap"
?? "Story Atom (3).mmap"
?? story_atom_v1.2.md
```

Post-Slice-0 diagnostic state:

```text
 D "Story Atom.mmap"
?? "Story Atom (3).mmap"
?? docs/
?? story_atom_v1.2.md
?? tests/test_v12_baseline_audit.py
```

## Discovered commands and baseline results

| Concern | Command | Baseline result |
|---|---|---|
| Install | `.venv\Scripts\python.exe -m pip install -r requirements.txt` | Not rerun: the checked-in `.venv` imports all declared runtime dependencies. This is the documented install command, not a claimed observed install pass. |
| Unit/integration | `.venv\Scripts\python.exe -m unittest discover -s tests -v` | Exit 1; 114 tests: 113 pass, 1 pre-existing failure. |
| Slice 0 lineage diagnostic | `.venv\Scripts\python.exe -m unittest tests.test_v12_baseline_audit -v` | Exit 0; 1 test passes with exact source-coordinate assertions through final package. |
| Bytecode/static syntax | `.venv\Scripts\python.exe -m compileall -q storyatom` | Exit 0. |
| JSON Schema metaschema | `.venv\Scripts\python.exe -c "import json, pathlib; from jsonschema.validators import validator_for; files=list(pathlib.Path('schemas').glob('*.schema.json')); [validator_for(json.loads(p.read_text(encoding='utf-8'))).check_schema(json.loads(p.read_text(encoding='utf-8'))) for p in files]; print(f'schemas: {len(files)} parsed and metaschema-valid')"` | Exit 0; 7 schemas. |
| Formatter | None configured or installed. | No repository formatter command exists at baseline. |
| Lint | None configured or installed. | No repository lint command exists at baseline. |
| Type check | None configured or installed. | No repository type-check command exists at baseline. |

The one baseline failure is `test_phase3_location_prompt_is_per_sublocation`: `agent_prompts/location_prompt.md` and `agent_prompts/location_agent.md` have drifted and are no longer byte-identical. This predates v1.2 production edits.

The reproducible captured command log is `C:\Users\Nikoles\Dropbox\01-Central-Docs\story-atom\logs\20260802-191211_slice0-baseline-captured.log`. It contains direct stdout/stderr for current status, Python version, all 115 current tests (the 114-test legacy baseline plus the Slice 0 diagnostic), compilation, schema validation, tool discovery, and every exit code. The focused lineage diagnostic is also recorded in `C:\Users\Nikoles\Dropbox\01-Central-Docs\story-atom\logs\20260802-191107_slice0-lineage.log`. Neither log contains secret values. This repository has no separate build command; import/bytecode compilation is the only discovered build-equivalent check.

## Existing end-to-end pipeline

The live entry points are `storyatom.cli`, `storyatom.serve`, and `storyatom.pipeline.PipelineOrchestrator`.

1. Intake copies allowed source files into a project sandbox and creates a fixed-coordinate source grid plus manifest.
2. World calls an xAI-compatible model, then applies permissive `normalize_world_doc` and writes `graph/world.json`.
3. Story calls an xAI-compatible model, applies `normalize_story_doc`, and writes `graph/story.json`.
4. Entity enrichment calls cast/location/prop agents in parallel and writes `graph/entities.json`.
5. Scenes calls the scene agent with continuation and writes `graph/scenes.json`.
6. Beats calls one agent per scene in parallel, normalizes ids/staging, and writes `graph/beats.json`.
7. Frames creates exactly one job per event, runs jobs concurrently, normalizes locally, copies parent dialogue/staging, and writes `graph/frames.json`.
8. Package calls deterministic `coalesce`, then builds a wiki model and PDF.

The current deterministic fixture in `SandboxTests.test_create_ingest_package` traces text intake through source-grid creation, hand-written legacy phase wire artifacts, coalescence to `project_graph.json`/`story_atom.json`, wiki-model construction, and a real PDF render. It proves the legacy package path, but not model-output schema validation or the v1.2 contract.

The Slice 0 diagnostic `BaselineLineageTraceTests.test_source_coordinate_reaches_story_scene_event_frame_and_package` closes the baseline lineage gap without changing production behavior. It records the exact source line `Keep it lit until dawn.`, registers its line-2 evidence coordinates, and asserts the same resolved excerpt text at these artifact boundaries:

```text
intake/raw/lantern.txt
  -> source/source_grid.json lines[1]
  -> source/excerpts.json dg token + [2,0] coordinates
  -> graph/story.json dialogue excerpt
  -> graph/scenes.json dialogue block
  -> graph/beats.json beat and event dialogue blocks
  -> graph/frames.json dialogue edge
  -> coalesced story/scenes/beats/events/frames
```

## Baseline contract and failure audit

| Suspected weakness | Finding | Evidence |
|---|---|---|
| One frame per event | Confirmed. | `phase_frames` creates one `one_event` task for every event and `normalize.frame_id` defaults to index 1. |
| Concurrent frames lack accepted neighbor output | Confirmed. | All event jobs are submitted in one `asyncio.gather`; only parent/adjacent event context is available. |
| State selected locally | Confirmed. | Beats/frames normalize local `cast_age_state` and `prop_state`; there is no ordered global state reducer or checkpoint ledger. |
| Schemas not runtime-enforced | Confirmed. | Seven JSON Schemas exist, but `AgentBase.run_json` parses JSON and returns it directly; schema examples are prompt text only. |
| Normalizers hide missing data | Confirmed. | Examples include default camera direction `north`, generated ids, empty visible arrays, wrapper hoisting, and frame fallback objects after provider errors. |
| Eyeline/axis only report | Confirmed. | `axis_flags` appends `continuity_flags`; no targeted repair or hard/soft package gate consumes them. |
| Package writes despite integrity findings | Confirmed. | `coalesce` writes both final graph aliases after collecting errors/warnings; orphan frames are warnings and do not block publication. |

Additional findings:

- DeepSeek failure may silently reroute a model-driven phase to xAI, which is acceptable provider fallback but currently lacks artifact-level producer/schema version recording.
- Any frame-provider exception creates a plausible frame with empty cast/props and `north` camera direction, violating v1.2 fail-closed rules.
- Dialogue is duplicated as blocks/strings and copied down to frames instead of using one canonical `dialogue_turn` store.
- Scope is a prompt descriptor plus heuristic counts. There is no compiled contract, selection plan, allocation ledger, or hard reconciliation gate.
- The final format is `storyatom.story_atom/v1`; no migration path or v1.2 package acceptance object exists.
- The UI exposes only legacy `scope` and freedom labels; it does not compile or display the immutable project contract.

## Migration surface

Legacy saved data uses permissive, partially normalized root artifacts (`world.json`, `story.json`, `scenes.json`, `beats.json`, `frames.json`) and several persisted format generations. A read-only inventory of the existing sandboxes found:

| Persisted artifact/format | Observed versions | v1.2 behavior |
|---|---|---|
| Final graph aliases | `storyatom.project_graph/v1`, `storyatom.story_atom/v1` | Deterministically migrate when ancestry/state/dialogue authority resolves; otherwise reject with migration findings. Never republish the legacy format as current. |
| Usage | `storyatom.usage/v2`, `/v3`, `/v4` | Preserve raw call records; rebuild the current invoice/report with existing calculator migration behavior. |
| Wiki model | `storyatom.wiki_model/v1`, `/v2`, `/v3` | Rebuild from an accepted v1.2 graph; do not treat a legacy wiki as canonical input. |
| Excerpt registry | `storyatom.excerpts/v1` | Preserve coordinates and source text hashes; adapt to evidence records. |
| Status/manifest/source grid | unversioned status and intake manifests; fixed source grid | Preserve immutable intake; migrate project configuration into a versioned project contract and add artifact hashes. |
| Agent phase roots | six `output.json` files plus cast/location/prop and per-scene/per-event JSON | Validate against the declared legacy schema before deterministic migration; rebuild affected descendants after contract/canon changes. |
| Prompt bundles | per-phase Markdown | Preserve as trace evidence; regenerate for rebuilt phases with prompt/contract hashes. |
| REPORT/wiki PDF | unversioned report; binary PDF | Rebuild only after v1.2 package acceptance. |

Deterministic v1-to-v1.2 migration is feasible for stable ids, scene/beat/event ancestry, existing dialogue blocks, six-direction views, and basic cast/prop pointers. Ambiguous active state, missing holder, missing sector, orphan ancestry, or dialogue with no resolvable speaker must fail with typed migration findings rather than invented values.

## Implementation sequence decision

The plan's dependency order is retained, with one architecture-specific grouping: the v1.2 deterministic domain modules and registry are built as a cohesive foundation before the legacy orchestration is switched over. This keeps the existing pipeline executable while contracts, reducers, coverage, REP, validation, and projection acquire isolated acceptance tests. The orchestration, CLI/API/UI, migration, and package cutover then occur after those deterministic owners exist. This is a sequencing consolidation, not a scope reduction.
