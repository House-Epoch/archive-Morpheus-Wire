# Story Atom v1.2 requirements traceability ledger

Status values: `planned`, `implemented`, `verified`, `blocked`. A row becomes `verified` only after exact automated or live evidence is recorded.

Authority (kept current with codebase):
- Product: workspace `Story Atom (3).mmap` (northstar; originally from Downloads)
- Execution / ops: workspace `story_atom_v1.2.md` (**as-built**; not the pre-implementation dual v2.1 draft)
- Version identity: **canon/wire/schema = 1.2 for all** (`storyatom.v12.SCHEMA_VERSION`)
- Cost: **LLM usage only** (`cost_model: llm_usage_only`); no render-dollar estimates

| Requirement id | Map/plan source | Owner module | Schema | Tests | Status | Evidence |
|---|---|---|---|---|---|---|
| V12-001 Shared pipeline/project modes | Map Project Mode Router; plan 3.1, Slice 3 | `storyatom.v12.canon`, `storyatom.pipeline` | project contract/canon | mode convergence integration | verified | Pipeline routes modes through freeze_pipeline_canon; fixture A packages one shared cinematic path. |
| V12-001A Immutable contract hashing/invalidation | Plan 5.1, Slice 2 | `storyatom.v12.contracts` | project contract | hash stability/selective invalidation | verified | `test_v12_slice2_contracts.BudgetAndContractTests` |
| V12-002 Runtime schema registry | Plan Slice 1 | `storyatom.v12.schema_registry` | `schemas/v1.2/*.schema.json` | RuntimeSchemaTests | verified | v1.2-first resolution; metaschema + payload validation. |
| V12-003 Raw validation before normalization | Map Agent contract; plan 8 | `storyatom.agents.base`, `storyatom.v12.schema_registry` | model wire + phase payload | agent-runner + parse tests | verified | Invalid wire never returns payload from AgentBase. |
| V12-004 Typed findings and repair routes | Map validation gates; plan 8, 16 | `storyatom.v12.findings`, `validation` | finding v1.2 | severity/path/owner/route | verified | Fixture E asserts owner+repair_route on five hard faults. |
| V12-005 Unique ids and graph closure | Map validation gates; plan 8 | `storyatom.v12.integrity` | project graph v1.2 | duplicate/dangling/wrong-owner | verified | Integrity with composite-axis external tokens; package gate tests. |
| V12-006 Fail-closed package | Map Definition of Done; plan 3.8, 16 | `storyatom.graph.coalesce`, `publication` | package acceptance | orphan/state/sector/stale | verified | Fixture E + PackageGateTests; wiki gated by publication_is_current. |
| V12-007 Explicit versions/migration | Plan 8, 19 | `storyatom.v12.migration`, artifacts | migration report | legacy/unmigratable/stamp | verified | MigrationTests + persisted artifact validation. |
| V12-008 Creative policy bundles | Map Creative Freedom Resolver; plan 6, 9 | `storyatom.v12.contracts` | creative policy | presets/override/anchors | verified | Fixture C + CreativePolicyTests exact matrix. |
| V12-009 Orthogonal scope compiler | Map Scope Compiler; plan 6, 9 | `storyatom.v12.scope` | scope contract | deliverables/units/bounds | verified | ScopeCompilerTests + Fixture D. |
| V12-010 Narrative selection/omissions | Map Scope Compiler; plan 9 | `storyatom.v12.scope` | scope plan | selection/spoilers/anchors | verified | Selection preserves anchors; trailer withholds resolution. |
| V12-011 Budget ledger/expansion | Map Phase Budget Ledger; plan 9 | `storyatom.v12.budget` | budget ledger | reserve/transfer/expansion | verified | BudgetAndContractTests + coverage BudgetExpansionRequired. |
| V12-012 Evidence graph/provenance | Map Evidence layer; plan 10 | `storyatom.v12.canon` | evidence | explicit/implied/invented | verified | EvidenceCanonSlice3Tests + fixture A evidence lineage. |
| V12-013 Creative delta/canon freeze | Map Project Mode Router; plan 10 | `storyatom.v12.canon` | creative delta/canon | lifecycle/invalidation | verified | Delta accept/reject/supersede + freeze seal. |
| V12-014 Canonical dialogue turns | Binding clarification; plan 5.3, 11 | `storyatom.v12.dialogue` | dialogue-turn | exactness/order/projection | verified | Fixture A byte-stable dialogue through package/wiki. |
| V12-015 Composite cast state | Binding clarification; plan 5.4, 12 | `storyatom.v12.state` | cast runtime state | axes/persistence | verified | Fixture B wardrobe stable while condition changes. |
| V12-016 Prop temporal ledger | Map event reducer; plan 5.6, 12 | `storyatom.v12.state` | prop runtime state | holder/condition/location | verified | Fixture A before/during/after holder transfer. |
| V12-017 Intra-event checkpoints | Binding clarification; plan 5.5, 12 | `storyatom.v12.state` | state-checkpoint | before/during/after | verified | TemporalStateSlice5 + Fixture A/B. |
| V12-018 Six-sector geometry preserved | Map coarse geometry; plan 3.7 | staging/normalize/integrity | sector enum | six headings/no fallback | verified | PackageGateTests missing/illegal sector. |
| V12-019 Scene shot plan | Map Cinematography Director; plan 13 | `storyatom.v12.coverage` | scene shot plan | axis/curves | verified | CoverageSlice6 + sealed scene_shot_plans in package. |
| V12-020 Multiple coverage slots/frames | Map coverage; plan 13 | `storyatom.v12.coverage`, pipeline | coverage plan | zero/one/many | verified | Fixture A ≥5 frames for one handoff event. |
| V12-021 Dependency-closed frame packet | Map Context Packet; plan 14 | `storyatom.v12.context` | frame-context | closure/hash/locks | verified | FrameContextSlice7Tests. |
| V12-022 Frame decision/sensitivity split | Map Frame Draft; plan 14 | `storyatom.v12.frame` | frame decision | writable fields | verified | draft_frame lock tests. |
| V12-023 Bounded REP authority | Map REP; plan 15 | `storyatom.v12.rep` | REP state/patch | allowlist/locks | verified | Fixture F + RepSlice8Tests. |
| V12-024 REP convergence/oscillation | Map REP; plan 15 | `storyatom.v12.rep` | REP state | early stop/max/oscillation | verified | Fixture F declared exit reasons. |
| V12-025 Hard/soft validation and repair | Map validation gates; plan 16 | `storyatom.v12.validation`, package_validation | findings | routing/repair | verified | ValidationSlice9 + Fixture E. |
| V12-026 Hermetic prompt projection | Map Prompt Projection; plan 17 | `storyatom.v12.prompts` | prompt projection | completeness/hash | verified | PromptSlice10 + Fixture A projections. |
| V12-027 Medium dialogue adapters | Binding clarification; plan 11, 17 | `storyatom.v12.prompts`, dialogue | comic/video/storyboard | exact text placement | verified | Fixture D comic balloon + art exclusion. |
| V12-028 Scope estimation/reconciliation | Map Scope Reconciler; plan 18 | `storyatom.v12.scope` | estimates | trailer/film/comic | verified | ScopeSlice11Tests + Fixture D. |
| V12-029 Run manifest/observability | Plan 19 | `storyatom.v12.manifest` | run manifest | hashes/counts | verified | finalize_run_manifest on package; Fixture F writes traces. |
| V12-029A Per-phase trace/debug artifacts | Plan 4 artifact 22, Slice 12 | `storyatom.v12.manifest` | phase trace | input/output/hash | verified | `agents/traces/{phase}.json` + run_manifest.phases. |
| V12-030 CLI/API/UI project contract | Plan 9, 19 | `cli`, `serve`, sandbox | project request | advanced inputs | verified | BudgetAndContractTests frontend/cli exposure. |
| V12-031 Mandatory fixture A | Plan 20A | `storyatom.v12.fixtures` | all relevant | lantern handoff | verified | `tests.test_v12_fixtures_af.FixtureALanternHandoff` |
| V12-032 Mandatory fixture B | Plan 20B | fixtures | state/checkpoint | rain condition | verified | FixtureBRainCondition |
| V12-033 Mandatory fixture C | Plan 20C | contracts/canon/fixtures | policy | three freedoms | verified | FixtureC packages strict/balanced/creative incomplete-source projects with distinct permissions. |
| V12-034 Mandatory fixture D | Plan 20D | scope/fixtures | scope/projection | trailer/short/comic | verified | FixtureD packaged trailer omits resolution narrative; short keeps it; comic panels/balloons. |
| V12-035 Mandatory fixture E | Plan 20E | package | findings | five hard faults | verified | FixtureEFailClosed |
| V12-036 Mandatory fixture F | Plan 20F | rep/manifest | REP | convergence/oscillation | verified | FixtureF asserts exit_reason==oscillation_detected and frozen escalation. |
| V12-037 Wiki/PDF only after acceptance | Plan 3.8, 16, 19 | pipeline, serve, publication | package acceptance | absence on rejection | verified | publication_is_current gates serve; Fixture A PDF present only after accept. |
| V12-038 Final independent critic rubric | Plan 22 | critic agent | n/a | rubric evidence | verified | Independent critic FAIL then repair; post-repair PASS in `docs/v1.2/final-critic-report.md`. |

