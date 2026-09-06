---
tags: [type/runbook, area/media, project/morpheus-wire]
updated: 2026-09-06
---
# MS executor image-context resource amendment

The approved Brass Key coverage expands to 13 catalog images in its last frame.
Its previous accepted frame, generated output and possible rejected take need
three further slots. A local executor ceiling of 14 would stop that observer.
The complete plan must fit before any frame lane starts; see
[[MS Coverage Observer Capacity]]. Do not silently drop authored references.

[xAI image-understanding documentation](https://docs.x.ai/developers/model-capabilities/images/understanding)
currently specifies no image-count limit. This is distinct from the image
renderer, which retains its own 14-input bound, and the Gemini audiovisual
wrapper, which retains its own ten-image bound. The resource amendment allows
an explicitly reviewed increase of only `limits.images.max_images`, through
32, on an idle run before any frame/clip lane or media/director/observer attempt.
It does not assert provider output quality or establish a new renderer profile.

## Unchanged authority

`ExecutorResourceAmendment` and migration `20260907030000` require identical
models, adapters, image transport, capabilities, tariffs, token limits, image
byte/pixel limits, total byte limit and all other protocol fields. Evidence
references retain their full original prefix and append one dated review.
The original expiry remains unchanged. The run keeps its exact story, catalog,
look, coverage, consent, review policy, prerequisites and financial plan.

The SQL records the complete prior budget and both context references in an
append-only history row. It changes only the context's executor reference and
increments the run version once. Existing paid request/input manifests, usage,
wallet entries, receipts and unresolved holds are untouched. Old configurations
remain available for exact recovery. This narrow operation is not an evidence
renewal or a way to change prices or financial authorization.

## Prepare and apply

Use the production service environment as described in [[MS Executor Renewal]].
The user must have authorized the resource change. All artifacts below are
immutable Supabase Storage manifests, never developer-machine authority.

1. Read the exact owned run and its pinned cloud executor. Verify that the run
   has no active project job/fence and no frame/clip lane or media attempt.
2. Copy the configuration; change only `revision`, `recorded_at` and the
   proposed image count. Keep the original expiry. Build a
   `ms.executor_resource_review/v1` with old revision/config SHA, new revision,
   old/new counts, `protocol_sha256=digest(resource_body(old))`, the exact xAI
   documentation URL, `provider_image_count_limit=null`, explicit
   `operator_authorized=true`, a concrete reason and the new recorded time.
   Persist that review and append its exact reference to the original evidence.
3. Call `validate_resource_change(old, candidate, review, review_reference)`.
   Persist and reread canonical candidate bytes, then insert a new active
   registry row with its exact SHA as described in [[MS Executor Renewal]].
   Never rewrite an existing registry record.
4. Call `ExecutorResourceAmendment(client).prepare(project_id=..., user_id=...,
   run_id=..., expected_version=..., amendment_id=..., new_revision=...,
   review_reference=...)`. This writes cloud configuration/context/proposal
   artifacts only. It does not select a service revision, queue work, reserve
   money or change the run. Review the returned exact proposal and references.
5. Apply migrations `20260907030000` and `20260907031000` before deploying
   callers or applying a resource proposal. Verify that the history table grants
   `service_role` only `SELECT, INSERT`: hosted default privileges otherwise
   retain `UPDATE`, `DELETE` and `TRUNCATE` despite the original narrow grant.
   The additive `031000` correction explicitly revokes inherited privileges.
   Then call
   `.apply(project_id=..., user_id=..., proposal_reference=...)` using the exact
   stored proposal. A fresh operator can rehydrate that reference without local
   files. The RPC verifies cloud metadata and canonical body hashes, registry
   identity, owner, context/version CAS, unchanged protocol and idle pre-media
   boundary. Replaying that same proposal returns its original result.
6. Select the same new registry revision on both production services. Complete
   [[Deploy]] including signed-in native Studio proof. Reread run, budget,
   attempt/input manifests, usage and wallet records; only the expected run
   context/version and additive review/history/configuration records may differ.
   Verify the complete coverage fits the newly pinned ceiling before approval.

The RPC takes short `SHARE NOWAIT` locks on queue and fence relations before
budget/run row locks. Concurrent queue admission or claim makes it fail rather
than wait in an inverted lock order. On lock contention, leave the proposal
pending and retry that same identity only after work is idle. An active job,
live fence, new media lane or changed version requires a fresh review of state;
never remove those guards to force an amendment.

## Verification scope

The focused Python checks cover protocol boundaries and proposal persistence
followed by a fresh operator (using test doubles). The PostgreSQL-engine suite
executes the actual additive SQL, including owner/CAS, exact replay, active
work/lane rejection, full budget/attempt preservation and history permissions.
The history tests reproduce hosted `GRANT ALL` defaults, then verify the
correction permits insertion/read and rejects update, deletion and truncation.
The production correction passed 62 composed PostgreSQL checks and a hosted
DDL rollback with all 12 business-state digests unchanged
(`20260906-executor-history-acl-hosted-rollback.json` in central logs). Its
subsequent single-file CLI apply verified the migration ledger, comprehensive
ACLs, unchanged business facts and an up-to-date migration dry run
(`20260906-executor-history-acl-production-apply.json`).
Hosted rollback admission/lock proof and actual cloud request restoration are
separate operational evidence. None of these checks replaces paid frame/clip
quality review or the required cloud rehydration proof after a worker restart.
