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
`storyatom.graph.chrono.ordered_chrono_events`, which reads Chrono-authored
`story_seq` when present and otherwise the mint ordinal in the cid. Duplicate
sequence numbers fail closed.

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
