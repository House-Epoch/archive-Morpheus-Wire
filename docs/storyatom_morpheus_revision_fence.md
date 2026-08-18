# Story Atom ↔ Morpheus Revision-Fenced Execution Contract

This document is the implementation northstar for fixing the remaining Story Atom / Morpheus pipeline coordination failures.

## Implementation status

The remaining dual-authority hole — web pods calling `storyatom revision` and
rewriting jobs — is closed by `pipeline.storyatom.consumption` and
`pipeline.storyatom.progression`. The packaged fingerprint is authored truth.
Queue rows are attempts. Durable completion facts outrank leftover errors.

PR #467 implements the contract together with upstream Story Atom PR #60:

- Story Atom packaging owns a deterministic scoped `sha256:` fingerprint of the canonical generation handoff; the wire field remains `authoring_revision`, but the digest identifies packaged agent-authored truth and does not deterministically author, infer, or complete story content.
- `resolve_package_authority()` is the only execution-lane classifier. Revisioned frame, comic-page, and clip work is package-native and fails closed on missing, corrupt, stale, ambiguous, or unversioned-v2 handoffs.
- Planner completion requires the logical package, durable artifact, package hash, reference-binding hash, and exact current/job/package authoring revision. Aliases are lookup evidence only.
- Planning and the user/spend gate precede every provider call. Force is limited to explicitly safe retry states and cannot cross dependency, gate, active-owner, or revision boundaries.
- Pipeline jobs claim a project-wide lease token and monotonic fence version. Heartbeat, publication, terminal writes, requeue, stale repair, and sidecar prelaunch are ownership-conditional.
- An authoring A→B transition stops before paid media, revision-binds the unspent approved reservation, and atomically requeues a media-only B claim. Revision-bound retries do not adopt B silently.
- Recovery and queue APIs expose structured execution/readiness/revision state through Problem Details; Studio preserves that state and maps it to review, wait, replan, retry, and diagnostics UX without parsing raw prose.
- Production stamps and workflow observability retain package/lane/revision/decision evidence so stale-alias, missing-fingerprint, and revision-mismatch anomalies remain auditable.

## Agent-authority invariant

Agents are the only creative authority. They emit the fields, nodes, choices,
relationships, timings, and renderer-facing meaning that become Story Atom
truth. The Store preserves those emits. Graph construction may mechanically
index an explicitly declared CID or pointer and may report a missing or dangling
declaration, but it must not infer a relationship, calculate a creative fact,
choose a default interpretation, repair an omission, or synthesize a node.

Packaging is the sole deterministic programmatic boundary. It may validate
authored shapes, resolve explicitly named CIDs, serialize declared fields in a
stable order, enumerate gaps, and hash the resulting handoff. It remains
non-authoring: a missing agent field becomes a gap/blocker, never a calculated
answer. The `authoring_revision` name is retained for wire compatibility; its
value is a package fingerprint over agent-authored truth, not a programmatic
Story Atom authoring algorithm.

## Core diagnosis

The normal worker sequence is already synchronous at the child-process level:

```text
Story Atom authoring child
    -> exits successfully
Morpheus media child
    -> starts afterwards
```

The remaining failures are therefore not primarily caused by Morpheus literally reading while Story Atom is still running. The deeper problem is that Morpheus has several independent notions of readiness and completion and no single revision-fenced handshake proving that every package and every reused production artifact belongs to the exact current Story Atom authored checkpoint.

Today the runtime can independently consider any of the following sufficient evidence of readiness:

- a Story Atom graph/package file exists;
- a package is structurally valid;
- a clip package is `provider_ready`;
- a production artifact exists;
- an alias points to a production artifact;
- a phase/stage completion guard returns true;
- a queue job is retrying a previously-authored target.

Those are different facts. They must not be treated as interchangeable.

The pipeline must answer one question consistently:

> Is this package, job, reference binding, and production artifact derived from the same current Story Atom authored revision?

## Failure modes found on current main

### P0 — Video v2 can still fall through to the legacy Morpheus semantic clip path

