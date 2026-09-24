---
tags: [type/architecture, area/production]
updated: 2026-09-24
---
# MS Director Contract Sweep

This is the current ordered contract map for Frame Director and Video Director
production. It supersedes accepted-frame/observer/review authority described in
older notes where those conflict with the selected-moment and generated-media
workflow. Human review may guide a user's next authoring action; it is not a
mechanical prerequisite for using a generated frame as visual context.

The generated-media run context (`ms.director_runtime/v1`, `ms.director`, no
`review_policy`) also controls the installed paid-attempt trigger. Frame and
clip reservations on that contract do not require an obsolete observer
commitment. Historical reviewed runs retain their commitment check, reading
any historical automatic-clear policy from the run context. Migration
`20260924180000_ms_generated_media_observer_guard.sql` removes the remaining
trigger reference to the dropped lane policy column. The budget, usage, job,
fence, and attempt-identity checks remain on the normal reservation path.

## Ordered boundary matrix

> **Fresh-video contract (resolved):** Morpheus owns clip planning. An existing
> user-authored Morpheus clip lane remains authoritative. When no clip lane
> exists, the default is one standalone clip assignment built from the
> project's brief/settings and the completed generated storyboard. The Video
> Director selects duration inside the chosen renderer's actual range and the
> run's remaining authorized spend; use a configured project duration when
> present, otherwise use the established 5-second video default. The cached
> Story Atom graph is read-only knowledge for relevant events, entities and
> continuity. It does not author media slots, duration locks, prompts, routes,
> references or decisions. When a run has no authored clip lane, runtime
> materializes one Morpheus-owned assignment after the Frame Director finishes.

| Boundary | Receives | Emits | Validates | Durable record / recovery source | Downstream expectation |
|---|---|---|---|---|---|
| 1. Create or resume a production run | Authenticated project, current authoring revision, explicit frozen director contract version when supplied, and the wallet start-minimum check | Run identity, immutable context, queued operation | Owner/project identity, feature gates, revision, idempotency, authorization, budget preflight; no maximum future cost estimate is reserved | Supabase production run, budget, revisions, usage-job and job records | Claimed worker reloads the same owner, project, revision, usage job, and operation |
| 2. Prepare a Frame Director turn | Story Atom chronology as read-only context, remaining authorized frame budget, current durable moments, selected cloud visuals, catalog/look, and configured image capability | Exact task JSON, prompt release/hash, attachments, and response schema | Input shape, source/revision ownership, byte/pixel/input caps and exact source IDs | Prompt/task input manifest and hydrated artifacts in Supabase Storage; durable finish/moment facts in Supabase | New turns return one closed `render_frame` or `sequence_complete` branch; saved version 1 turns retain `finished`. No authored slot is created by chronology |
| 3. Validate and compile the Frame Director decision | Saved task plus ready structured response | Exact image request or durable selected-moment decision | Branch schema; result/model/reference identities; decision/intent hashes; owner-pinned preserve/exclusion/allow-change rules; authored negative constraints; exact prior-frame ordering; provider profile, image bytes and prompt bound | Response is stored as a cloud observation; compiler output is persisted as a cloud request before paid dispatch | Renderer receives only selected, authorized pixels and prompt. Legacy versioned requests keep the `Edit image, get new.` prefix; structured Story Atom V2 uses structured direction and does not require that prefix |
| 4. Dispatch and recover a frame render | Compiled request, operation/attempt identity, live fence and current affordability | Provider submission identity, recovered output reference, or a typed wait/diagnostic | Idempotent attempt identity, fence, exact compiled request digest, tariff/quantity and single-submit/recovery rules | Paid attempt, provider receipt, response artifact and usage reservation live in Supabase; files are disposable scratch | Generated-media commit must match the selected moment, exact request/input/decision refs, renderer attempt and paid settlement evidence |
| 5. Commit frame progress | Selected-moment UUID, generated-media UUID/record, authored revision stamp, board revision, predecessor fact, paid receipt and active execution fence | Atomic generated-media fact and updated moment snapshot | Owner/run/revision/fence, authorized frame ceiling, exact predecessor/order, immutable idempotent IDs, cloud artifact identity and paid attempt settlement | Supabase selected-moment and generated-media rows plus artifact references in Supabase Storage | Next Frame Director turn hydrates only the latest durable snapshot. Retries reuse an unresolved decision or resume a paid attempt; they do not infer work from files |
| 6. Close the frame lane and prepare video | Durable Frame Director finish fact, complete ordered generated-moment snapshot, Morpheus-owned clip assignment and project bounds | Per-clip exact Video Director input, labelled storyboard, offered provider profiles and response contract | Every moment has its generated-media UUID and exact frame artifact/hash; finish fact matches budget; storyboard byte/pixel bounds; renderer evidence and versioned prompt integrity | Finish decision, moment facts, storyboard/provenance and prepared input are in Supabase/Storage. The in-process storyboard cache is only a snapshot-keyed optimization | If no authored lane exists, attach one deterministic standalone Morpheus assignment through the run fence, carrying project brief, preferred duration and authorized bounds. Video Director receives the completed storyboard and chooses moments, media roles, duration and route from actual visual context |
| 7. Validate/compile Video Director decision and dispatch | Frozen authored clip intent or Morpheus-owned assignment, selected moments, exact cloud inputs, project settings, route capability/tariff/canary evidence | Durable per-clip decision, exact provider request, then a generated video artifact or typed wait/diagnostic | Selected IDs belong to the finished ordered snapshot; reference artifacts/hashes and roles match; route/profile is one enabled capability; 480p ceiling, duration, exact prompt limit and paid fences hold | Video decision row binds clip intent digest, input/response refs, selected moment and generated-media IDs, hashes, and attempt; compiled request and paid receipt are cloud records | Clip generated-media commit references the same decision and selected moments; a changed current snapshot invalidates output projection. Historical paid renderer requests replay their exact stored input and do not become current generated-media facts without a selected-moment decision |
| 8. Project API, events, websocket, and Studio | Supabase run/generated-media/event snapshots and ordered durable event stream | Authenticated summary, preview URL, progressive frame/clip/cost projection | Owner and run scope, generated-media UUID, artifact reference and role; event ID/sequence ordering and duplicate suppression | Generated-media insert triggers append progressive events in the same transaction; event rows are authoritative; websocket is read-only | Event `artifact_id` is the generated-media fact UUID used by preview API; authored target ID remains metadata. Studio maps only current generated-media facts and displays settled costs once |
| 9. Output, assembly, and export | Current selected-moment snapshot, generated-media facts, current video decisions, validated media/timing evidence | Workspace projection, final assembly and export references | Frame finish/completeness, exact generated media IDs and hashes, decision freshness, authored clip order, measured delivery timing and output contract | Output/assembly/export manifests and media remain in Supabase Storage; projection is rechecked before serving | Consumers receive generated-media IDs plus exact artifact references; no acceptance/review table is an authority for whether an already-generated frame is a usable next visual input |
| 10. Settle and report cost | Actual completed token usage, provider wallet settlement, idempotent attempt/usage IDs | Durable settlement rows/events and run cost summary | Actual charges only, exactly-once usage IDs, no double debit of media wallet items, and no new paid call after the live balance is exhausted | Wallet settlement in Supabase; terminal reconciliation emits an idempotent director-cost event when a worker could not emit it live | Studio treats provisional spend as in-flight and settled events as cost truth; output completion is separately checked against durable generated-media facts |

