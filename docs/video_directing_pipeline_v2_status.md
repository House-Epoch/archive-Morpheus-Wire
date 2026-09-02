# Video Directing Pipeline v2 — implementation status

This branch contains the executable layered Video v2 architecture described in PR #58.

## Authority boundary

Story Atom owns every semantic video decision: clip partition, frame ownership/roles, dialogue ownership/timing/delivery, canonical voices, entity/state appearances, Motion, continuation intent, and the final self-contained generation package.

**Layered Video agent output is treated as high-confidence authored truth.** Packaging mechanics may validate structure/invariants, dereference canonical graph facts explicitly named by agent IDs, serialize the resulting package, and fingerprint its exact bytes. They must never repair, coerce, renumber, regroup, substitute, infer, synthesize, or "improve" agent-authored decisions. A malformed or contradictory authored value becomes a finding and fails closed; it is not silently corrected.

The role prompts therefore show **example output shapes**, not schemas that code repairs responses toward. Every semantic value in those shapes is authored by the responsible agent.

Morpheus is not another directing layer. The only Morpheus data admitted back into this Story Atom stage is the read-only realization of frames Story Atom already authored. Those pixels never become canonical story truth.

## Implemented

- `clip_planner_agent` at Wave 9.
- `video_performance_agent` at Wave 10 (2026-09-01: replaced `video_acting_agent` at 10 and `video_motion_agent` at 11; it emits both `video_acting_plan_v2` and `video_motion_plan_v2` in one call, formats unchanged). Wave 11 stays in `WAVE_ORDER` and dispatches nobody so consumers passing `--waves 9 10 11` are unaffected.
- Hard predecessor preflight: Acting cannot call its model until a structurally valid Planner emit exists; Motion cannot call until valid Planner + Acting emits exist. Blocked calls spend zero tokens.
- Emit validation: each layer may patch only its exact v2 field, once, on the canonical opening `video_` leaf, with the correct format and container.
- Dedicated Morpheus rendered-frame context path, mechanically separate from intake/source images.
- Rendered pixels route only to the visual reasoning layers that need them:
  - Clip Planner receives current scene-frame renders to decide continuous clip spans and anchor roles.
  - Acting is graph/metadata-only and receives no rendered pixels.
  - Motion receives the same current renders after Planner, labeled by canonical frame ID/order and Planner-authored anchor role.
- Rendered-context manifest rows are matched by canonical `frame_id`; their attachment position never creates order. The model sees the Frame agent's explicit `delivery_order`, and missing/duplicate order blocks rather than falling back to cid or manifest position.
- Deterministic `storyatom.video_generation.v2` compiler is validation/dereference/serialization only; it does not repair agent output.
- Missing clip IDs/sequences are never synthesized, numeric strings are never coerced into authored durations, and speaker mismatches are reported without replacing the agent-authored `speaker_id`.
- Cross-layer joins validated: Acting and Motion may reference only Planner-emitted clip IDs; duplicate/missing Motion rows and invalid clip partitions fail closed.
- Exact-once dialogue ownership validation, canonical dialogue text dereferencing, primary/extension separation, timestamp budget checks.
- Packaging never assigns dialogue from Motion prose. Acting remains the dialogue ledger authority; exact canonical dialogue text repeated in Motion is rejected as duplicate provider input, while malformed cross-layer ids/timing are validated structurally.
- Clip-level entities preserve ordered per-anchor appearances, including cast age/state/condition state and prop mode at each owned frame.
- Speaking featured cast receive canonical Story Atom voice cards in the v2 package; missing/ambiguous cast voice baselines fail closed. Speaking extras are not silently promoted into featured cast merely to obtain a voice card.
- Clip Planner authors exhaustive frame ownership separately from the ordered image-reference plan. The first owned frame is always the semantic `opening_anchor`, and packaging carries its complete authored frame/image-package details as `opening_anchor_context` even when no image reference is selected. `references.required[]` and `references.optional[]` contain only deliberately selected conditioning images in exact authored order; either may be empty. Packaging adds no rank/priority/default.
- Self-contained v2 packages include every execution fact Morpheus needs, so v2 requires no graph overlay/recovery.
- Mixed handoff support remains for legacy containers, but presence of any v2 field on any picture leaf makes v2 authoritative. Malformed/non-opener/partial v2 intent suppresses legacy rows and emits blockers rather than silently downgrading.
- Regressions cover layer routing, zero-token predecessor blocking, pixel routing, canonical frame matching, no-repair serialization, exact dialogue ownership, cross-layer clip IDs, voice packaging, and Motion dialogue leakage.

## Validation note

GitHub's draft PR configuration currently skips the automated CodeRabbit review body unless manually triggered. Hosted repository CI is not currently the authoritative signal for this branch; the v2 contract tests committed here are intended to run with the repository suite when its runner is available. The repository also contains a pre-existing `canon.py` vs machine-roster mismatch for already-existing Wave 2.2 / Wave 3.4 ownership metadata; this Video PR does not redefine those unrelated namespaces.