`run_clip_generation()` attempts package-native execution, but the package path is wrapped by a broad exception handler. If package reading/planning/execution raises, the runtime can log that package rendering is unavailable and then fall through to the old `StoryAtomGraph` / picture / `video_prompt` path.

For Story Atom Video v2 this is forbidden.

A v2 package failure is not permission for Morpheus to reconstruct or re-plan the clip. It must fail closed with an explicit package/readiness error.

### P0/P1 — Existing clip artifacts can be skipped before package freshness is evaluated

The package-native clip wrapper can skip a clip because `video_available()` is true for the logical clip or one of its frame aliases before the shared package planner evaluates current package and reference hashes.

This permits:

```text
render clip from package A
Story Atom authors package B
old clip A still exists
video_available == true
Morpheus skips
```

The shared package planner already knows how to classify `COMPLETE`, `STALE`, `WAITING_FOR_REFERENCE`, and related states. No media workflow should pre-empt that planner with a simpler artifact-exists test.

### P1 — `provider_ready` does not prove package freshness

A Story Atom package can be valid and provider-ready while still being an older handoff than the current Story Atom Store / canonical authored checkpoint.

Current package manifests need an authored revision / checkpoint identity that Morpheus can compare against the current Story Atom authority.

“Valid package” and “latest package” must become separate, explicit checks.

### P1 — Multiple runtime authority models still coexist

Morpheus now has a strong package-native spine:

```text
PackageRegistry
-> plan_packages
-> ReferenceResolver
-> production_state
-> execute_packages
```

But the live media workflow still contains raw Story Atom graph execution paths for frames/pages and a legacy video fallback.

Different product operations can therefore read different representations of Story Atom truth at different moments.

Target state: all Story Atom-owned media semantics enter Morpheus through package-native execution. Raw graph reads may remain for read-only inspection, migration, or non-semantic lookup, but not as a competing media authoring/planning authority.

### P1/P2 — Video authoring is invoked from both worker orchestration and direct media CLI safety logic

The worker bridge correctly schedules the dedicated Story Atom Video authoring child before the clip-render child. `pipeline.media.cli --render clips` also defensively calls `run_stage_video()` before reading clip work.

That duplication is acceptable only if the stage no-op/completeness test is revision-aware. Otherwise both callers share the same weak assumption that an existing provider-ready package is necessarily current.

### P1/P2 — Targeted media retries intentionally skip Story Atom re-authoring

Targeted `--only` retries are designed to repair existing media without rerunning the Story Atom authoring stage. That is desirable when the authored revision is unchanged.

It is unsafe when the Story Atom authored revision has changed since the failed attempt. A retry must carry the authored revision it was authorized against and refuse stale execution.

### P2 — Queue claims are job-row fenced, not inherently project-authoring fenced

The queue primary key/upsert identity is `(project_id, job_key)`, so different operation keys can coexist for one project. Claiming locks one eligible row. The SQL claim boundary does not itself guarantee one active authoring mutation lane per project.

Application scheduling currently reduces this risk by checking active jobs, but the shared Story Atom sandbox and production state are too important to rely only on web-side scheduling etiquette.

Add a project-scoped execution/authoring fence so two distinct jobs cannot concurrently mutate one project's Story Atom authored state.

## Northstar contract

Introduce one deterministic **generation-package fingerprint**, carried in the
existing `authoring_revision` wire field.

Conceptually:

```text
storyatom_authoring_revision = H(canonical package(agent-authored truth))
```

The fingerprint is computed only by the package compiler over its final scoped
consumer contract. It must change when the agent-authored package inputs change
and remain stable when they do not. Store row ids, database bytes, mtimes, run
ids, and programmatically inferred story facts are forbidden inputs.

Every Story Atom package handoff must carry this revision.

Every Morpheus job that executes Story Atom-derived media must carry the expected revision.

Every production artifact produced from a package must record the revision.

Required conceptual fields:

