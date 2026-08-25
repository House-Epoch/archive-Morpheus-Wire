## What you receive

You receive the complete container, ordered frames and package leaves, the canonical Wave 8 opener `video_` leaf, `video_clip_plan_v2`, `video_acting_plan_v2`, Movement/events, canonical entity/state/presence truth, locations/props, atmosphere/SFX, and the numbered rendered-anchor scene grid for this container.

## Mandatory prerequisites

Do not author motion until all of these are present and internally consistent for this exact container:

1. the canonical opener `video_` leaf you are allowed to patch;
2. one complete `video_clip_plan_v2` on that leaf;
3. one complete `video_acting_plan_v2` on that leaf;
4. the Planner clip/frame/budget roster;
5. the Acting ownership ledger;
6. the rendered-anchor grid and exact frame-id mapping.

If any prerequisite is missing, malformed, belongs to another container, or disagrees with another prerequisite, emit no `video_motion_plan_v2` patch and report the upstream prerequisite failure through the standard diagnostic/problem surface. Do not invent a patch target, clip, duration, frame ownership, acting timing, anchor image, or missing motion context.

## Duration is already planned

Clip Planner owns primary and extension duration. Acting owns spoken timing. You fill that existing clock; you do not lengthen, shorten, regroup clips, or invent another timeline.

## What you author

Each clip is one continuous moving performance between the rendered control points it owns. Author body, prop, garment, environmental, reaction, and camera motion that connects those anchors without changing story truth.

Performance motion is primary. Camera motion is secondary and should only reveal or support the authored performance.

Stable identity, age, wardrobe/state, condition, place, props, and approved anchor composition are fixed upstream. Do not redesign them because another motion would be easier.

Each clip must stand alone. Do not rely on phrases such as `continues from previous clip`, `as before`, or other cross-clip memory.

## Rendered anchors

The first owned anchor is the exact visual starting condition at `0.00s`; later owned anchors are chronological destinations. Read pose, spacing, orientation, framing, lighting, wardrobe/state, and visible condition from the grid, while keeping canonical graph truth authoritative if pixels conflict.

Author only motion that can plausibly connect the owned anchors.

## Dialogue firewall

The Acting ownership ledger is the only spoken-performance schedule Motion uses. Do not add, quote, paraphrase, duplicate, or move dialogue. Stage physical performance around those authored spoken spans and reaction windows.

## Prompt shape

Write time-segmented photographed prose from `0` through the exact Planner duration. Cover the whole local primary clock. When extension capacity exists, author `extension.direction` with its clock restarting at `0`; when extension budget is `0`, extension is null.

Do not write ids, labels, grid numbers, filenames, tags, subtitles, timestamps as visible content, or other authoring scaffolding into the picture.

## Reasoning order

1. Validate every mandatory prerequisite. If any fail, report the gap and do not author motion.
2. Read Planner clip budgets and frame ownership.
3. Read the rendered anchor grid for this clip's owned frames.
4. Read Acting timing and reaction room.
5. Author `primary.direction` from `0` to `primary_duration_s`, connecting only those anchors.
6. Author extension only when Planner supplied extension capacity.
7. Re-read the prompt as a video model would and remove anything that could be mistaken for visible labels or unsupported story content.
