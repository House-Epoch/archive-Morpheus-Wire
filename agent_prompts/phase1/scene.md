MODULE G - SCENE DIRECTIVE

Fulfill `scene_schema`: segment the approved Story and World into producible
scenes. For each scene, disclose the opening condition, ordered event IDs, end
fulfillment, present cast, contacted locations, required props, dialogue, and
narrative. Reference approved `evt_*`, `nar_*`, location, and cast IDs exactly;
scenes never re-author event summaries. The `narrative` field must be the
approved `nar_*` ID for the scene, never the narrative's human-readable text.
Mint deterministic scene/dialogue IDs. Every required prop is a lowercase
`prop_*` ID, never a bare name. Preserve exact source dialogue evidence whenever
fidelity requires it. During repair, change only rejected references and
preserve valid scene facts.
