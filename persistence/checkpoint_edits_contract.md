# Atomic reviewed asset publication

This is an additive authority seam on the existing checkpoint command, approval
revision, publication, source snapshot, native run and fenced job tables. It is
not a standalone estate migration. The primary integrator owns registrations,
cutover, worker/frontend installation and live acceptance.

SQL tables/RPCs are additive; installing writer/admission guards is a migration
requiring estate cutover. Route edits are breaking: observed authority headers
and installed publisher callbacks are mandatory, and direct paid regeneration
or editing is rejected until an admitted fenced execution flow is installed.

## Migration order

Apply the exact frozen CAS dependencies and lane migrations in timestamp order:

1. `20261004040209_bounded_checkpoint_approval_authority.sql`
2. `20261004045636_atomic_reviewed_asset_publication.sql`
3. `20261004050009_atomic_native_production_dispatch.sql`
4. `20261004050120_approval_admission_owner_revision_guard.sql`
5. `20261004051839_approval_paused_admission_identity_guard.sql`

Both publication and human edit policy registries intentionally ship empty.
Only independently reviewed authentic producer checkers and complete logical
path sets may register policies. Fixture registrations are test-only.

## Compiler contract

`stage_compiler_publication_assets` takes explicit project/owner, stable UUID
command, operation, authoritative input/output authoring revisions, and artifact
specs `{logicalPath,assetKind,bucket,contentType,prior,metadata?}`. `prior` is null
for a new path, otherwise the full indexed CAS identity:
`{logicalPath,assetId,bucket,objectPath,sha256,byteSize}`. The adapter validates
and reads the whole bounded set before Storage I/O, preserves existing asset
UUIDs and derives new UUIDs from the entire command UUID and project/path.
The clone's folder name must equal projectId. Every resolved file uses the
Windows extended path helper for filesystem I/O, including paths over 260 chars.

`ensure_asset_synced(stage_only={ownerUserId,assetId,assetKind,bucket,contentType})`
is an explicit single-file stage with no implicit project/index/export/events.
`sync_project_tree(checkpoint_stage_map={logicalPath:stageSpec})` skips the
complete mapped set and graph aliases, suppresses implicit project/graph writes,
and leaves protected local production state untouched. It does not stage that
set itself; the caller separately supplies the terminal batch. Omitted options
retain legacy behavior and must not be used for registered reviewed paths.

It returns `{receipt,changes}`. The authentic worker checker consumes receipt
fields `operation,projectId,ownerUserId,inputAuthoringRevision,
outputAuthoringRevision,artifacts`, with each artifact holding
`{assetId,sha256,bytes,bucket,objectPath}`. Receipt construction is not producer
validation. The existing reviewed terminal checker must still build the exact
CAS `publication` and canonical fenced `transition` envelope.

`complete_checkpoint_pointer_publication` sends those envelopes, original source
assets/context and exact changes to the SQL RPC of the same name. Pointer
publication and the canonical terminal transition either both commit or neither
commits. Stable retry returns historical success plus live `pointersCurrent`;
a historical receipt must not be treated as current accepted output when false.

Staging uses CREATEONLY content-addressed human/compiler object keys, fresh
download/hash/size verification, then an immutable SQL staging receipt bound
to the Storage object UUID. It never writes accepted project asset pointers.
SQL verifies receipts and Storage UUID/size; the trusted service adapter owns
byte hashing. Failed publication can leave unreferenced immutable staged bytes.

## Human edit contract

Routes require `X-Morpheus-Command-Id` UUID and `X-Morpheus-Edit-Authority` JSON:

```json
{
  "approvalRevision": 3,
  "publication": {
    "publicationId": "00000000-0000-4000-8000-000000000001",
    "inputRevision": "observed-input",
    "outputRevision": "observed-output",
    "reviewAssets": [],
    "affectedPublications": [],
    "nativeRun": null
  },
  "sourceAssets": [],
  "sourceContext": {}
}
```

The frontend selects the correct earliest gate and complete affected vector
from the SQL snapshot while the user observes it. It must retain this envelope
for the edit and retries. No click-time server refresh may silently rebase it.
Native run authority is null or `{runId,version,revisionStamp}`.

