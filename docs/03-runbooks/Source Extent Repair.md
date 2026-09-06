---
tags: [type/runbook, project/morpheus-wire, story-atom, recovery]
updated: 2026-09-05
---

# Exact source-coordinate repair

`scripts/ms_source_extent_repair.py` is a bounded operator for the two approved Brass Key dialogue extents. It does not generate text or media. Story Atom proposes the corrections from unique verbatim source matches and applies them through its existing owner edit/lock/audit API. Morpheus checks the existing project owner, claims the normal worker fence using an isolated operator origin, and atomically publishes the new checkpoint and primary graph through migration `20260905185000_ms_source_repair_checkpoint.sql`.

The authorized changes are shared-scope `dlg_0001.extent` from `[413,413]` to `[13,13]` and `dlg_0002.extent` from `[415,416]` to `[15,16]`. Dialogue wording, speakers, identities, authored fields, versions, edges and stale flags must otherwise remain unchanged. Each extent receives the original SDK's reversible edit and field-lock audit. Any affected dependency or package fingerprint change stops publication and requires the original owner to assess rebuilding.

The exact input pins are in `pipeline/storyatom/source_repair.py`: original Store SHA `a5554c4a0a7ca1c495e98fa5086309650c1affb9ce8ece000ce2c7ff4bc19aec`, raw primary graph SHA `85023ce1738603859816942c3ffb70a574992d4a04f8a66cb606c1c9bdac6cd6`, original text SHA `a4d6f71b5eb47a1344f40f81a1535be407b419c9dc79df47515c6e4e859ca5d2`, and authoritative Store projection digest `1c261e7be5c402ec72b9651a7743937bafa65d5fe889d0fa4e4b954d20b9bf40`. Any changed pin requires a new reviewed proposal; the operator does not silently update these constants.

## Run and resume

Install the reviewed migration and use the normal project-specific service environment. Read only one labeled production environment block. The operator has a fixed project and owner; do not substitute another project into this repair.

```powershell
python scripts/ms_source_extent_repair.py --repair-id <stable-repair-uuid>
python scripts/ms_source_extent_repair.py --repair-id <same-repair-uuid> --apply
```

The first command is read-only. The second is the explicitly approved two-coordinate correction. Reuse the same UUID after an uncertain result. Existing immutable receipts cause the operator to rehydrate and verify the published Store and exact four audit rows, never to apply again. With `--apply`, an expired observed worker claim is recovered through `morpheuswire_recover_source_repair_claim`, then claimed with a new token/version before terminal reconciliation. That narrow wrapper locks and checks the current owner Stop and exact expired fence before invoking the existing `recover_morpheuswire_stale_pipeline_claim` operation in the same transaction. A live previous lease, a user Stop, a different owner, or another active project job blocks takeover.

The command returns `verified` only after deleting the applied scratch, hydrating the current source from Storage into a fresh directory, and checking it through the pinned SDK. `verified_existing` reports the same byte and semantic checks for an earlier publication. A read-only recovery reports `terminal_reconciliation_required` if the original job still needs the explicit apply/resume command to reconcile its terminal state. A failed claim parks only its own unclaimed queue row. There is no recovery from leftover local files.

## Atomic publication and evidence

All writes before publication are immutable Storage objects with checksum-verified asset records. Before opening the SDK, preserve the original downloaded Store and graph bytes: opening a legacy Store can upgrade its SQLite schema. The durable proof contains the exact proposal, before/after checkpoints and graph references, source files/grid reference, dependency impact, four owner audit rows and before/after package fingerprints.

The publish RPC checks the owner, running noncancelled job, approved proposal binding, live fence token/version, and absence of other active project jobs. It locks and compares the original manifest, grid, raw source and status pointers as well as the Store and primary graph pointers. It verifies replacement artifact identities, hashes, sizes, roles and MIME types. Only the two existing `store.db` and `graph/project_graph.json` pointers change, together with one durable receipt in a single transaction. A stale fence or any pointer conflict changes neither pointer. Other files and the existing reference-plate ledger are unchanged.

The old primary graph is a serialized projection that already contains replacement characters in derived frame/media text and older derived-node versions. The proposal uses the exact authoritative Store projection, and the official SDK regenerates the primary graph after the two edits. `projection_before` records the pre-existing graph/Store differences separately from the authoritative edit audit. This is not permission to rewrite those authored fields. The existing scope-specific graph export remains historical; this operator updates only the Store and primary projection consumed by the production source importer. A consumer requiring a scope-specific export must regenerate it through its owning export operation.

The package fingerprint is unchanged for these metadata corrections; the new checkpoint/graph hashes and repair receipt identify the correction. Do not invent a changed authoring revision or treat the old fingerprint as proof that source extents are unchanged.

## Validation

- 24 focused operator tests exercise real pinned Story Atom proposal/apply/inspection with a memory Storage/queue boundary, strict source/audit guards, Windows long paths, claim failure, user Stop, and recovery before/after publication.
- Nine existing cloud-artifact tests cover immutable indexing, exact bytes and ownership. These unit boundaries are not live-cloud persistence proof.
- Seven PostgreSQL/PGlite tests execute the actual additive migration and existing recovery RPC, including both-pointer atomicity, stale/expired fences, raw-source conflicts, owner/path restrictions, replay and an owner Stop arriving before recovery.
- A read-only production download followed by a disposable-copy rehearsal used the full 115-node Brass Key Store. The service client was closed before apply; subsequent Storage/queue writes were memory-only. The real SDK produced exactly four edit/lock rows, no affected dependencies, no stale nodes and the same package fingerprint. The proof is recorded in central logs as `20260905_source-extent-repair-rehearsal.json`.

Live cloud mutation and discard/rehydrate verification must still be recorded by the approved operator run; the rehearsal does not claim that deployment or generated-video quality has passed.
