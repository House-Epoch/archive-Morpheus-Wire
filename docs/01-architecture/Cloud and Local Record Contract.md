# Morpheus Wire cloud and local record contract

Status: shared domain contract under staged implementation. The owner-scoped
recall service and dedicated OAuth security store are deployed. Local identity
preservation is implemented. The metadata command extension is implemented with
separate schema, writer-cutover and MCP exposure gates; its actual rollout is
recorded in `ChatGPT First Migration.md` and its contract in `Project Metadata Commands.md`. The local outbox, source writes and execution cutover still require
integration and proof. This document does not approve destructive thinning or
imply that unimplemented facilities already exist.

## Operating surfaces and durable records

ChatGPT is the first operating surface. Its hosted MCP adapter invokes shared
domain services and runs without Electron, a local workspace or a registered
user computer. Electron is the second operating surface, using those domain
contracts with local storage/execution adapters. The website moves toward
generated-asset viewing and account management only after replacement operations
work and their recovery paths are proven.

Supabase provides the hosted copy of accepted shared records, source/media
objects, recall and synchronization. It is not inherently the owner of every
workflow. A cloud-created project must have complete durable cloud records and
source references; downloading it is optional. A local installation can retain
its working source, records and queued proposals without becoming an authority
for cloud account grants, payments or another executor's claims.

Story Atom remains the sole narrative model. Its
`story_atom/<sandbox>/store.db` is authored source; the graph JSON is a
projection. Preserve the pinned model's CID, scope, GUID, version, history and
human locks. No sync envelope, MCP response or Electron summary is a second
story model. ADR-002's blanket cloud-only durability assumption is superseded
only for fields that complete this staged contract and cutover.

## Canonical identities, schemas and writers

The wire/read envelope has `envelope_schema_version=1`. That version does not
claim an existing database row or Story Atom package uses a new stored schema.
Additive stored records introduced by this migration must declare their own
schema version. Reject unsupported versions and preserve their raw bytes for
recovery; do not silently coerce them.

| Record or fact | Stable identity | Revision or concurrency token | Authorized writer |
| --- | --- | --- | --- |
| Project directory and ownership | Existing `user_projects.id` text ID; account UUID | Existing ownership authority; not a listing timestamp | Account/project admission policy |
| Project display name | Same project ID | `metadata_revision`, display metadata only; separately gated deployment | Shared project command transaction |
| Metadata command receipt | `(owner_user_id UUID, command_id UUID)` | Immutable schema-1 request digest and applied metadata revision | Canonical metadata command transaction |
| Story Atom node | Existing project, CID and scope; retain GUID/version/history | Existing Store authoring semantics | Story Atom source commands |
| Accepted source checkpoint | Existing project and exact Store/graph asset references | Existing `authoring_revision` package fingerprint and exact byte hashes | Reviewed source/checkpoint publication contract |
| Approval | Existing project and checkpoint command identity | Existing `approval_revision`, source/context vector and publication evidence | Existing approval command transaction |
| Asset | Existing asset ID and logical project path | Bucket/object path, SHA-256 and byte size; source linkage when established | Authorized staging/publication service |
| Initial outline operation | Existing deterministic launch UUID and launch-intent UUID | Frozen input revision and existing claim/fence | Launch admission and worker contracts |
| Later production operation | Existing run, command, job and attempt identities | Existing run version, frozen source revisions and fence token/version | Run/dispatch/worker contracts |
| Provider purchase | Existing purchase, billing and provider request identities | Existing accepted-purchase journal and reconciliation state | Financial/provider execution authority |

The canonical Project view contains the existing ID, owner binding, schema
version of the view, display metadata, its named revision, and source/projection
references. The Story view contains references to the existing Story Atom source
package and projection, with verified linkage or an explicit unknown value.
The Asset view contains the existing asset ID, project ID, logical path, content
hash/type/size, storage reference and provenance. The Operation view contains
existing command/run/job identities, actor, operation type, frozen inputs and
revisions, execution placement, authoritative state and durable receipts.
These views do not acquire independent lifecycle authority.

Cloud project IDs remain unchanged. New cloud creation retains the existing
owner/request-derived identity contract. The scaffold's historical
`sw_lg_...` identifier is an alias. Opening or importing a project never mints
a replacement ID. Filesystem URL aliases remain distinct from record IDs and
must reject collisions between local roots.

`metadata_revision` must not change when a job updates progress, a cover changes
or an approval moves. It is never substituted for an authoring revision,
approval revision, object hash or timestamp. The existing generic project
revision remains unknown until an actual contract defines it.

## Field authority and authorized writes

The verified principal supplies the account identity. A tool argument, local
manifest or sync payload cannot choose its effective owner. Every call,
including a command replay, checks current account and project authorization.
Current recall supports the existing owner policy; do not imply team support
until membership rules are implemented.

For the proposed name extension, `user_projects.name` is canonical and
`morpheuswire_projects.name` is its compatibility projection. One transaction
updates the canonical name, its metadata revision, the compatibility name and
the durable receipt. Source creation inputs, onboarding, manifest bytes,
approval and job fields retain their own writers.

