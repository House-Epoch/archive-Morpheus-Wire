# AGENT_READ_HERE_FIRST

This folder is the priority onboarding surface for agents working in Morpheus Wire.
It replaces the prior accumulated notes with the current rebuild contract.

## Read Order

1. `../morpheus_wire_v0.2.1.md` — controlling product/pipeline truth
2. `../Architecture/GRAPH_V5_ENSEMBLE_PIPELINE.md` — implemented runtime map
3. `../storyatom_consumption_and_progression.md` — Story Atom adapter, graph-shape monitor, and progression authority
4. `../Architecture/NATIVE_3D_ENGINE.md` — native renderer guidance
5. `../Architecture/WORKFLOW_LEDGER_OBSERVABILITY.md`
6. `../Architecture/PRODUCTION_OPERATIONS.md`
7. `TERMINAL_PIPELINE_TESTBED.md`
8. `FINANCIAL_RECONCILIATION.md`

Historical rebuild notes are not active runtime authority. Do not use legacy
manifest/node-REP orchestration where it conflicts with v0.2.1.

## Source Of Truth

- Product and pipeline: `docs/morpheus_wire_v0.2.1.md`
- Implemented direct runtime: `docs/Architecture/GRAPH_V5_ENSEMBLE_PIPELINE.md`
- Story Atom consumption and progression: `docs/storyatom_consumption_and_progression.md`
- Native spatial runtime: `docs/Architecture/NATIVE_3D_ENGINE.md`
- Workflow ledger and integrity runtime:
  `docs/Architecture/WORKFLOW_LEDGER_OBSERVABILITY.md`
- Production, privacy, deployment, and staff-operations contract:
  `docs/Architecture/PRODUCTION_OPERATIONS.md`
- Terminal-only live driver and staged PDF evidence contract:
  `docs/AGENT_READ_HERE_FIRST/TERMINAL_PIPELINE_TESTBED.md`
- REP-Box UI verification rules: the root `AGENTS.md` and the REP-WEB quick
  reference named there. The external REP definition is not vendored in this
  repository.
- Stable repo snapshot: `docs/Architectural_Report.md`
- Canonical cost truth, daily invoice imports, and pricing policy:
  `docs/AGENT_READ_HERE_FIRST/FINANCIAL_RECONCILIATION.md`

## Required Architecture Refresh

After substantial code changes or architecture decisions, refresh the repo snapshot:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\Update-ArchitecturalReport.ps1
```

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
smoke is part of the default suite and is explicitly marked `live`, `network`,
and `e2e`; it skips when live credentials are not provisioned. To run it, set
`MORPHEUSWIRE_RUN_LIVE_PIPELINE_SMOKE=1`, load repo `.env` followed by
`.env.local`, provide Supabase credentials plus a real Supabase Auth test
account, sign in through Supabase, and bootstrap through the gateway before any
sidecar operation. Use `TEST_ACCOUNT_USER` / `TEST_USER_PASSWORD` as the
canonical test account variables; local defaults may come from
`MORPHEUSWIRE_DEV_USER_EMAIL` / `MORPHEUSWIRE_DEV_USER_PASSWORD`. Missing auth
or live-stack readiness must never fall back to local-only behavior.

## Active Rebuild Principle

**Story Atom is the authored graph for active projects.** The worker runs the
vendored package as a subprocess and Morpheus reads its nodes directly through
`pipeline/storyatom/`. Active projects are not translated into, hydrated from,
or snapshotted through `graph/narrative_graph.v5.json`. Morpheus-owned
production state records media, exports, approvals, and render verification by
Story Atom CID and is durably mirrored through Postgres/Object Storage.

**Agents are the authority for every creative fact.** They emit the fields,
nodes, explicit pointers, timing, and renderer-facing meaning. Story Atom stores
those emits without semantic correction. Graph construction may mechanically
index a pointer an agent wrote and report unresolved declarations; it must not
infer relationships, calculate missing story facts, select creative defaults,
or synthesize content. Determinism belongs only to packaging: stable validation,
serialization, ordering, gap reporting, and the package fingerprint carried on
the wire as `authoring_revision`. That fingerprint identifies packaged
agent-authored truth; it does not author the truth. Morpheus paid media reads
that stamp and does not rewrite Story Atom nodes. Picture authoring happens in
`script_generation`; `frame_generation` is consume-only.

Wave 9 writes frame-local primary and continuation video prompts with local
timestamps and a ten-second maximum. Morpheus consumes those fields directly;
Whisper-gated extensions use the matching Story Atom tail preprompt and cannot
mark a clip complete without transcript evidence.

The graph-v5 ensemble, stage2 node-REP, and v3/v4 adapters remain compatibility
readers/runners only for projects with no Story Atom graph package. SpatialLang
is vendored in-process; no sibling checkout or HTTP service is allowed. The
`vendors/` git submodules (SpatialLang, story-atom on their `morpheus` branches)
are provenance and update channels verified by `python -m pipeline.testbed
--doctor` — never Python imports (see `docs/VENDORS.md`). ACTS never emits
cameras. State continuity and frame construction are mechanical validators, not
additional authors.

## Admin Console Reporting

Admin Console cost reporting treats `morpheuswire_token_usage.canonical_cost_usd`
as the authoritative LLM/API/media-generation cost source. Invoice-reconciled
cost supersedes provider-reported exact cost, which supersedes the versioned
rate-card estimate. Project-level mechanical
reporting joins those rows with local onboarding/source-file size, pipeline
events, usage jobs, and infra sessions through `web/admin_console_mechanics.py`.
New xAI text calls stamp non-content request metrics such as input character
count, schema size, message count, and image count. Replicate and xAI image /
video generation rows stamp media kind, prompt size, reference-image counts,
resolution, duration, and output asset path metadata.

Paid media requires the current immutable spend plan to be authorized and
audited before provider construction. Never run `scripts/live_media_canary.py`
without an explicitly selected project directory and actor UUID; its total
ceiling is USD 10. Staff pipeline invalidations use the private Supabase
Broadcast topic `staff:pipeline` with role-gated `realtime.messages` RLS and a
durable outbox publisher. `Polling fallback` is an intentional healthy degraded
mode and must remain active whenever private Realtime is unavailable.

For v0.2.1, `reports/ensemble_run.json` and
`reports/ensemble_artifacts.json` add per-call prompt hashes, validation,
artifact hashes/sizes, token buckets, and cost provenance. Prefer an exact
provider-reported charge when supplied; otherwise label the rate-card amount
`estimated`, and label calls without a price `unpriced`. Raw model I/O is
staff-visible only through a current `Share project data` consent sample.