## Recorded sequencing changes

1. After Slice 1 critique, immutable project-contract compiler and v1.2 final graph envelope were pulled forward from Slice 2 (package acceptance depended on them).
2. Deterministic v1.2 domain foundation (slices 1–11) was built as cohesive modules under `storyatom/v12/` before full orchestration cutover.
3. Mandatory fixtures A–F and run-manifest observability (Slice 12 remainder) completed after domain modules; product northstar re-locked to Downloads mmap SHA256 `463E10DC…` (workspace copy updated).

## Latest verification commands (observed)

```text
.\.venv\Scripts\python.exe -m compileall -q storyatom
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m unittest tests.test_v12_fixtures_af -v
.\.venv\Scripts\python.exe -m unittest tests.test_dialogue_self_repair -v
```

Record exact totals after each material change (recent full suite: **186 OK**).

## Ops principles (must stay true in code)

1. `schema_version` / project graph generation is **1.2** only (no dual “graph v2.1” identity).
2. Invalid model wire fails closed; fix **prompts/examples**, do not invent story content.
3. Dollar cost is **LLM invoice only**; planning nodes ≠ renders ≠ USD.
4. Package and wiki serve only when `package_publication.allowed` is true.

Live multi-provider residual: one paid run with `XAI_API_KEY` + `DEEPSEEK_API` (e.g. short_film + balanced).
