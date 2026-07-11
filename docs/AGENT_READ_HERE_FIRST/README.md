# AGENT_READ_HERE_FIRST

This folder is the priority onboarding surface for agents working in Morpheus Wire.
It replaces the prior accumulated notes with the current rebuild contract.

## Read Order

1. `CANONICAL_REBUILD_ARCHITECTURE.md`
2. `PIPELINE_STAGE_CONTRACTS.md`
3. `../Architecture/NATIVE_3D_ENGINE.md`
4. `../Architecture/WORKFLOW_LEDGER_OBSERVABILITY.md`
5. `../Architecture/PRODUCTION_OPERATIONS.md`
6. `REP_COORDINATION_PROTOCOL.md`
7. `AGENT_OPERATING_RULES.md`

## Source Of Truth

- Rebuild design: `$MORPHEUS_DOCS_ROOT/morpheus_redesign.md`
- Native spatial runtime: `docs/Architecture/NATIVE_3D_ENGINE.md`
- Workflow ledger and integrity runtime:
  `docs/Architecture/WORKFLOW_LEDGER_OBSERVABILITY.md`
- Production, privacy, deployment, and staff-operations contract:
  `docs/Architecture/PRODUCTION_OPERATIONS.md`
- Historical engine-completeness proposal:
  `docs/Architecture/ENGINE_COMPLETENESS_DESIGN.md` (superseded for spatial
  runtime policy)
- REP definition: `$MORPHEUS_DOCS_ROOT/REP.pdf`
- Stable repo snapshot: `docs/Architectural_Report.md`

## Required Architecture Refresh

After substantial code changes or architecture decisions, refresh the repo snapshot:

```bash
bash docs/Architecture/run_architecture_reports.sh
```

The generated entrypoint is `docs/Architectural_Report.md`. The snapshot must include codebase and instruction material, including this folder, while excluding secrets, generated runtime artifacts such as `.local/`, generated media, local projects, and other non-representative outputs.
The generator snapshots tracked repo files only so untracked local work is not
published through architecture artifacts.

## Local Harness Auth Rule

Local smoke/probe harnesses are deployment-parity checks. Bare `pytest` is
configured by `pytest.ini` to collect the canonical `tests/` suite only; local
experiment worktrees are not part of default check discovery. The live pipeline
smoke is always part of the default suite. It must load repo `.env` followed by
`.env.local`, require Supabase credentials
plus a real Supabase Auth test account, sign in through Supabase, and bootstrap
through the gateway before any sidecar operation. Use `TEST_ACCOUNT_USER` /
`TEST_USER_PASSWORD` as the canonical test account variables; local defaults may
come from `MORPHEUSWIRE_DEV_USER_EMAIL` /
`MORPHEUSWIRE_DEV_USER_PASSWORD`. Missing auth or live-stack readiness must fail
the live run instead of falling back to local-only behavior.

## Active Rebuild Principle

Phase 1 LLM authoring uses xAI `grok-latest` structured outputs and JSON
construction blocks as the authored contract. Any delimiter-style
`creative_output/manifest.md` text is a deterministic compatibility projection
for the current parser, not model-authored DSL. Phase 2 is mandatory Stage 2
node-REP frame-contract authoring; the retired prose REP fallback, graph
healers, schema auto-coercion, entity enricher, guiding agents, QA tidy agent,
and prose counterwave stack are removed. Phase 3 graph data must be stored
directly in canonical nodes and used directly for prompts. Do not add
intermediate adapter objects, renamed field layers, legacy prompt packets, or
fallback construction paths. Phase 3 project-cover generation, Phase 3 late
graph enrichment, and Phase 5 previous-frame continuity lookback are retired
from the core pipeline. Cover art belongs to Phase 4 reference-pack generation.

Native spatial construction is the required product path. Phase 2 authors an
explicit location floorplan plus exact camera and visible entity coordinates;
Phase 3 compiles and persists the location construct and per-frame ActFrame
before prompt materialization. Phase 4 location references retain construct
lineage and Phase 5 attaches the verified clean camera POV first. The engine is
packaged in-process under `pipeline/spatial/native3d/`; do not introduce an
HTTP service, browser/Node sidecar, sibling checkout, or heuristic coordinate
fallback. `bypass` and `mock` are explicit degraded/test selections, never the
unset default.

## Admin Console Reporting

Admin Console cost reporting treats `morpheuswire_token_usage` as the
authoritative LLM/API/media-generation cost source. Project-level mechanical
reporting joins those rows with local onboarding/source-file size, pipeline
events, usage jobs, and infra sessions through `web/admin_console_mechanics.py`.
New xAI text calls stamp non-content request metrics such as input character
count, schema size, message count, and image count. Replicate and xAI image /
video generation rows stamp media kind, prompt size, reference-image counts,
resolution, duration, and output asset path metadata.
