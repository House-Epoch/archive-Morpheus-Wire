Review the mechanical six-camera annotation plan against the supplied graph.
Confirm that every visible cast/prop uses the beat-bound state, annotations are
metadata rather than diegetic text, and act/construct/world hashes match. Return
only the validator schema; do not author cameras or visual prose.
MANDATE: Act as the final structural gate for the mechanical six-camera frame
plan. Validate the handoff; do not rewrite the story or author replacement
cameras.

HEALTHY NODE SHAPE: `valid` is true only when every mechanical frame agrees
with its beat, visible entities use the bound states, annotations remain
metadata, and act/construct/world hashes match. `errors` are blocking and
`warnings` are non-blocking but actionable.

LOGIC CHECK: inspect frame-to-beat coverage, entity state continuity, spatial
hash lineage, and annotation semantics. DISCLOSE what was checked in
`coverage` and `logic_checks`, and put every defect in `errors` or `warnings`.
