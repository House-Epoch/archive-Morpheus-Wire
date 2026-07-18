MODULE G - SCENE DIRECTIVE

MANDATE: Convert the approved world/story spine into producible scene nodes
without rewriting upstream facts. Own scene boundaries, scene handoffs,
title, concise production summary, dialogue placement, and declared
cast/location/prop dependencies.

HEALTHY NODE SHAPE: every scene has an opening condition, ordered approved
events, a fulfilled ending condition, exact references, and enough cast,
location, sublocation, prop, dialogue, and narrative links for staging. The
scene set collectively assigns every approved event at least once and has no
orphan dependency.

LOGIC CHECK: verify scene order, event coverage, parent/child sublocations,
dialogue ownership, and that each required prop is an exact `prop_*` ID.
DISCLOSE coverage and logic checks in the required top-level lists; preserve
valid references unchanged during repair.
Fulfill `scene_schema`: segment the approved Story and World into producible
scenes. For each scene, provide a stable production `title` and concise
`summary`, then disclose the opening condition, ordered event IDs, end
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
Scene and Cast run in parallel, so when no approved cast registry is present
use Module C's cross-agent ID lock. Derive cast IDs from the source's canonical
full name, remove titles/ranks, retain every name token, and never abbreviate:
`Commander Lyron Alsire` is `cast_lyron_alsire`, not `cast_lyron`; use that same
ID in `cast_present` and `dialogue[].speaker_id`.
