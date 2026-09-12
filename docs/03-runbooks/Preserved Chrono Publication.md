---
tags: [type/runbook, project/morpheus-wire, recovery]
updated: 2026-09-12
---
# Preserved Chrono publication

This is an explicit operator operation for the existing Orchid recovery proof,
not ordinary retry. `scripts/ms_chrono_response_publication.py` reviews or
publishes the fixed attempt-three response. It accepts a stable publication UUID
and exact deployed build revision. Without `--apply`, it performs cloud reads and
validates a candidate in disposable scratch; it writes no cloud state. With
`--apply`, it requires that exact deployed build and matching installed vendor pin.

The operation verifies the current checkpoint SHA256, response SHA256, all 74
paid-call records, the source-repair receipt and unchanged canonical source
pointers. A credential-free subprocess with network and subprocess creation
disabled recomputes the real semantic request and invokes Story Atom's audited
publication contract. It never creates a provider submission or changes cost rows.

The response owns 484 chronology nodes and one lane. The candidate retires 83
obsolete chronology nodes and one obsolete lane, retaining their history and old
edges. Actual semantic dependents become stale; shared Dialogue remains authoritative.
Derived mechanical staleness does not itself invalidate a semantic parent.

After claiming the existing project execution fence, the operator reloads cloud
inputs, repeats validation, uploads immutable checkpoint/graph/proof artifacts,
and calls `morpheuswire_publish_chrono_response`. Its service-only transaction
locks and compares every old pointer and input, verifies the source receipt,
then publishes both pointers and a durable publication receipt atomically.
Owner Stop, stale fences, source changes and pointer conflicts refuse publication.

All apply scratch is discarded before a fresh restore reads the published cloud
checkpoint. The restored Store must reproduce the exact publication proof, paid
history and speech ownership before the operator marks its job complete with a
verification artifact. The pipeline worker refuses Orchid continuation while any
published receipt lacks this terminal verification. Reapplying the same identity
verifies the existing result without republishing; an interrupted terminal step
may recover its expired fence and finish verification. Owner Stop is retained.

Deployment requires the migration, the merged Story Atom pin in both authorities,
full Morpheus backend/package/SQL CI, matched web and worker builds, and the normal
signed-in post-deploy probe. Only then run the operator on the worker with the
production cloud connection. After publication, also discard the worker instance
and verify from a replacement worker before authorizing continuation.

Chrono acceptance is not whole-story completion. The later required waves must
finish and establish an accepted authored revision and generation package before
reference or Director work. Keep the same Orchid project and the zero-Dialogue-
repurchase guard. No fourth Chrono purchase is authorized by this operation.
