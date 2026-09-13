---
tags: [type/handoff, project/morpheus-wire, integration]
updated: 2026-09-13
status: interfaces-for-owner-acknowledgment
---
# Agent D integration coordination

This note establishes file and interface boundaries before A/B/C parallel edits.
It does not authorize a release. The owner assigned this task to Agent D on
2026-09-13. No A/B/C task identity was visible in the app inventory at that time;
their branch/task mapping is requested. Do not start duplicate implementations
against unknown concurrent owners. Agent D continues independent validation and
evidence work while that mapping is resolved.

## Starting integration

Owned consumer branch: `integration/sequential-director-20260913`, draft #788,
published head `37ba8ca11f49fa9ec9b07415af5e550bd9ea8035`, based on #785
`aa801f2fe8629fe0175bcede6397af80421b16bc`. It already contains #787
`a601adc94fb7bdeceb7db9af5581b03ce3f45ad0`, including the owner catalog reference
clarification, plus the scoped prior implementation. Vendor draft #136 is
`e96a60ec305d6df540ab86e9870c9b663d6de124`, based on
`d050322f5b1fcf96f141b0a1b4e1cd1e837e0251`, combining #134 and #135 once.
Agents must fetch these and report their own exact current heads before editing.
Do not redo the saved semantic roster, appearance resolver or frame guard already
present; review and extend them at the actual missing runtime boundaries.

## Exclusive file ownership

| Owner | Owned implementation | Cross-owner boundary |
| --- | --- | --- |
| A | StoryAtom semantic prompts/context/runner/contracts/package code and tests; Morpheus `pipeline/storyatom/` and its tests | A publishes the immutable semantic handoff; B consumes it. A does not change Director compiler or Studio. |
| B | Morpheus `pipeline/directing/`, `pipeline/production/`, production API writes, worker execution, production persistence and migrations; related tests | B owns all new SQL numbers and durable publication transactions. Request A changes to vendor, C changes to read DTO/UI. |
| C | `apps/morpheus-studio/`, authenticated read-only workspace/presentation/export projections and tests | C consumes durable revision and recovery DTOs; no money/admission SQL or independent status authority. |
| D | Integration branch, `.github/workflows/`, dependency/test harnesses, cross-system adversarial tests, evidence and release documentation | D does not edit A/B/C runtime files after this ownership assignment without a recorded reassignment. |

Shared files such as worker entrypoints, read/write route modules and persistence
repositories require a single named owner before either side edits them. B owns
write semantics; C owns read projection. If both live in one file, one owner
implements the coordinated patch and the other reviews it. Each agent works on
an owned branch/worktree; D merges exact reviewed commits, never force-pushes or
rewrites another owner's branch.

## A/B semantic handoff boundary

Freeze the following invariants; A and B must acknowledge concrete schema/API
names before either commits a consumer-dependent schema change:

- The selected saved profile remains `storyatom.semantic_only/v1`, with the
  existing complete-output contract. Missing profile/output fields cannot turn
  a saved new run into a legacy request. Freedom and explicit expansion are
  saved before purchase. A supplies the installed executable roster and final
  semantic completion state; B must not maintain another semantic scheduler.
- The handoff uses existing exact ArtifactReference and revision conventions.
  It identifies the immutable source revision, normalized grid/source hash,
  semantic graph revision and cloud artifact, vendor SHA, prompt/policy identity,
  completed enabled agents/waves and unresolved requirements. Required values
  cannot be inferred from filenames, display names or leftover scratch.
- Graph/source/dialogue bytes remain unchanged. No scene_, beat_, scene-indexed
  looks, preauthored CoveragePlan or later vendor media package is required for
  the new film handoff. Do not represent absence with fake scenes or empty
  manufactured coverage. B obtains trusted adaptation requirements from this
  complete semantic artifact.
- A persists a coherent result before publishing completion. A failed or
  incomplete complete-call response remains failed retained evidence. A retry
  or transport recovery cannot add hidden semantic authorship. Independent
  completed outputs may be projected without mutating in-flight frozen inputs.
