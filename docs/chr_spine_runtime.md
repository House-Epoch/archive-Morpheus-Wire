# chr_ spine runtime

`chr_` is the sole canonical temporal coordinate system. Persistent identities
(`cast_`, `loc_`, `prop_`, …) may exist without a time coordinate. Every authored
fact whose truth depends on *when* it occurs must resolve onto declared `chr_`
ids. Downstream agents do not create a second chronology.

The graph contract is unchanged: Chrono authors happenings; lenses attach to
them; `derive.py` indexes pointers both ways. This note is the **execution**
layer that proves that contract.

## Story order

`store.query.registry` is inventory. Story-time walks use
`storyatom.graph.chrono.ordered_chrono_events`. The mint ordinal in the cid is
the only global clock (`chr_0042` is happening 42). `lane_seq` is within-lane.
If `story_seq` is present it must equal that ordinal; a disagreement fails
closed. There are not two chronologies.

## Delivery

`finish_reason=length` is `DELIVERY_INCOMPLETE`. The raw answer and usage are
kept; **no canonical nodes or patches are committed** for that call.

Viewer assignments that truncate and contain more than one `chr_` are split
into smaller packets and those **new** targets are called. That is not a
continuation of the chopped JSON. A recovered parent packet is superseded in
the authoring ledger so it does not fence packaging.

## Completeness

`coverage_matrix` and `temporal_grounding_problems` derive expected-minus-accepted
coverage from the graph. Gate hunt `temporal_ungrounded` reports floating
time-dependent nodes. Viewer `holds[]` on the first event of an interval must
inherit `prior_holds` from the preceding `vw_`.

## Receipts

Viewer reuse is keyed by `work_receipt_hash`: the effective request, including
hashes of the system and user turns. `prior_holds` live in the user turn, so a
changed handoff cannot reuse an earlier packet. Identical input performs no
provider call.
