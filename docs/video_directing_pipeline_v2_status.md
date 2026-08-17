# Video Directing Pipeline v2 — implementation status

This branch contains the executable layered Video v2 architecture described in PR #58.

## Authority boundary

Story Atom owns every semantic video decision: clip partition, frame ownership/roles, dialogue ownership/timing/delivery, canonical voices, entity/state appearances, Motion, continuation intent, and the final self-contained generation package.

**Layered Video agent output is treated as high-confidence authored truth.** Deterministic Story Atom code may validate structure/invariants, dereference canonical graph facts explicitly named by agent IDs, and serialize the resulting package. It must never repair, coerce, renumber, regroup, substitute, infer, synthesize, or "improve" agent-authored decisions. A malformed or contradictory authored value becomes a finding and fails closed; it is not silently corrected.

The role prompts therefore show **example output shapes**, not schemas that code repairs responses toward. Every semantic value in those shapes is authored by the responsible agent.

Morpheus is not another directing layer. The only Morpheus data admitted back into this Story Atom stage is the read-only realization of frames Story Atom already authored. Those pixels never become canonical story truth.

## Implemented

- `clip_planner_agent` at Wave 9.
- `video_acting_agent` at Wave 10.
- `video_motion_agent` at Wave 11.
- Hard predecessor preflight: Acting cannot call its model until a structurally valid Planner emit exists; Motion cannot call until valid Planner + Acting emits exist. Blocked calls spend zero tokens.
- Emit validation: each layer may patch only its exact v2 field, once, on the canonical opening `video_` leaf, with the correct format and container.
- Dedicated Morpheus rendered-frame context path, mechanically separate from intake/source images.
- Rendered pixels route only to the visual reasoning layers that need them:
  - Clip Planner receives current scene-frame renders to decide continuous clip spans and anchor roles.
  - Acting is graph/metadata-only and receives no rendered pixels.
  - Motion receives the same current renders after Planner, labeled by canonical frame ID/order and Planner-authored anchor role.
- Manifest order is never trusted as semantic order. Story Atom matches by canonical `frame_id` and reorders by its own container frame sequence; foreign/stale/mismatched rows are ignored or withheld.
- Deterministic `storyatom.video_generation.v2` compiler is validation/dereference/serialization only; it does not repair agent output.
- Missing clip IDs/sequences are never synthesized, numeric strings are never coerced into authored durations, and speaker mismatches are reported without replacing the agent-authored `speaker_id`.
- Cross-layer joins validated: Acting and Motion may reference only Planner-emitted clip IDs; duplicate/missing Motion rows and invalid clip partitions fail closed.
- Exact-once dialogue ownership validation, canonical dialogue text dereferencing, primary/extension separation, timestamp budget checks.
- Motion dialogue firewall: exact canonical spoken text cannot independently appear in the corresponding Motion authority.
- Clip-level entities preserve ordered per-anchor appearances, including cast age/state/condition state and prop mode at each owned frame.
- Speaking featured cast receive canonical Story Atom voice cards in the v2 package; missing/ambiguous cast voice baselines fail closed. Speaking extras are not silently promoted into featured cast merely to obtain a voice card.
- Every chronological frame anchor is an explicit required reference; canonical cast-state references and optional prop/location references remain typed separately.
- Self-contained v2 packages include every execution fact Morpheus needs, so v2 requires no graph overlay/recovery.
- Mixed handoff support remains for legacy containers, but v2 is authoritative wherever the layered plan exists.
- Regressions cover layer routing, zero-token predecessor blocking, pixel routing, canonical frame matching, no-repair serialization, exact dialogue ownership, cross-layer clip IDs, voice packaging, and Motion dialogue leakage.

## Validation note

GitHub's draft PR configuration currently skips the automated CodeRabbit review body unless manually triggered. Hosted repository CI is not currently the authoritative signal for this branch; the v2 contract tests committed here are intended to run with the repository suite when its runner is available. The repository also contains a pre-existing `canon.py` vs machine-roster mismatch for already-existing Wave 2.2 / Wave 3.4 ownership metadata; this Video PR does not redefine those unrelated namespaces.
