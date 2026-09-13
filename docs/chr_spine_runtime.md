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

Semantic calls do not split, continue, or buy automatic replacement responses.
Optional audience context cannot affect authoring completeness.

## Completeness

`coverage_matrix` and `temporal_grounding_problems` derive expected-minus-accepted
coverage from the graph. Gate hunt `temporal_ungrounded` reports floating
time-dependent nodes. Retired audience records are ignored by this validation.

## Receipts

`work_receipt_hash` binds canonical system and user turns. Optional audience
context is excluded from this identity. Accepted artifacts are fingerprinted
only after validated Store commits. Each semantic wave freezes accepted inputs
before any sibling dispatch, so the next wave reads accepted canonical state.
