# Graph-v5 Named-Agent Pipeline

This is the implementation guide for the active `ensemble_v0_2_1` execution
engine. The controlling product document is `docs/morpheus_wire_v0.2.1.md`.
The retired `ensemble_v3_1` marker remains accepted as a migration alias.
Historical maps and prior architecture drafts are context only; where they
conflict with this guide or v0.2.1, the active graph-v5 contract wins.

## Runtime entrypoints

- `python -m pipeline.ensemble.cli --project-dir <path> --through-phase <0..5>`
- `python -m pipeline.testbed --project-dir <path> --through-phase <0..5>` wraps
  that runner with terminal-only staged evidence and an automatic PDF. Its
  SQLite local envelope mirrors job/event/gate/writer-fence mechanics while
  stripping all hosted persistence credentials. Live providers are the default;
  `--smoke`/`-smoke` creates a fully network-blocked isolated fixture.
- `scripts/create_project.py` writes `pipelineEngine: ensemble_v0_2_1` by default.
- `pipeline/ensemble/runner.py` writes `graph/narrative_graph.v5.json` directly.
  It never invokes the legacy stage2 node-REP orchestrator and never builds v5
  through a v3/v4 adapter.
- A failed run resumes at a validated checkpoint with `--from-phase <n>`.
  Resume re-hashes the frozen source set before loading the graph.
- Studio and hosted-worker jobs for marked projects enter through
  `pipeline/ensemble/worker_bridge.py`. Each explicit Studio gate advances its
  corresponding graph-v5 phase first. During pre-release, the retained
  orchestrator then supplies the existing Studio media/reference/export
  surfaces. Reports disclose this as `studio_pre_release_bridge` with
  `retained_legacy_renderer`; this is a compatibility adapter, not a claim that
  native-v5 paid media adapters have shipped.

Existing projects without the new engine marker keep their historical runtime
during migration. The v3/v4 models and adapters are compatibility readers only;
new ensemble writes must not depend on them.

## Phase ownership

| Phase | Authored operations | Mechanical boundaries | Gate |
|---|---|---|---|
| 0 | none | normalize/freeze multi-document sources; pin registry and prompt hashes | — |
| 1 | World + Story in parallel; Scene + Cast in parallel | JSON/evidence/reference validation; bounded repair | Outline |
| 2 | Prop + Spatial in parallel | compile BUILD, persist LocationConstruct/SpatialWorld, plan nine location views | Entity, References |
| 3 | one Beat call per scene; Beat also authors each beat's A statements | state forward-fill/flicker check; compile ACTS with at most three Beat repairs | Script |
| 4 | none | six collision-aware camera roles, annotations, ActFrame hashes, ordered beat slots | Timeline |
| 5 | trailer/comic/film scope plan | seven-reference priority and per-frame R2V fallback | Video after render |

Story is the sole author of `evt_*` nodes. Scenes reference those IDs. Beat is
the timeline atom and maps 1:1 to a compiled act. There is no required second
neighbor/coherence LLM pass; continuity is a deterministic state-binding check.

## SpatialLang boundary

SpatialLang 3.8 is vendored at `pipeline/spatial/spatiallang/` with its published
registry, specification, reference implementation, and generated prompts. The
pin and upstream commit are recorded in `VENDOR.md`.

- BUILD accepts one W plus R/P/L/M and required C/X construction statements.
- ACTS consumes the canonical world and Beat emits only A statements in Morpheus Wire.
- Generic SpatialLang advice that emits W or K during ACTS is superseded by the
  Morpheus Wire wrapper. Cameras are always Phase-4 mechanical output.
- Compiled sources, registry hash, construct hashes, world hash, and ActFrame
  hashes are persisted and independently reproducible.

## Cost and media boundary

Text-agent execution and mechanical planning do not authorize image/video/TTS
spend. Reference renders and Phase-5 media generation require an explicit cost
confirmation. Multi-frame R2V-as-cuts remains unverified; the default plan is
per-frame subclips until the M4.5 spike proves the provider contract.

## Prompt, artifact, and usage ledger

All human-authored v0.2.1 prompt prose is loaded from `agent_prompts/`. Every
agent-call envelope records the loaded module paths and SHA-256 hashes, schema
acceptance, exact-evidence validation, output hash and byte size, token buckets,
response ID, model, and cost provenance. `reports/ensemble_run.json` rolls up
calls and usage; `reports/ensemble_artifacts.json` measures and hashes every
graph, report, SpatialLang, and LLM-output artifact.

An exact provider charge is authoritative when xAI supplies one. Otherwise the
ledger marks the amount as a rate-card estimate; unavailable pricing is shown
as unpriced rather than zero-cost. Raw prompt/input/output content is retained
for staff tuning only when the database-validated `Share project data` opt-in is
active. Without that consent, agent-call artifacts retain content-free hashes,
sizes, key inventories, validation status, and usage/cost metadata only.

## Validation evidence

`tests/test_ensemble_pipeline_v31.py` exercises the full pipeline with strict
fake responses, source-span resolution, BUILD/ACTS compilation, six cameras,
nine location views, gates, and the Phase-5 spend blocker. A live Grok 4.3 run
must additionally verify the provider model catalog, graph content hash, every
SourceSpan, A-only Beat acts, six unique roles per beat, and backend request logs.
Operational logs go to Central Docs and never include secret values.