```text
Story Atom handoff/package:
  authoring_revision

Morpheus queue job:
  expected_authoring_revision

Morpheus production_state:
  input_authoring_revision
  input_package_hash
  reference_binding_hash
```

Before paid media execution:

```text
current_storyatom_authoring_revision
    == package.authoring_revision
    == job.expected_authoring_revision
```

A completed artifact is reusable only when:

```text
artifact.input_authoring_revision == current Story Atom revision
AND artifact.input_package_hash == current package hash
AND artifact.reference_binding_hash == current resolved binding hash
```

Artifact existence alone is never sufficient.

## Required implementation slices

### Slice 1 — Define and expose the Story Atom package fingerprint

- Add a deterministic fingerprint of the canonical scoped generation handoff; do not add deterministic story-authoring logic.
- Make it available through the Morpheus vendor boundary without interpreting story semantics.
- Ensure the revision changes when canonical authored Story Atom truth changes.
- Ensure repeated packaging of unchanged authored truth keeps the same revision.
- Persist the revision into generation-package handoff metadata.
- Add schema/version compatibility handling for legacy package files that lack the field.

### Slice 2 — Make PackageReader / PackageRegistry freshness-aware

- Parse and expose `authoring_revision` on the manifest/package registry.
- Compare the handoff revision against the current Story Atom authored revision.
- Distinguish:
  - missing package;
  - corrupt package;
  - unsupported schema;
  - valid but stale package;
  - valid and current package.
- Never silently choose an older package because it happens to exist.
- If multiple handoff files exist, selection must prefer the current authoritative revision rather than filename/existence alone.

### Slice 3 — Unify readiness under the package planner

- Make `plan_packages()` the single authority for package execution readiness.
- Remove media-layer early skips that only check artifact existence or aliases.
- A package item may be `COMPLETE` only when package hash, binding hash, authored revision, and durable artifact state all agree.
- Return `STALE` when any current input fingerprint differs.
- Preserve explicit `WAITING_FOR_STORY_ATOM`, `WAITING_FOR_REFERENCE`, `WAITING_FOR_PARENT`, gate, queued, generating, failed states.

### Slice 4 — Fail closed on Story Atom Video v2

- Remove broad package-native exception fallback into Morpheus semantic clip planning for v2.
- If current Story Atom v2 packages exist or the project is on the v2 contract, package errors must surface explicitly and stop paid generation.
- No v2 project may reopen Story Atom graph data to reconstruct missing dialogue, motion, frames, state, voices, timing, or clip grouping.
- Keep legacy compatibility only behind an explicit legacy-package dispatch condition.
- Log/record the selected execution lane (`video_v2_package`, `legacy_package`, etc.).

### Slice 5 — Fix clip freshness and alias behavior

- Do not treat `video_available(clip_id)` or frame aliases as proof the logical package is current.
- Let package planning inspect `production_state` hashes/revision first.
- Preserve frame aliases for UI lookup, but aliases cannot bypass stale detection.
- Confirm export still emits each logical v2 clip exactly once in Story Atom sequence order.

### Slice 6 — Revision-fence worker jobs and targeted retries

- Stamp `expected_authoring_revision` when a Story Atom-derived job is created/authorized.
- Re-check revision immediately before executing paid media.
- Targeted retries may skip Story Atom re-authoring only if their expected revision still equals the current revision.
- If the revision changed:
  - do not execute the stale retry;
  - mark/reclassify it as requiring current package authoring/planning;
  - rebuild the correct dependency scope from current packages.
- Preserve spend authorization semantics so a hold for revision A cannot silently finance work for revision B without revalidation.

### Slice 7 — Make stage completeness revision-aware

- `stage*_complete` and Video-v2 completeness must distinguish current authored output from stale files left on disk.
- Existing package files from an older authored revision must not make Story Atom authoring a no-op.
- Direct `media.cli` safety authoring may remain, but its idempotent no-op must prove current revision equality.
- Preserve the current synchronous child ordering in the worker bridge.

### Slice 8 — Finish package-native media cutover