## Versioning and translation points

- A run freezes `director_contract_version`; absence remains legacy on replay.
  Explicit `storyatom.director_semantics/v2` selects versioned Story Atom V2
  schemas. Unknown versions or disagreement between run, intent, task and
  response fail validation.
- Prompt release and director input contract version are separate facts. Prompt
  release `ms.director-semantics/2.0.4` selects immutable Morpheus instruction
  text with the complete VideoToolDecisionV2 Emit shape, nonempty chronology
  IDs, and the exact `cut`/`dissolve`/`continue` transition enum by hash; the frozen
  director input version selects its structured decision contract. The
  `ms.directors/1.1.0` video leaf and `ms.director-semantics/2.0.2` and
  `2.0.3` releases
  remain archived byte-for-byte for paid request restoration. A settled
  malformed 2.0.2 reply retains its paid evidence; Story Atom reports the
  exact shape pointer and a bounded contract-repair successor uses the current release.
  Both semantic prompt releases use the same thin image/video renderer
  projection; pinning 2.0.2 never switches back to legacy authored-intent
  fields. An exact preflight failure from that older switch can resume only
  with its settled Director attempt, unchanged authorization and no pending
  or video purchase.
  Generated-media clip rewrites are bound under the current budget and worker
  fence to one settled predecessor and an ungenerated clip slot; they do not
  require an obsolete observer commitment. Reviewed legacy runs still use the
  held commitment path. The rewrite row's unique predecessor identity and
  deterministic successor ID make repeated claims idempotent.
- Default clip assignments copy `chr_id` from accepted Frame Director moments,
  and refuse an empty chronology before the lane is attached. Historical
  generated-media replies with an empty default assignment may be projected
  only from the exact selected committed moments. A first clip's explicit
  no-incoming-transition response may be represented as `continue`. The raw
  settled provider observation remains immutable; a separate content-addressed
  decision and provenance manifest record the exact changed paths and source
  reference. Existing rewrite successors are replayed before a changed prompt
  can reserve another call, and the video decision records the paid successor
  that supplied its direction. No creative field or provider selection is
  supplied by this path.