- B binds the new production run and its immutable policy to the exact handoff
  and existing frozen EntityCatalog; catalog and production revisions remain
  separate from semantic/source revisions. A mechanical reference update cannot
  repurchase a semantic parent.

Concrete handoff schema and API names are intentionally not invented by D before
the responsible owners identify their existing interfaces. The integration gate
is an A/B schema fixture and real subprocess round trip accepted by both owners,
followed by D's negative downgrade/hash/closure and cold-restore tests. Pending
acknowledgment means interface coordination is open, not implemented.

## B/C durable publication, status and error boundary

- Use existing durable project/run/artifact/event records and outbox mechanisms.
  Do not introduce another status store. B owns the transaction that commits a
  coherent artifact/state change and its publication/outbox identity together.
- The read snapshot and every delta must carry the same project-scoped monotonic
  durable revision/cursor. Define its concrete DTO field and database source
  jointly before C implements ordering. Wall-clock timestamps, arrival order,
  local counters and unrelated request IDs are not publication revisions.
- Polling, sockets, chat/recovery refresh and reconnect enter one hydration rule.
  Reject older same-project revisions; project switch invalidates old in-flight
  responses. Omitted partial fields mean unchanged. Deletion requires explicit
  authorized tombstones. Preserve completed data, selection, focus and scroll.
- Reconnect obtains an authenticated coherent snapshot and cursor, then resumes
  deltas without gaps or stale replacement. Two clients must converge without
  either browser advancing backend work.
- B publishes truthful authoring/reference/frame/video/finishing status and
  structured errors through existing DTO conventions. Recovery actions are
  server-authorized capabilities tied to exact saved run/request revisions,
  never inferred from an error string or synthesized by the browser.
- Correlate sanitized source/semantic/run/attempt/artifact and publication IDs.
  Do not include signed URLs, bearer tokens, base64 images or private story text
  in operational metadata. Unknown cache/cost metrics stay unknown.

B/C acceptance must include revision 12 before 11, reconnect after missed
events, two clients, project switch, active edit with late obsolete work and
partial omission versus deletion. D reviews the agreed concrete DTO fixture
and then independently tests the integrated route/store behavior.

## Migration ownership and merge order

B is the sole allocator of new production SQL migration names after this note.
The existing integration guard `20260913105750_ms_sequential_frame_position_guard.sql`
is reserved and unapplied. Preserve it or replace it through an explicitly
reviewed unshipped consolidation; do not duplicate its trigger or frame budget.
Coordinate additive publication/recovery SQL under B with C's DTO before code
lands. Record each exact filename/hash and prerequisites in the manifest.
Never replay #692/#708 historical SQL by PR number. No remote migration is allowed.

Merge order: A vendor and semantic contract; B consuming runtime and coordinated
SQL; C matching read/UI projection; D cross-system tests and final exact vendor
pin. B/C may develop independently only against their acknowledged common
fixture. D reruns affected integration suites at every meaningful merge and the
full supported suites at the final combined candidate. Base/pin movement changes
the evidence identity and requires revalidation.

## Outstanding D gates

Q09: the exact stacked PR base is now in the existing CI pull_request trigger.
Run 34754368171 proves the event fires, but account billing prevents jobs from
starting. No protections or secret access were broadened. Q10: the actual
resolved dependency audit is being collected; no exception is preapproved.
Q21: supported source/scope envelope, numeric capacity, quality/latency thresholds
and release date remain owner/lead decisions. Do not invent them to close a gate.

Q22: the existing tests are evidence for scoped helpers and runtime boundaries,
not proof of the missing customer journey. The required Browser skill and
`mcp__node_repl__js` are not exposed in this session; restore that supported
browser workflow before browser acceptance. Hosted/paid proof remains separately
cleared only after offline acceptance. No canary is proposed from the current
incomplete runtime.
