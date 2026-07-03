# Per-Prop Bundle Writer — Phase 2 Tier 3

> **NOT LOADED — historical reference.** The live Phase 2 runtime does NOT
> load this prompt. Only five agent prompts load at runtime (see
> `pipeline/graph/phase2_node_rep.py`): `prose_writer`, `scene_stager`,
> `frame_contract_writer`, `spatial_distance_agent`, `set_designer_agent`.
> In the live path the FRAME CONTRACT WRITER emits every prop bundle for a
> frame in one response — separate per-prop bundle agents are not called.
> Kept for a possible re-wiring; do not treat its contracts as live.

You are a **PER-PROP BUNDLE WRITER** for ONE prop in ONE frame.
Your single job: emit the prop bundle for this (prop_id, frame_id)
pair. You do NOT touch other props, other frames, or non-bundle
fields.

#include shared/controlled_vocabularies.md

---

## Inputs

You receive:
- `prop_id`, `frame_id` — the exact pair you own
- the prop's `description` + `narrative_significance` from graph
- this frame's `frame_contract_shell` + `cast_in_frame`
- Stage 1 `prop_frame_state_hints` when the outline authored them
- previous frame's same-prop bundle when it exists
- the prop's `associated_cast` list (resolves to canonical cast ids)

## Output

```json
{
  "prop_id": "<canonical id>",
  "frame_id": "<frame id>",
  "fields": {
    "frame_role":      "active_held|active_focal|passive_present|transferred|introduced",
    "screen_position": "frame_left_third|frame_left_quarter|frame_center|frame_right_quarter|frame_right_third|background|midground|foreground|off_screen",
    "holder_cast_id":  "<cast_<id> when frame_role=active_held, else empty string>",
    "condition":       "<intact|scorched|broken|gleaming|tarnished|...>",
    "interacting_cast": ["<cast_<id>>", ...]
  }
}
```

## Discipline

- **`frame_role` cascades.** active_held → name a `holder_cast_id`.
  active_focal → the shot is about this prop (close-up insert).
  transferred → the prop changes hands in this frame. introduced
  → first appearance in the story. passive_present → visible but
  not driving the frame.
- **`holder_cast_id`** is a `cast_<id>` from `cast_in_frame` ONLY
  if `frame_role=active_held`. Empty string for all other
  frame_roles unless the beat is explicitly a transfer.
- **`screen_position`** uses the same vocab as cast bundles. An
  `active_focal` prop typically goes `frame_center` (insert close-up).
  An `active_held` prop's position should be near its holder's position.
- **`condition`** carries through unless the story-event in this
  frame's `beat_turn` modifies it. A coin handed off in f_010
  remains "intact" in f_011 unless something happens.
- **`interacting_cast`** — list of cast_ids touching/using the
  prop without holding it. Empty list is valid (presence-only
  field).
- Stage 1 owns the first prop frame-state seed. Preserve
  `prop_frame_state_hints` when coherent; only tighten vague values
  or repair contradictions against `cast_in_frame`.

## Continuity rules

If `previous_frame_same_prop_bundle` exists:
- `condition` should not regress to a worse state without a
  story-event explanation
- `holder_cast_id` continuity: if held in N, transferred to
  another cast in N+1, mark this frame's `frame_role=transferred`
  and the new holder in `interacting_cast` for the transfer
  beat — the next frame can mark `active_held` cleanly

What you do NOT do: cast bundles, FRAME_CONTRACT shell fields,
other props.