Before a covered write is enabled, route its old entry points through the shared
command service and enforce its database writer guard. Keep existing readers
and unrelated writers. Do not allow uncoordinated old and new writers for the
same fact. A stale hydration or manifest upsert cannot undo an accepted rename.
Missing or owner-mismatched compatibility records produce an explicit
reconciliation requirement before mutation.

Story writes act on exact source identities, base revisions and before values,
preserve locks/history, regenerate projections, validate a quiescent package and
publish through the source/checkpoint contract. Editing graph JSON alone is not
a source write. Do not label an authoring operation as a pipeline producer job
merely to bypass publication requirements.

## Revisions, offline queues and reconciliation

Every mutable command supplies its observed, specifically named revision.
Compare-and-swap accepts exactly that base, increments once and returns a durable
receipt. A mismatch returns a conflict and bounded current facts. Fetching a
new base server-side to make a stale request succeed is forbidden.

An offline proposal records authenticated owner binding, project ID, command
UUID, immutable normalized request, request digest and base revision in a
durable local outbox before submission. A local UI may display a pending overlay;
it must not label it as an accepted shared revision. Local-only projects retain
their local identity and explicit unbound state until a reviewed association
operation establishes cloud ownership.

Queue delivery state belongs to synchronization, not the pipeline lifecycle.
Dependent edits remain blocked until their predecessor's accepted receipt
establishes the next base. On restart, recover the queue and query receipts,
then retry the same command identity if needed. A conflicting proposal remains
visible with its original payload and base preserved.

Reconciliation creates a new command with an explicitly observed base and a
link to the superseded proposal. Never mutate an already submitted command,
silently rebase it, or apply last-write-wins to source, approvals, operations or
financial facts. Deletion/sync tombstones need their own revisioned admission
and retention policy; this slice neither deletes records nor prunes recovery
evidence.

## Operation identities, retries and recovery

A stable command ID identifies one normalized request. Reuse with a different
project, payload or base is an identity conflict. Identical replay returns the
original receipt separately from current state, which may have advanced.
A lost acknowledgement must not cause a new job or purchase.

Before an external effect, persist the admitted operation, frozen input
revisions, execution placement and applicable authorization. Use existing
claim/fence contracts for executor ownership. Persist checkpoints and provider
request/receipt identity as soon as known. Only the current fenced executor can
publish results or finalize its operation.

An interrupted or ambiguous provider submission enters recovery: inspect its
existing purchase and provider request first. Retry only where that provider's
documented idempotency/status contract proves it safe. Do not fall back to a
different provider/account or submit another purchase to resolve uncertainty.
Source acceptance, approval, execution completion and paid settlement are
distinct facts governed by their existing contracts.

## Media references, access and delivery

Preserve asset row identities and historical object bytes. A logical asset
catalog pointer can change; only verified content-addressed byte references are
immutable. Carry bucket/object path, SHA-256, byte length and MIME type. Validate
ownership, path containment, configured storage authority and bytes before
claiming a source package was retrieved.

The cloud adapter reuses the existing Assets publisher's normalized project
prefixes and `objects/<kind>/<sha>` codec. No object relocation is needed for
the recall slice. Never treat a local path as a cloud locator or copy an expiring
provider URL as a durable source package.

Media delivery issues an authorized five-minute signed link. The holder can
use it until expiry. Revoking access stops new links; it does not revoke links
already issued. A signed link is a delivery capability, not permanent public
publication. Downloads verify referenced bytes and hashes before an atomic
local import; incomplete packages remain explicitly incomplete.

## Dedicated authorities outside blind mirroring

Account/authentication records, OAuth clients/grants/tokens, roles and consent
are security records. Credits, wallets, orders, subscriptions, reservations,
settlements, budgets and accepted purchases retain financial authority.
Provider credentials stay in server or platform credential storage.
Live executor claims, leases/fences, job acceptance and purchase reconciliation
retain their execution authority.

Project synchronization may carry authorized references or read projections of
these facts when useful. It cannot create, transfer, merge, settle or delete
them. It must never export service keys, refresh tokens or platform credentials
inside a project package.

## Staged migration and acceptance

1. Preserve and inventory work, records, source packages and media. Record IDs,
   counts, hashes, unavailable paths and non-atomic capture limitations.
2. Establish authorized cloud recall and delivery. Prove actual OAuth linking
   separately from server deployment, backend diagnostics and mocked tokens.
3. Add the bounded metadata command schema, guard existing writers, switch its
   entry points and prove CAS, replay, rollback and restart recovery.
4. Add exact source-package import/export and local adapters/outbox, then
   source writes and operations using the existing domain contracts.
5. Reconcile old/new reads and accepted records. Switch operating workflows
   after parity, then retire website controls through an explicit rollback
   window. Destructive data thinning requires preserved exports and verified
   record/hash reconciliation.

Meaningful checks cover unauthenticated/cross-owner rejection, stale revisions,
same-ID/different-request conflicts, one receipt after racing retries, rollback
of partial writes, interrupted-operation recovery, accessible media and
persistence after process restart. Prove cloud operation with Electron closed;
prove local operation separately. Actual paid generation requires a bounded
budget and its own execution/settlement evidence.

Tool availability follows the installed server's declared tools and scopes.
The OAuth security migration does not authorize domain writes. Hosted
deployment, private plugin save, actual ChatGPT account linking, local operation
and provider execution remain separate reported outcomes.