- Route Story Atom frame generation through package-native planning/execution.
- Route Story Atom comic-page generation through package-native planning/execution.
- Route Story Atom clip generation exclusively through package-native execution for current package families.
- Remove semantic reconstruction/fallback from live Story Atom media paths.
- Raw `StoryAtomGraph` remains acceptable for read-only UI/debug/migration surfaces only where it does not choose creative media meaning.

### Slice 9 — Add project-scoped authoring/execution fence

- Prevent two workers from concurrently mutating the same project's Story Atom sandbox/authoring state.
- Fence must work even when the jobs have different `job_key` values.
- Prefer an atomic database/claim-level or durable lease solution rather than an in-process lock.
- Define behavior for:
  - queued different operations on same project;
  - stale worker recovery;
  - retry/requeue;
  - cancellation;
  - rolling deploy interruption.
- Media work that is proven revision-stable and non-mutating may be parallelized only if it cannot race shared production-state writes.

### Slice 10 — Production-state and observability audit

Persist enough evidence to diagnose every decision after the fact:

- current Story Atom authored revision;
- package authored revision;
- job expected authored revision;
- package id/kind/schema;
- package hash;
- reference-binding hash;
- resolved dependency ids;
- selected execution lane;
- stale/block reason;
- provider/model;
- final artifact id/path;
- retry/job identity;
- timestamps.

A bad run should make it obvious which revision every participant believed was current.

## Required regression matrix

### Temporal freshness

1. Author Store A.
2. Package A.
3. Render artifact A.
4. Mutate Story Atom authored state to B.
5. Leave package A and artifact A physically present.
6. Trigger media/retry.

Required result:

```text
package A recognized as stale
-> current Story Atom package B authored/refreshed
-> artifact A classified stale
-> B executes
```

Forbidden outcomes:

```text
artifact exists -> skip
```

or

```text
package failure -> legacy semantic fallback
```

Run this shape for:

- frame;
- comic page;
- logical video clip.

### Retry revision fence

- enqueue/authorize retry against revision A;
- change Story Atom to revision B before claim/execution;
- prove the retry does not execute A and does not silently reuse A's authorization state.

### First-run / retry lane parity

- first Video-v2 run authors current packages then executes v2;
- retry executes the same v2 package lane;
- package read failure on either run fails closed rather than invoking old Morpheus clip planning.

### Artifact staleness

- package hash changes, same refs -> stale;
- reference-binding hash changes, same package -> stale;
- authored revision changes while package file remains -> stale;
- all three unchanged -> complete/reusable.

### Package selection

- old and current handoff files coexist;
- registry selects current revision only;
- current package missing -> explicit waiting/failure, never older silent fallback.

### Concurrency

- create two different job keys for one project;
- let two workers attempt claim/execution;
- prove only one authoring mutation lane enters the Story Atom sandbox;
- prove stale-owner recovery releases the fence safely;
- prove user Stop/requeue behavior remains correct.

### Alias/export

- one v2 logical clip owns multiple frames;
- frame aliases resolve to its artifact;
- stale logical package is not hidden by aliases;
- final export emits logical clip exactly once in Story Atom sequence order.

## Expected code areas

At minimum inspect and update as needed:

- `pipeline/storyatom/adapter.py`
- `pipeline/storyatom/cli.py`
- `pipeline/storyatom/packages/reader.py`
- `pipeline/storyatom/packages/registry.py`
- `pipeline/storyatom/packages/planner.py`
- `pipeline/storyatom/packages/execute.py`
- `pipeline/storyatom/packages/clip_runtime.py`
- `pipeline/storyatom/production_state.py`
- `pipeline/media/cli.py`
- `pipeline/media/workflow.py`
- `pipeline/media/items.py`
- `pipeline/media/export.py`
- `pipeline/ensemble/worker_bridge.py`
- `persistence/pipeline_jobs.py`
- relevant worker claim/recovery code
- Story Atom vendor contract/schema where the authored revision must originate
- tests for Story Atom packages, worker bridge, queue claim/retry, media workflow, Video v2, export, and production state.

