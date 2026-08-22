# Architecture Workflow

## Active versus historical architecture

The active source-of-truth chain is:

1. `docs/morpheus_wire_v0.2.1.md` — product and pipeline contract.
2. `GRAPH_V5_ENSEMBLE_PIPELINE.md` — implemented graph-v5 runtime.
3. `../storyatom_consumption_and_progression.md` — Story Atom adapter, graph-shape monitor, and progression authority.
4. `PRODUCTION_OPERATIONS.md` and `WORKFLOW_LEDGER_OBSERVABILITY.md` — hosted
   operations, transaction, consent, and integrity invariants.

Documents in `docs/archive/` are historical context only. Historical maps and
prior architecture drafts must not be used to define new runtime behavior. Compatibility
code remains in the source tree only where existing-project migration or the
pre-release Studio media bridge requires it; new graph-v5 features belong in
`pipeline/ensemble/` and its explicit contracts.

`docs/Architectural_Report.md` is the stable architecture snapshot entrypoint
for agents and reviewers. After major code changes or architectural decisions,
refresh it with:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\Update-ArchitecturalReport.ps1
```

```bash
bash docs/Architecture/run_architecture_reports.sh
```

The PowerShell entrypoint delegates to `run_architecture_reports.bat` and
propagates its exit code.

The generated snapshot must include representative codebase context and
instruction material such as `docs/AGENT_READ_HERE_FIRST/`, while excluding `.env`,
`.env.*`, secrets, generated runtime artifacts such as `.test-artifacts/`,
`.local/`, and media outputs. The generator snapshots tracked repo files only so
untracked local work is not published through architecture artifacts.

Local parity rule: local usage is deprecated as a product runtime.
`bin/local-dev.sh` exists only to mirror the Railway web/worker split. Local
workers do not claim configured Supabase queue jobs unless explicitly enabled. Set
`MORPHEUSWIRE_LOCAL_ALLOW_QUEUE_CLAIMS=1` only when intentionally testing live
deploy-parity claims; those claims are stamped with
`MORPHEUSWIRE_WORKER_NAME=local-...` and `MORPHEUSWIRE_WORKER_ORIGIN=local-dev`.
Direct non-hosted worker starts are passive unless
`MORPHEUSWIRE_ALLOW_QUEUE_CLAIMS=1` is set.
Authenticated project routes must treat Supabase ownership/project rows as the
source of truth; local project directories are cache only after cloud
authorization succeeds. The old flat `PROJECTS_ROOT/{project_id}` layout and
read-side local asset/media backfills are no longer supported.
Bare `pytest` is configured by `pytest.ini` to collect the canonical `tests/`
suite only; local `experimenting/` worktrees are not default check inputs. The
default harness removes live Supabase/provider credentials and blocks outbound
sockets so ordinary unit/integration tests cannot mutate the shared backend.
Live smoke and probe harnesses must use the same Supabase-backed auth path and
require an explicit opt-in such as
`MORPHEUSWIRE_RUN_LIVE_PIPELINE_SMOKE=1`. An opted-in run loads repo `.env` then
`.env.local`, signs in through Supabase Auth, and bootstraps through the gateway
before any sidecar operation. Missing auth or live-stack readiness is a failing
live test, never a local-only fallback.

Terminal testbed rule: `python -m pipeline.testbed` is the local terminal-only
driver for the active graph-v5 path. Live provider execution is the only
authoring lane and requires an explicit project directory. There is no
credential-free, network-blocked Phase 0-5 fixture/smoke mode. Every invocation
writes stage evidence plus a local PDF under `reports/cli_runs/<run-id>/` and a
content-free Central-Docs process log. Paid media remains a separate live-only
`--render` operation subject to existing spend authorization. Exact live model
I/O remains consent-gated. See
`../AGENT_READ_HERE_FIRST/TERMINAL_PIPELINE_TESTBED.md`.

Pipeline snapshot rule: `docs/morpheus_wire_v0.2.1.md` controls. Active projects
use the vendored Story Atom named-agent pipeline; Morpheus consumes its emitted
nodes through the package boundary. Graph-v5, the legacy hermetic manifest, and
stage2 node-REP remain compatibility-only for projects without Story Atom
authority and must not be described as competing active authoring engines.

Native spatial snapshot rule: scene construction defaults to
`full` + `native3d` + required. Phase 2 authors explicit set geometry, camera,
and every visible cast/prop placement. Phase 3 compiles a content-addressed
`LocationConstruct` and exact `ActFrame` before prompt materialization. Phase 4
location assets retain construct lineage; Phase 5 uses only the verified clean
POV as its spatial generation reference. Review-label and top-plan plates are
audit artifacts. The runtime is in-process and must not depend on MapCog HTTP,
a Node/Chromium sidecar, or a sibling repository. See
`docs/Architecture/NATIVE_3D_ENGINE.md`.

Workflow transaction and observability snapshot rule: jobs remain queue/claim
authority. Every worker subprocess uses the canonical Stage 0-7 registry and a
shadow ledger. Stage 2 additionally requires a fenced lease, strict handoff
bundle, content-addressed output objects, and one atomic commit covering the
stage, work item, attempt, artifact evidence, lease, run, and outbox event.
Portable reports and the Admin Console reconcile those facts against the
manifest, quality gates, telemetry, filesystem, and native-3D handoff. See
`docs/Architecture/WORKFLOW_LEDGER_OBSERVABILITY.md` for the transaction and
handoff constraints.

Schema snapshot rule: Story Atom agent emits are the authored project authority.
Agents write the fields, nodes, explicit pointers, timing, and creative meaning;
the Store preserves them. Graph projection may mechanically index declared
pointers but never infer relationships, calculate missing facts, select creative
defaults, repair omissions, or synthesize content. Packaging alone may
deterministically validate, serialize, order, report gaps, and fingerprint the
consumer handoff. Graph-v5 and v3/v4 adapters are migration compatibility only.

Improvement-data snapshot rule: exact provider inputs/outputs are off by
default and may be submitted only by an active beta user with a current,
versioned opt-in event. Operational logs are content-free. Consent changes and
sample insertion serialize in the database; opt-out marks samples for immediate
purge. Staff can suppress capture or purge samples but cannot enable it. See
`docs/Architecture/PRODUCTION_OPERATIONS.md`.

Agent-output contract rule: every live structured agent has a stable schema
name in `agent_prompts/contracts.json`. The runtime validates each Draft 2020-12
schema before provider contact and validates the parsed response against the
same schema before application. Text agents use the strict `{text: string}`
wrapper; only the documented Phase-1 weak-provider marker-DSL route is exempt.
Validated agent output is applied as authority; runtime code may reject or
report missing values but may not semantically fill, reinterpret, or improve
them.
See `docs/Architecture/AGENT_OUTPUT_CONTRACTS.md`.

Pipeline dispatch rule: server and worker subprocesses enter through
`pipeline/orchestrator.py`. Compatibility helpers remain internal to the phase
split and should not be added as a new subprocess dispatch target.

Phase-6 video snapshot rule: describe video generation as bundle-aware. The
planner writes `video/bundles/vpb_*.json`, freezes dialogue-boundary
exceptions, may use REP visual-push decisions over rendered frame images, and
generates one `video/clips/bundles/{bundle_id}.mp4` for multi-frame pushes.
Phase 7 consumes `manifest.frames[].videoPath` before filename fallbacks and
de-dupes adjacent repeated bundle clip paths.

Timeline media-view snapshot rule: image and prompt views are frame-indexed,
but video view is generated-clip-indexed. The workspace API annotates
contiguous frames that share a clip with `videoPush*` metadata, and the studio
renders those as one wider video segment instead of forcing clip output to
align 1:1 with frame thumbnails.

Dialogue-extension snapshot rule: Phase 6 uses Whisper transcription when
available to verify dialogue completion. The default provider is Replicate
`vaibhavs10/incredibly-fast-whisper` through `REPLICATE_API_TOKEN`, with OpenAI
Whisper selectable through `MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER`.
It subtracts transcribed spoken words from the authored line, extends from the
last three seconds of the current clip, and repeats until the line or ending
phrase is complete, capped by `MORPHEUSWIRE_VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS`.
If a generated continuation produces no new matched authored words, the loop
stops instead of issuing the same remaining-dialogue prompt again.

Rebuild architecture snapshot rule: `docs/AGENT_READ_HERE_FIRST/` is now the
small first-read instruction surface aligned to the Morpheus redesign document
and REP definition. Architecture reports should describe Phase 3 prompt
assembly as direct `FrameNode` / prompt-node flow after the native spatial
handoff. Deleted packet/storyboard concepts must not be documented as active
runtime architecture.

Admin Console reporting rule: LLM/API/media generation spend is
project-attributed from `morpheuswire_token_usage.canonical_cost_usd`, not inferred from handler
names on usage jobs. Mechanical project reporting lives in
`web/admin_console_mechanics.py` and combines token cost, image/video generation
metadata, prompt-input metadata, onboarding/source text size, pipeline events,
usage jobs, and infra sessions for the Costs and Projects tabs.
Canonical cost promotes invoice-reconciled truth over provider-reported exact
request cost and uses the time-versioned rate card only as fallback. The daily
runbook is `../AGENT_READ_HERE_FIRST/FINANCIAL_RECONCILIATION.md`.

Admin Console operations rule: the staff navigation is organized as Overview,
Pipeline, Health & IT, Costs & Finance, Users & Access, Analytics, and
Administration. These are read/repair surfaces over authoritative queue,
workflow, cost, access, and consent records; project debug toggles must never
become capture authority.

Paid-media and staff-stream rule: provider construction is gated by an exact,
immutable spend plan covering authored hash, provider/model, item count, and
worst-case USD. Stale or underfunded authorizations fail closed, and live
canaries have a hard maximum of USD 10. Pipeline invalidations reach staff only
through private Supabase Broadcast topic `staff:pipeline`; the database emits
minimal identifiers from the durable outbox, and Studio retains adaptive
polling whenever the private channel is unavailable. See
`docs/Architecture/PRODUCTION_OPERATIONS.md`.
