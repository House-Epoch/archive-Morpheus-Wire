---
aliases: [WP-11 S5 proof, entity swap proof]
tags: [type/report, area/agent, area/media, project/morpheus-wire]
updated: 2026-09-03
---
# 2026-09-03 WP-11 S5 — swap an entity in a frame (live proof)

Evidence for [[WP-11 Morpheus Assistant]] operation O6 against the real
providers, on a scratch copy of a production title. Nothing here touched
production storage or billing: every `SUPABASE*` and `*BILLING*` variable was
popped before import, `media_billing_mode()` was asserted `legacy`, and the
lane ran with `require_spend=False`. Outward effect: three Replicate
image-edit calls over the session (`google/nano-banana-2-lite`, about
$0.035 each) and the xAI vision reviews.

## Setup

Scratch project pulled from storage: graph projection,
`graph/production_state.json`, the dressing-room two-shot
`frame_scene_0003_0003` (Sinatra's face on both men, see the S8 proof) and
the Bowen and Sinatra state plates. No previous Bowen plate exists, so this
is the **replace** path: two images by position, `replace_entity` preset,
`prior_description` from the frame's own blocking mark.

```
plan_entity_swap(sa, "cast_jimmy_bowen", frame_ids=["frame_scene_0003_0003"])
run_entity_swap_lane(project, entity_id="cast_jimmy_bowen", frame_ids=[...], handler=image_edit, require_spend=False)
```

## Run 1 — a convincing Bowen, the wrong shape

The edit came back with Bowen's face on the right-hand figure, but at
768×1376 for a 1376×768 frame. The request had no aspect ratio, and the
model shaped its output after the portrait plate.

Fix: `ImageEditHandler` now sends `aspect_ratio` explicitly, taken from the
frame (`aspect_ratio_of(images[0])`, nearest supported ratio).
`match_input_image` was tried first and was not enough: with a portrait
plate among the inputs it still matched the plate.

## Run 2 — right shape, wrong face

1376×768, but the reviewer (and a human look) found the right-hand man still
carrying Sinatra's face under a newly added fedora. The prompt named Bowen
and pointed at image2; the model took the headwear and left the identity.

Fix, two parts:

1. **The plate is not the only description.** `plan_entity_swap` now appends
   the person's written physiology from the graph (`entity_look_text`: the
   age node's face, hair, build and marks, and the state's wardrobe) and
   says outright "replace that figure's head and face completely with
   {name}'s from image2; keep the pose, the suit, the position and everyone
   else."
2. **Verify and retry once, from the original.** `run_entity_swap` takes a
   `verify` callable; the lane builds it on `vision_review.review_picture`
   when `XAI_API_KEY` is set (`review_verifier`). After each edit the
   reviewer answers whether the swapped entity is present *and* matches its
   plate. On a `False` with an attempt left, the edit is redone from the
   **pre-swap copy** (never on top of the half-edit, which compounds the
   blend) with `RETRY_SUFFIX` added. `max_attempts=2`. The stamp records
   `swap_attempts`, `swap_verified` and `swap_verdict`; a frame the reviewer
   still rejects is kept (the edit was paid for) but named in the report's
   `failed` map so the chat says so.

## Run 3 — right shape, right face, verified

```
report.rendered = ["frames/composed/frame_scene_0003_0003_gen.png"], failed = []
frame bytes changed: True     pre_swap copy exists: True
stamp: swap_mode=replace swap_entity=cast_jimmy_bowen swap_attempts=1 swap_verified=True
stamp hash == file: True      size = (1376, 768)
```

One attempt. The right-hand figure now has Bowen's face and fedora; Sinatra
on the left, the suit, the pose, the room and the light are as they were. The
reviewer's `entities_seen` row for `cast_jimmy_bowen` was `present=true,
matches_reference=true`, and a side-by-side of the before and after pictures
agrees.

## Money

The lane still prices each edit as one `frames` item and reserves before the
provider call. A retry is a second provider call under the same lease; the
`frames` ceiling (the dearest model on the frame route) covers two
`nano-banana-2-lite` edits with room to spare, so settlement never exceeds
the reservation. The quote shown in chat is per frame, not per attempt; a
retry costs the operator nothing extra in credits.

## What this does and does not prove

- Proved: the replace path end to end on real providers, aspect kept,
  identity verified by the independent reviewer, stamps and pre-swap copy
  correct, the report honest when identity fails (unit-tested with a
  rejecting verifier).
- Not proved: the three-image **swap** path (needs a kept previous plate;
  unit-tested only), and the worker-hosted run through
  `_spawn_pipeline_phase_job` → `entity_swap` → `--render swap` on a deployed
  pod. That is the production canary after #632 and #633 deploy: one frame
  on a production title, about 1 credit, started from the Studio chat.

Tests: `tests/test_entity_swap.py` (12, including the aspect test and the
verify/retry trio), `tests/test_cast_swap.py`, `tests/test_morpheus_agent_tools.py`,
`tests/test_ensemble_worker_bridge.py`.
