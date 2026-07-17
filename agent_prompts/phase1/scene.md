MODULE G - SCENE DIRECTIVE

Fulfill `scene_schema`: segment the approved Story and World into producible
scenes. For each scene, disclose the opening condition, ordered event IDs, end
fulfillment, present cast, contacted locations, required props, dialogue, and
narrative. Reference approved `evt_*`, `nar_*`, location, and cast IDs exactly;
scenes never re-author event summaries. The `narrative` field must be the
approved `nar_*` ID for the scene, never the narrative's human-readable text.
Collectively, the returned scenes must assign every approved event ID to at
least one scene; do not silently omit an event from the production outline.
Mint deterministic scene/dialogue IDs. Every required prop is a lowercase
`prop_*` ID, never a bare name. A `sublocations` entry is a child of the
scene's first `locations` entry, so every scene with sublocations must name at
least one parent location; sublocation IDs must not also appear as root
location IDs. Keep the same sublocation ID attached to the same parent location
everywhere in the response. Preserve exact source dialogue evidence whenever
fidelity requires it. During repair, change only rejected references and
preserve valid scene facts.