- Image prompt prefix is a legacy renderer convention. A previous-frame edit
  under an absent/legacy Story Atom contract must use the exact prefix. V2
  compiles structured direction and the Director-authored renderer prompt
  without that legacy prefix. Provider request replay keeps its frozen
  `director_contract_version` so validation cannot change after persistence.
- Video profile/operation names are Morpheus provider contracts, not Story Atom
  semantic authority. Route selection remains the Director's decision among
  frozen, enabled options; the compiler enforces only that selected capability.
- Morpheus projects the cached Story Atom graph as read-only knowledge for
  both directors. Graph chronology and facts do not author clip lanes, timing
  locks, references, prompts, routes or media decisions. Morpheus's
  `morpheus.selected_moment_video/v1` carries the exact selected-moment
  contract. Existing user-authored clip inputs are retained; otherwise the
  fresh default is one standalone 5-second assignment within project limits.
- Generated-media fact UUIDs are the event/preview identity. Story target IDs,
  director decision IDs and provider attempt IDs stay separately named in
  metadata and durable lineage.

## Removed authority and stale terms

The current Frame/Video Director path does not read or write machine visual
reviews, accepted-frame slots, automatic review policy, or acceptance verdicts
to decide continuation. Story Atom clip `required_frame_ids` remain authored
intent data only; they do not substitute for Video Director selected moments.
Clip slots remain the ordered authored clip lane and target for clip facts, but
the frame lane is the durable Director-selected-moment sequence. Do not
translate a frame moment into an accepted slot or silently classify a mismatch
as legacy. Only explicitly versioned, persisted historical input is replayed
with its historical contract.

## Contract test map

- Frame branch and closed-shape checks: `tests/test_ms_director_moments.py`.
- Morpheus read-only video context projection: `tests/test_ms_production_context.py`.
- Version, cold Storage restore, scheduler binding, owner constraints, negative
  constraints, structured V2 compilation and legacy prefix behavior:
  `tests/test_ms_director_semantics_consumer.py` and
  `tests/test_ms_image_compile_transport.py`.
- Selected-moment and per-clip video decisions: `tests/test_ms_video_decisions.py`
  and `tests/test_ms_director_semantics_consumer.py`.
- Cloud generated-media, route UUID, output projection, worker terminal/cost
  reconciliation and event mapping: `tests/test_generated_media.py`,
  `tests/test_ms_production_run_routes.py`, `tests/test_ms_production_output.py`,
  `tests/test_ms_director_worker_result.py`, and
  `tests/test_progressive_video_clip_events_migration.py`.
- Websocket read path, event ordering and Studio projection:
  `tests/test_sidecar_project_ws_route.py` and
  `apps/morpheus-studio/src/lib/progressiveRun.test.ts`.

## Sweep status and remaining gates

- Fixed: canonical chronology projection; one-target generated results requeue
  as partial progress; selected-moment video context no longer calls Story
  Atom's `production_target_context` or requires its clip plan; Studio/export
  accepts frame chronology context; clip output validates generated-media
  `target_id`/`predecessor_id`; settlement returns provider USD and route data;
  stale generated-media current-pointer replays must match the target slot's
  current fact.
- Implemented: run creation accepts a preferred video duration and optional
  brief; after a durable Frame Director finish, the runtime creates a
  deterministic one-clip Morpheus assignment and attaches it under the live
  fence. The Video Director receives the brief, preferred duration, and a
  duration rationale requirement. The authorized video fuse bounds selectable
  duration. Existing authored lanes remain authoritative. Focused tests cover
  lane validation, fenced attachment, fresh-frame blocking, and exact replay of
  historical paid input; live provider execution remains unverified.
- Pending database integration: apply migrations to an authorized disposable
  PostgreSQL/Supabase test database and prove stale replay cannot repoint a
  newer generation. No live migration was applied in this sweep.
- Video continuity includes the immediately preceding durable generated clip
  and its temporal sample manifest when one exists, alongside the completed
  selected-moment set. First clips receive no fabricated predecessor.
- The wallet start check is a solvency doorway and the reserve RPC's USD
  ceiling remains per paid director request. Neither predicts total run cost;
  incremental settlement stops subsequent generation when balance is spent.

## Readiness limits