## Implementation checklist

- [x] Define the deterministic package fingerprint carried as `authoring_revision`, without deterministic story authoring.
- [x] Add the revision to current Story Atom generation-package handoffs.
- [x] Parse/expose it through Morpheus `PackageReader` / `PackageRegistry`.
- [x] Reject/classify stale package revisions before media planning.
- [x] Add `expected_authoring_revision` to Story Atom-derived queue jobs.
- [x] Add `input_authoring_revision` to production-state execution records.
- [x] Make package planner compare authored revision + package hash + reference-binding hash.
- [x] Remove artifact-exists early skip ahead of clip package planning.
- [x] Remove Video-v2 catch-all fallback into legacy semantic clip planning.
- [x] Keep legacy compatibility only under explicit legacy dispatch.
- [x] Make Story Atom stage/package completeness checks revision-aware.
- [x] Make targeted retries refuse stale authored revisions.
- [x] Revalidate spend/gate authorization when authored revision changes.
- [x] Route current Story Atom frame generation through package-native planner/executor.
- [x] Route current Story Atom comic-page generation through package-native planner/executor.
- [x] Keep Video v2 exclusively package-native.
- [x] Prevent old package files from winning simply because they exist.
- [x] Add durable project-scoped authoring/execution fencing across different job keys.
- [x] Preserve cancellation, stale-running rescue, requeue, and deploy recovery behavior.
- [x] Persist revision/lane/fingerprint evidence for observability.
- [x] Add Store A -> Store B stale-package regression for frames.
- [x] Add Store A -> Store B stale-package regression for comic pages.
- [x] Add Store A -> Store B stale-package regression for clips.
- [x] Add first-run/retry Video-v2 lane-parity regression.
- [x] Add targeted-retry revision mismatch regression.
- [x] Add concurrent different-job-key same-project fence regression.
- [x] Add alias-does-not-mask-staleness regression.
- [x] Add current-package-selection regression with old+new handoffs present.
- [x] Run focused package/media/worker/queue/video/export suites.
- [x] Run final architecture grep for live Story Atom semantic fallbacks in Morpheus.

## Definition of done

This work is complete only when all of the following are true:

1. Morpheus can name the exact current Story Atom authored revision for a project.
2. Every current generation package identifies the authored revision it belongs to.
3. A media job cannot execute a package from a different authored revision.
4. A targeted retry cannot execute after Story Atom changed without re-planning against the new revision.
5. Artifact existence alone can never produce `COMPLETE`.
6. Package hash, reference-binding hash, authored revision, and artifact state jointly decide reuse/staleness.
7. Video v2 never falls back to Morpheus semantic clip planning on package failure.
8. First run and retry choose the same authoritative Video-v2 lane.
9. Frames, comic pages, and clips use the shared package-native readiness/execution spine for Story Atom-owned semantics.
10. Old package files can coexist on disk without being mistaken for current truth.
11. Stage completeness/no-op decisions are authored-revision aware.
12. Two different jobs for one project cannot concurrently mutate the Story Atom authoring sandbox.
13. Queue recovery/cancel/retry/deploy behavior still works under the project fence.
14. Production state records enough revision/fingerprint evidence to explain every reuse, stale, block, and render decision.
15. The temporal A -> B regression proves stale packages and stale artifacts are rejected even when all old files remain present.

## Forbidden shortcuts

Do not fix this by adding sleeps, polling arbitrary file mtimes, retrying package reads until something appears, or widening broad exception fallbacks.

Do not create another Morpheus narrative/version graph.

Do not let Morpheus interpret story meaning to decide whether stale content is “close enough.”

Do not make `provider_ready`, file existence, or alias existence stand in for authored freshness.

Do not solve same-project concurrency with only an in-memory Python lock.

The desired architecture is simple:

```text
Story Atom authors revision R
        -> packages stamped R
Morpheus job expects R
        -> planner validates R + package hash + bindings
        -> provider executes
        -> production artifact stamped R
```

If any participant is not on R, execution stops or re-plans before money is spent.
