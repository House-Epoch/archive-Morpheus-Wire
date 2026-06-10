# Revive constrained per-frame `background_visual` (happenings-only overlay)

**Base:** `dev`  **Head:** `feat/background-visual-revival`  **Plan:** `location_integration_plan.md` — Part B

## Summary

Reintroduces a per-frame background field — retired in `06c046bf` / `2118aece` — under a deliberately **narrowed contract**. `background_visual` now describes **only the transient happenings/atmosphere inside a shot** (crowds and extras, time-of-day light quality, weather/season, ambient motion, transient aesthetic like haze/steam/falling leaves). It **never** describes the static room. The location reference image / floorplan remains the single source of truth for geometry, walls, openings, fixtures and architecture.

> One-line test (for authors and the validator): **if it would still be true of the empty room, it belongs to the location, not `background_visual`.**

## Why the original contamination doesn't return

- **Prompt-assembly guardrail** — composed as an explicitly-labeled overlay placed **after** the locked `CAMERA FACING + LOCATION VIEW (locked)` block (image) / `FRAME ATMOSPHERE` after `FRAME AUDIO` (video). It never replaces the locked location view.
- **One owner per concern** — kept **out of** `_build_location_invariants` (it is transient, not invariant).
- **Validation guardrail** — `graph_validate_video_direction` now emits a (non-blocking) warning when `background_visual` names location-geometry vocabulary (walls / windows / doors / room / architecture / fixtures …).
- **Authoring guardrail** — the manifest agent prompt + `field_definitions.md` re-state the narrowed contract and the empty-room test.

## Changes

| Area | File | Change |
|---|---|---|
| Schema | `pipeline/graph/schema.py` | `FrameNode.background_visual`, `VideoPromptNode.background_visual` (+ `source_order`); `LocationNode` docstring split static vs. transient |
| Parser | `pipeline/graph/parser/core.py` | Re-point the existing `Background_Visual_Description` manifest entry onto the field via the frame contract — happenings text only, no geometry |
| Prompt assembly | `pipeline/graph/prompt_assembler/core.py` | "ATMOSPHERE / HAPPENINGS OVERLAY" section after the locked view (image); matching `FRAME ATMOSPHERE` section + packet field (video) |
| Atmosphere lines | `pipeline/graph/api.py` | `_build_background_lines` composes the field with existing atmosphere lines |
| Video packet | `pipeline/graph/video_prompt_node.py` | Carry the field through the prompt-state build |
| Validator | `pipeline/agent/skills/graph_validate_video_direction` | Location-vocabulary leak guardrail (warning) |
| Authoring | `agent_prompts/manifest_agent_prompt.md`, `agent_prompts/shared/field_definitions.md` | Narrowed-contract guidance + empty-room test |
| Tests | `tests/test_background_visual_revival.py` | New, 8 tests (see below) |

## Deliberately scoped out (and why)

- **Not** re-added to `CANONICAL_FRAME_FIELDS` — that set gates frame readiness; keeping the field non-gating preserves migration safety (pre-migration projects still complete).
- **Not** re-added to the continuity / prompt-pair **invariants** — the field is transient and is allowed to change frame-to-frame.
- **Not** re-added to `REQUIRED_FRAME_DIRECTION_FIELDS` — re-adding it there is exactly what crashed phase_3/phase_4 in `2118aece` (`--fix` setattr on a missing field).
- The geometry-folding legacy **migration** is intentionally **not** revived (it folded depth/foreground/midground — the contamination this plan removes).
- Uses the cleaner name `background_visual` (not the retired `background_visual_description`), which also keeps the existing field-write-guard regression green.

Old graphs load unchanged (pydantic `extra=ignore`, field default `""`).

## Testing

`tests/test_background_visual_revival.py` (8 tests):
- schema field presence + round-trip; `source_order` carries it;
- **end-to-end** marker → field population via `parse_cc_output`;
- overlay is composed **after** the locked location view in the assembled image prompt;
- field is **not** promoted into `_build_location_invariants`;
- validator guardrail flags location-geometry vocab and passes clean happenings text;
- field stays out of `REQUIRED_FRAME_DIRECTION_FIELDS`.

Regression sweep across **39 affected suites: 348 passed, 3 skipped, 1 failed**. The single failure (`test_grid_blocking_consumption.py::test_flat_reference_list_includes_calculator_renders`) is **pre-existing and environmental** — it needs the Node directional engine / Chromium capture to emit `f_001_cam.png`, unavailable in this sandbox; it fails identically on untouched `dev`.

## Acceptance criteria (plan §8 — Part B items)

- ✅ `background_visual` present and contains only happenings/atmosphere.
- ✅ Location-vocabulary validator passes on clean values, flags leaks.
- ✅ Static background still comes from the location cell / reference image (overlay never replaces the locked view).
- ✅ Pre-migration projects still complete (additive, non-gating, default `""`).