The latest focused migration and affected-path Python run passed **185 tests**,
with **4 skipped**. The full `tests/test_ms_*.py` sweep completed with **1,032
passed, 2 failed, 50 errors, and 20 skipped**. All 52 non-passing cases are
blocked at FFmpeg process creation with `PermissionError: [WinError 5] Access is
denied`: setup errors are `test_ms_av_operator` (27),
`test_ms_av_observation` (16), `test_ms_av_review_regressions` (6), and
`test_ms_autonomous_av` (1); the two assertion failures are one additional AV
timeline case and `test_ms_seedance_adaptive`. No Python assertion failures
remain outside these decoder-dependent cases. The full testcase inventory is
in `.codex-pytest-contract-sweep-migrated-20260922.xml`.

Commands for the final verification:

```powershell
$suite = rg --files tests | Where-Object { $_ -match '(^|\\)test_ms_.*\.py$' }
.venv\Scripts\python.exe -m pytest -q --tb=short `
  --junitxml=.codex-pytest-contract-sweep-migrated-20260922.xml `
  --basetemp=.codex-pytest-contract-sweep-migrated-20260922 $suite
npm test --prefix tests/postgres
```

Test migration: chronicle transport and gateway projections now bind images to
generated-media identities; retries require the exact unresolved selected
decision and cannot replace a generated moment; the route runtime double
matches current visuals-ready behavior; envelope tests exercise the closed
Frame Director and selected-moment boundaries. The old clip-review suite was
removed because review records no longer exist; current generated-media
lineage and no-review API coverage remains in `tests/test_generated_media.py`,
`tests/test_ms_generated_media_mechanical.py`, and
`tests/test_ms_production_run_routes.py`. The SQL interruption case now proves
paid artifact recovery without committing review or acceptance state.

### Tooling and fixture corrections

- The first broad invocation passed the literal PowerShell glob
  `tests/test_ms_*.py` to pytest and returned `ERROR: file or directory not
  found: tests/test_ms_*.py` / `no tests ran`. Enumerating `rg --files tests`
  through PowerShell and passing the resulting file list produced the full
  sweep above.
- A repository search initially named a nonexistent `morpheusewire` directory
  and returned `rg: morpheusewire: The system cannot find the file specified.
  (os error 2)`. The correct source directory is `pipeline/`.
- Guessed PostgreSQL test paths `tests/postgres/setup.mjs`,
  `tests/postgres/support.mjs`, and `tests/postgres/generated-media.test.mjs`
  were absent. `rg tests/postgres/*.mjs` also hit Windows wildcard error 123.
  The test inventory was corrected with `rg --files` and `rg --glob '*.mjs'`;
  the PGlite tests are individual files.
- The first new PGlite replay case used a different generated `job_id` for each
  media row, so it failed the `morpheuswire_pipeline_jobs` foreign key. The
  fixture now uses one seeded job ID; the full local PGlite suite passes **539
  tests**. This was a test-fixture defect, not a database migration failure.
- Initial XML summary one-liners had Python quoting and missing-node handling
  errors. A corrected ElementTree/Counter reader produced the per-suite counts
  above. No product outcome was inferred from those failed report commands.
- A first post-edit collection attempt found a literal `\\n` at the end of
  `tests/test_ms_visual_catalog_pdf.py` and returned
  `SyntaxError: unexpected character after line continuation character` at
  line 184. The stray characters were removed; `py_compile` and the full sweep
  then collected successfully.
- Pytest's default temp directory failed with
  `PermissionError: [WinError 5] Access is denied` at
  `%LOCALAPPDATA%\\Temp\\pytest-of-Nikoles`. All final pytest runs used the
  repo-local `--basetemp` directory.
- The first rerun of `npm test --prefix tests/postgres` caught an expected budget
  amount of 15000 where the actual settled total is 15001 (one director charge
  plus the 15000 media charge). The test expectation was corrected; the rerun
  passed.
- No authorized FFmpeg runner is available: `Get-Command ffmpeg,ffprobe` found
  no binaries and Python modules `av`, `ffmpeg`, and `imageio_ffmpeg` are absent.
  Docker is installed, but its engine pipe returned `permission denied`; WSL
  distro enumeration returned `Wsl/EnumerateDistros/Service/E_ACCESSDENIED`.
  Installing tools or changing host permissions was outside this run's
  authority.

The PostgreSQL/PGlite suite passed **539 tests** after the interruption
expectation correction and generated-media pointer replay case. Local tests use
isolated persistence/provider doubles where stated and do not establish live
database behavior. The Studio TypeScript project build, Vitest suite (**587
tests**) and production build passed in the earlier recorded run; they were not
rerun in this verification. No forward migration was applied. No live provider
call, connected staging Supabase run, native-browser journey with DB/log
correlation, deploy probe, or hosted CI result has been established. These
remain required before PR or deploy readiness. The project's post-deploy probe
remains mandatory.
