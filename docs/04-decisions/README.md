# Architecture Decision Records — Digest

Recovered 2026-10-04 from git history (deleted in commit `20591f88` while code
across the repo still cites them by number). Each entry: the decision, then its
**standing as of main b3806ad5**, checked on 2026-10-04. Cites in code use the form
`ADR-NNN`; the numbers are stable.

This digest resolves historical citations. It does not recreate removed ADR
files or authorize implementation, deletion, spend or deployment. Later owner
instructions and operation-specific reviewed contracts take precedence.

- **ADR-001 Story Atom is the only story model** (2026-09-03). No Morpheus-side
  story graph; canonical Story Atom store/graph facts are read through the
  boundary adapter. UI/review projections do not create a second authoring model.
  *Standing: active.* `pipeline/phase_schedule.py` still carries the retired v5
  ladder as display metadata only.

- **ADR-002 Supabase is the only durable state** (2026-09-03). Anything a second
  request, pod or process must see lives in Postgres or Storage; pod disk is a
  rebuildable per-attempt cache.
  *Standing: active.* See Reliability Contract rule 9.

- **ADR-003 Gateway reads, worker writes, no sidecar** (2026-09-03). The gateway
  is a stateless edge; the worker is the only process that renders, authors or
  writes project state.
  *Standing: DRIFTED.* A `web/sidecar_*` process family (~40 modules) now
  exists and does project reads/writes. This ADR no longer describes the
  runtime; treat citations as historical until re-adjudicated.

- **ADR-004 Verifiers are advisory** (2026-09-01). Whisper checks, Story Atom
  problem reports and continuity validators annotate and offer re-roll; they
  never fail a job, delete a paid artifact, or hold a project at
  `generating_*`. *Standing: legacy advisory checks only* (contract rule 2).
  Generated-media machine admission is a separate contract under review in
  PR 865; it is not installed on this baseline and cannot be bypassed by citing
  this historical advisory rule.

- **ADR-005 Studio design is frozen** (2026-09-03). `apps/morpheus-studio`
  changes are limited to behaviour, not appearance. *Standing: historical design
  constraint, with ADR-008/ADR-014 and later explicit owner instructions taking
  precedence.*

- **ADR-006 Retire v5 authoring and the prompt library** (2026-09-03). Delete
  the in-process authoring engines, Stage 0–7 orchestrator, v3/v5 graph
  packages, and the `agent_prompts/` role library.
  *Standing: PARTIAL.* v5 engines are gone; `agent_prompts/` survives as the
  versioned Director-prompt release library (`ms.director-semantics-2.0.x`,
  `ms.directors-1.x`, `ms.frame-director-turn-*`) loaded by
  `pipeline/directing/prompts.py`. Static source-search absence does not establish
  that an immutable release is unused by durable runs or cold recovery; inspect
  those references before retiring a release.

- **ADR-007 SpatialLang lane removed** (2026-09-03). The SpatialLang/native3d
  previz lane, `vendors/spatial_lang`, and pin checks are removed; only the
  active 2D location/camera reference utilities remain in `pipeline/spatial/`;
  they are not a second story graph.
  *Standing: active.*

- **ADR-008 Timeline player is an editor transport** (2026-09-03). One
  play-through logic for the timeline; permitted exception to ADR-005.
  *Standing: active.*

- **ADR-009 Director agents steer prompts on the Morpheus side** (2026-09-03).
  Story Atom authors every prompt; a director agent may steer the render
  instruction before a render, never the outcome after, never a second render.
  *Standing: historical steering boundary.* Rule 1 preserves paid delivery;
  rule 2 does not grant authority to bypass the separate machine acceptance
  repair under review. Current roles are implemented in `pipeline/directing/`.

- **ADR-010 Morpheus edits Story Atom through the store** (2026-09-03). A
  Morpheus story edit is a patch set under `asks/`, applied to `store.db`
  before a wave runs; `project_graph.json` is Story Atom's projection.
  *Standing: active.*

- **ADR-011 One runtime architecture** (2026-09-10). Local, staging and
  production are placements of one architecture; a local Generate click means
  the same thing as production. No local-only execution path.
  *Standing: active* (`core/local_execution.py`).

- **ADR-012 Comic panel and page direction** (2026-09-10). Comics are not a
  film pipeline with pages for frames; `chr_` stays the canonical spine.
  *Standing: active.*

- **ADR-013 Sequential Director production without creative budget plans**
  (2026-09-10). Frame/Video Directors work sequentially and autonomously; one
  provider generation per intent; no user-filled production-budget form.
  *Standing: active.* Note: the *judging* half of the loops (observer
  acceptance) is built but unwired on baseline `b3806ad5` as inspected on
  2026-10-04. PR 865 contains an unpublished repair; this dated statement is not
  a claim about later deployments.

- **ADR-014 Progressive Studio project journey** (2026-09-10). The project
  workspace gets one bounded exception to ADR-005 for owner-directed creative
  navigation. *Standing: active.*

- **ADR-015 One shared source coordinate authority** (affirmed 2026-10-09).
  Every text input is extracted, normalized and persisted on Story Atom's
  existing fixed-width source grid. The grid digest identifies the source
  revision; coordinates use the existing 1-based row/column grammar with
  inclusive boundaries. Dialogue extraction emits only validated `extent`
  coordinates, speaker and context. Runtime code resolves those coordinates to
  exact source text and owns the canonical `dlg_` line, receipt and downstream
  tag lookup. Model-emitted `source_quote` or `line` must never become canonical
  DLG text. DLGX remains the separate creative rewrite stage. Do not create a
  dialogue-only source store or replace this contract through broad rollback.
  *Standing: active owner invariant.* Story Atom intake/grid and coordinate
  readers remain the shared owners. Restoration of the dialogue producer and
  its full The Last Fall acceptance proof are in progress; incomplete provider
  receipts and accepted per-node writes remain preserved.