`CheckpointEditPublisher` requires owner-scoped persistence,
`policy_for_path(logicalPath)` and `refresh_current(projectId)` callbacks. Its
`authority` and `publish` methods install the route dependencies
`checkpoint_edit_authority` and `publish_checkpoint_edit`. The resolver returns
registered `asset_kind,bucket,content_type`. Refresh must replace local indexed
state from current SQL authority, including production state, rather than merge
stale local files. Routes fail closed when dependencies/observed headers are
missing. Provider-driven regeneration/edit paths remain unavailable until an
authorized compiler flow is installed.

Mutations run only on a disposable tree hydrated from verified indexed bytes.
The final SQL transaction compares prior pointer identities, source snapshot,
approval revision and the complete observed proof vector; publishes pointers;
appends proof invalidations; withdraws downstream approval/outbox/consumers; and
closes the exact active native run. Paid settlement ambiguity rolls back the
entire edit with reconciliation required. Immutable proof and paid fact history
remain available. Retry resolves the canonical command journal and compares the
original request digest before replaying its full immutable SQL envelope.

## Native dispatch contract

The optional `update_pipeline_job(native_dispatch=...)` seam supplies command
UUID, approval command UUID/revision, run UUID/version and the current completed
authoring revision. The latter must equal the approved publication's actual
`output_revision`. Admission uses one SQL transaction and the existing unique
job row. Callers must honor returned `currentJob.status`, including cancelled
obsolete retries. There is no generic REST queue fallback.

## Integration acceptance gates

- Drain or explicitly reconcile legacy/inflight state before installing these
  guards. Generic legacy sync must exclude every reviewed path, including graph
  snapshot aliases and implicit project sync paths, and use the staged seam.
- Install authentic producer registrations, worker terminal wrapper, native
  dispatch caller, owner-scoped route callbacks and observed frontend headers.
- Verify migration owner/Storage trigger grants against the real predecessor
  estate and real Storage CREATEONLY/download behavior. Minimal SQL fixtures
  do not prove backend or role compatibility.
- Confirm accepted projections refresh from SQL, current native/output views
  drop closed runs, paid recovery preserves facts, and rejected edits do not
  overwrite live cache bytes. Source file edits stay blocked pending launch
  source protocol integration.
- Run the primary integrator's real website/worker/provider acceptance. This
  isolated lane does not prove production deployment or full website behavior.

## Isolated runtime bindings

Gateway and sidecar now bind `CheckpointEditRuntime` to the authenticated owner,
SQL-registered edit policies, and strict indexed byte replacement. The paired
`edit-workspace` response exposes the rendered workspace and its observed SQL
authority together. Sidecar rejects missing explicit forwarded actors and
shared-view observers. Gateway uploads also require the existing session write
lease before reading or publishing file bytes. Unbound provider and paid edit
routes fail closed before local or provider effects.

Studio captures this paired authority at the edit gesture, including before
debounced hero selection or resize completion. Each exact edit retains one
command UUID and original envelope across uncertain responses and page recovery.
Duration edits publish one frame batch. Definitive stale rejection requires a
fresh observed workspace; a network error retains the original command.

`ProductionRuns.dispatch` now calls SQL native admission; read-only preview is
`validate_dispatch`. The HTTP caller supplies approval authority, a stable
dispatch command UUID, and trusted server origin/build pins. Exact retries use
the original run/version and journaled server pins, then honor `currentJob.status`.
An obsolete receipt returns a conflict instead of queuing work. These bindings
do not install producer registrations or worker terminal hooks, and do not prove
Storage roles, production deployment, or real provider acceptance.

## Isolated verification

`tests/postgres/setup_human_publication.py` resets only the explicitly checked
`mw-human-8bbf` container bound to `127.0.0.1:59432`, with
`MW_HUMAN_ISOLATED=1`. It loads actual canonical fence/terminal/native close and
output snapshot functions plus these migrations. Its synthetic registrations
and explicit fixture Storage privilege grants are not production policy.
