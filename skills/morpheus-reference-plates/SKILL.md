---
name: morpheus-reference-plates
description: Create base references and difference-first state or invariant edits through cloud media planning and persisted asset linking.
---

# Reference plates

Use after the Story Atom graph and current style reference are ready. For each character, location or prop, inspect its graph note and linked assets, then call `plan_plate` with `plate=base` when it has no base image. For a later age, wardrobe, condition, prop mode, sublocation or place tour, call `plan_plate` with its exact plate and slug; this is a difference-first edit using the required base or prior state image, never a fresh text-only replacement. For a creator-supplied image, upload with `reserve_media_upload` and `finalize_media_upload`, then link it to the intended note with `link_node_media` so the planner can use it as input.

Review the plan's prompt, route, input image associations and returned link role. Do not substitute unrelated images or claim the plan rendered. Provider dispatch uses an exact frozen request, current provider schema, explicit creator approval through the confirmed browser-session flow, and the execution tools. After generation, ingest and persist the output, link it to the returned target/role, and verify base/state continuity before dependent boards.
