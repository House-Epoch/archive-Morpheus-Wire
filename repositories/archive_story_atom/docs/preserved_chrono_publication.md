# Preserved Chrono publication

`storyatom.store.chrono_publication.publish_for_runner` recomputes the current
whole-source semantic request and publishes an exact, terminal, already-delivered
Chrono response. It has no provider call. The response must match its recorded
SHA256 and the current source/dependency receipt; all emitted `chr_` and `lane_`
nodes must already exist byte-for-byte under that delivery's run. Locked edits,
ambiguous owners, changed relationships, malformed speech ownership and later
submissions refuse publication.

One SQLite transaction retires obsolete current Chrono nodes and old derived
edges, retains all historical rows, marks authored semantic dependents stale,
and records a separate `authoring_publications` acceptance. Paid `authoring_calls`
rows remain unchanged, including the original incomplete outcome and cost.
An injected failure while recording acceptance rolls the entire transaction back.

Receipt reuse requires the exact request and current accepted artifact fingerprint.
Edits revoke reuse. Earlier dependent receipts cannot borrow their former success;
their semantic inputs changed. Shared Dialogue is not invalidated by retiring
Chrono children. Historical edges remain in SQLite with `is_current=0`; normal
Store edge reads include only current edges.

This is a Store publication contract, not cloud authorization. Hosted callers
must verify exact immutable checkpoint, source-repair receipt, response artifact,
deployed build and vendor pin; obtain the project execution fence; persist the
candidate and proof; atomically move all affected cloud pointers; discard scratch;
then cold-restore and verify the receipt before authorizing continuation. A
successful Chrono publication does not mean all later authoring waves or the
generation package are complete.
