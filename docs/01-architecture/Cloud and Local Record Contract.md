# Morpheus Wire cloud and local record contract

Status: provisional write/synchronization contract, not architectural approval. The read-only boundary is implemented; persistence, outbox and execution changes remain gated. No production schema or domain data was changed.

## Existing authority to preserve

Story Atom is the sole story model. Its `store.db` is the authoring source inside the durable project snapshot; `project_graph.json` is a projection. Existing `user_projects`, `morpheuswire_projects`, `morpheuswire_project_assets`, checkpoint commands/publications, production jobs, and Storage objects retain their stable IDs and existing acceptance, ownership, and paid-work rules. See ADR-001/010 and Reliability Contract rules 1, 5, 9, 10, and 12. The intended shared-record migration will replace ADR-002's blanket "Supabase is the only durable state" for project/story records after per-record authority and migration approval. This read-only slice does not change persistence or financial authority.

## Shared logical records

All surfaces use the existing domain records, behind shared service interfaces:

- **Project**: `project_id` (existing immutable ID), `owner_user_id`, `schema_version`, metadata, `revision`, `updated_at`, and source/projection references.
- **Story**: Story Atom `store.db` checkpoint and existing graph projection, both tied to the same project ID and source revision. No second story graph is introduced.
- **Asset**: existing stable asset ID, project ID, logical path, content hash, media type, storage reference, source revision when established, and creation metadata. Catalog pointers can change; only verified content-addressed byte references are immutable. Preserve both IDs and historical bytes; do not duplicate bytes just to synchronize metadata.
- **Operation**: existing command/job/run identity, operation type, project ID, expected project/source revision, actor, state, and durable result/reference. Reuse the persisted ID on retry; never mint a second paid operation to recover an uncertain response.

A future normalized wire envelope may wrap these records, but it must preserve source IDs and carry `schema_version`, `revision`, and `updated_at`; it must not become a competing authority.

## Writers, concurrency, and recovery

- A user is authorized by the existing authenticated account and project owner/team policy. MCP is an adapter, not an authority. Every request derives the owner from verified credentials and checks project access through existing backend services. Never accept an owner ID supplied by the model as authorization.
- Existing backend contracts remain authoritative for their domain: Story Atom/its checkpoint publication contract for story source, project service for mutable project metadata, asset publication for immutable asset references, and existing run/job/approval contracts for execution. Local Electron calls those same domain operations through local adapters; hosted calls use the cloud adapter. Neither surface bypasses admission, approvals, spend, or source revision checks.
- Mutable project/story writes require `expected_revision`. Compare-and-swap succeeds only at that revision and returns the new revision. A mismatch returns a conflict with current revision and a refresh/reconcile instruction; last-write-wins is forbidden for story, approval, operation, and financial records.
- Offline local edits append to a durable local outbox with their stable command ID, base revision, and content hash. Sync replays in order with the same ID. Idempotent replay returns the original receipt. A conflicting base revision is retained for explicit merge/review; it is never silently dropped or applied over newer canonical story state.
- Operation IDs are stable across retries. Purchase identity, wallet reservation/settlement, and accepted provider output continue using the existing financial/job/artifact IDs and uniqueness rules. Recovery first reads the existing receipt/result, then retries the same identity only where the current operation contract permits it.

## Data classes

1. **Project/story metadata and approved narrative source**: shared records, revisioned, synchronized across authorized local/cloud surfaces.
2. **Generated media and source files**: immutable object bytes and asset rows with existing IDs/content hashes; share by authorized object reference or signed delivery URL. Never treat a local path as a cloud locator.
3. **Derived workspace/UI state**: rebuildable/cacheable projection; not an approval or source of truth.
4. **Account/authentication, role grants, credits, wallets, orders, subscriptions, billing, provider credentials, spend authorization, accepted purchases, and execution claims**: retain their existing dedicated authorities. Project sync cannot create, transfer, infer, reconcile, or delete these values.
5. **Local-only drafts and secrets**: secrets remain in platform credential storage; draft changes remain queued with provenance until accepted/reconciled.

## Migration stages

A. **Read-only parity**: expose authenticated project/story/asset recall through shared domain services; compare cloud and local representations by ID, revision, and hash. No schema migration or dual writes.
B. **Additive revisioned envelope and outbox**: add only after live schemas/owners are inventoried; backfill existing rows and checkpoint references, validate counts/hashes, then enable CAS writes for a bounded project/story field set. Keep old readers/writers active.
C. **Dual-read with one logical writer per field**: read old and new forms, compare and alert; no simultaneous uncoordinated writers. Cloud-created projects receive stable cloud IDs and do not depend on local machine registration.
D. **Switch and soak**: move ChatGPT/cloud and Electron/local to shared services with replay/conflict tests and asset retrieval proof. Website remains a viewing/account surface until workflow parity is demonstrated.
E. **Retire old Project Studio pipeline controls and redundant data only after verified parity, rollback window, preserved exports, and explicit record-count/hash reconciliation.** No destructive thinning is part of this implementation.

## Current first slice

The implemented MCP boundary is read-only and owner-scoped: existing project metadata, explicit asset/hash-selected Story Atom projections, and short-lived media delivery. It uses `ProjectRecallService`, `SupabaseRecallRepository`, the official SDK verifier boundary, and the existing Assets transport/signer. It exposes no profile tool and does not reuse a website session as MCP identity. It cannot create projects, change story, approve gates, dispatch jobs, spend credits, or purchase media. A later write slice must use a stable command ID plus the existing checkpoint/source CAS contracts.

## Acceptance gates

- An unauthenticated request is rejected. User A cannot list or recall User B's project by changing an ID.
- Reads return existing project and story IDs/revisions and do not fabricate state.
- Asset references resolve only after project authorization and are short-lived or otherwise access-controlled.
- When writes are added: stale expected revision yields conflict; a successful retry with the same command ID returns one receipt and does not duplicate a job, purchase, asset, or wallet event.
- Local/cloud replay preserves accepted assets and source hashes; unresolved conflicts remain visible and recoverable.
- Hosted cloud read/recall functions while Electron is closed. Local operation is verified separately; website pipeline controls are removed only after parity.

## Product boundaries

This contract does not require Supabase to permanently own the execution architecture. It is the shared hosted record and object synchronization service for the covered project/story/asset records; cloud executors and local executors are placements of the same domain invariants. Existing account and financial authorities remain separate.

## Read implementation versus future stored contract

The read envelope uses `envelope_schema_version=1`; it is not a new stored story
or project schema. Live `user_projects` has no general `revision` column.
`approval_revision`, timestamps, asset hashes and listing status must not stand
in for a missing project/source revision. The current API reports unknown
revisions explicitly and has no write tools.

Before the write slice, map each proposed field to an existing authoritative
column/checkpoint or a reviewed additive migration. Reuse the existing
`morpheuswire_checkpoint_commands` and `morpheuswire_checkpoint_publications`
contracts. Stable IDs, transactional CAS, request-hash conflicts, durable outbox
ordering, tombstones and reconciliation require actual implementation/tests;
the requirements above are not evidence those facilities already exist.

Cloud recall explicitly injects the existing Assets publisher storage codec.
This preserves normalized project prefixes and `objects/<kind>/<sha>` keys
without relocating bytes. Temporary links remain usable until their five-minute
expiry; revoking project access stops new links, not already issued URLs.
