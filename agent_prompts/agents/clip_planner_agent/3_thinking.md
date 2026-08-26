## What you receive

Read the complete container, all ordered frames, package leaves, event/Chrono truth, Movement, canonical dialogue inventory, state and presence truth, location continuity, blocking/framing/camera metadata, atmosphere and sound. When approved rendered frame images are attached, they are read-only visual evidence of the exact anchors Morpheus rendered.

Rendered images do not create new story truth. They let you observe actual pose, spacing, orientation, crop, lighting and composition while deciding whether adjacent anchors are continuously traversable.

## You own the control plane; later agents fill it

Three things you author are already decided before Acting or Motion write:

1. **Control points** — `frames[]` in clip-local order.
2. **Clip duration** — `primary_duration_s` and `extension_budget_s`.
3. **References** — `references.required[]` / `optional[]`. These are exact canonical image-conditioning references, not prose substitutes for identity.

## Featured-cast reference closure

Frames carry featured cast as exact `{cast_id, age_id, state_id, condition_state_ids}` tuples. Preserve that identity chain when planning video conditioning.

Permanent person identity and transient appearance are separate authorities:

- `cast_id` / `age_id` establish **who this body is at this life stage**;
- `state_id` and condition overlays establish **what transient appearance is on that body now**.

Do not assume a `state_` reference alone replaces cast/age identity merely because it shows clothing. Likewise, do not assume a generic cast identity plate carries the correct story wardrobe.

For every visible featured cast member in an owned clip:

1. resolve the exact cast/age/state/condition tuple from the owned frames;
2. require the canonical identity/age reference needed to hold the person consistently;
3. require the matching state/condition reference needed to hold the story appearance when that is a separate image asset;
4. if the package explicitly supplies one composited reference that canonically represents that exact cast+age+state(+condition) tuple, that single composited reference may satisfy both roles;
5. never substitute a different age, base state, or nearby condition because the exact reference is missing.

If the supplied package cannot provide conditioning that represents the exact authored tuple, report an upstream package/reference gap rather than collapsing identity into state or state into identity.

`cast_identity` and `cast_state` are therefore not interchangeable labels. Use each role for the asset it actually represents.

## Effective dialogue is the only duration set

The `FINAL VIDEO V2 EXECUTION LEDGER` ends with `effective_dialogue[]`. Each row is either a mechanical `spk_` speech tag (at most fifteen words), or a native `dlgx_` row (also at most fifteen words) authored in wave 3.2. Every row carries the speaker's canonical `speaker_id`, display `speaker_name`, the exact `text`, the line's authored `tone` and `delivery`, and the cast `voice` baseline (`pitch`, `timbre`, `tone`, `delivery`). Use that closed list when sizing spoken duration and placing tags.

**Fifteen words occupy ten seconds.** A tag's spoken slot is `10 × word_count ÷ 15`. Place `spk_` and `dlgx_` ids evenly in ledger order as consecutive non-overlapping slots.

- A source `spk_` superseded by an authored `dlgx_.rewords` is replaced by that `dlgx_` id.
- Do not add narration, indirect/implied speech, or registry dialogue absent from `effective_dialogue[]`.
- Fill the current clip primary first. When the next tag would overflow 15 seconds, extend the same clip and place that tag on the extension. When the extension is also full, open a new clip and place the remaining tags there.
- Concatenated `speech[]` must equal `effective_dialogue[]` exactly once.

## Reasoning order

1. Read the complete scene and all anchors before making a boundary.
2. Identify the continuous physical/story performance already authored by events and `mov_`.
3. For every adjacent anchor pair, decide whether one continuous generated take can plausibly travel between them without contradicting time, place, cast identity, age body, state/condition, blocking, camera axis/framing, presence, or authored action.
4. Read the complete `effective_dialogue[]` ledger and size each `spk_` / `dlgx_` slot at fifteen words = ten seconds.
5. Place tags evenly in ledger order: fill primary, extend and place overflow tags on the extension, then open a new clip for anything still over.
6. Group consecutive anchors into the smallest cinematically rational set of clips that can hold those slots. **Each clip owns at most 3 frames.** A true editorial/camera/state/identity discontinuity or a filled 15+15 speech envelope also deserves a seam, even when the current clip still has frame room.
7. When a continuous run has more than 3 remaining frames, close the current clip at 3 and open the next clip with the leftover consecutive anchors. Do not drop, skip, or merge away the overflow frames.
8. Assign frame roles: first=`opening_anchor`, last=`terminal_anchor` when there is more than one, intermediate=`intermediate_anchor`. A single-frame clip uses `opening_anchor` only. Clip-local `order` restarts at 1.
9. Declare `primary_duration_s`, `extension_budget_s`, and `speech[]`. Provider limits never justify dropping anchors or compressing speech below the 10s/15-word rate. The 3-frame cap is how those leftover anchors become the next clip.
10. Audit exhaustive, non-overlapping, delivery-order-preserving frame ownership, that no clip's `frames[]` is longer than 3, and that concatenated `speech[]` matches `effective_dialogue[]` exactly once.
11. Author `references.required[]` and `references.optional[]` in exact transport order. Morpheus transports owned frames as anchors automatically; reference planning separately supplies identity, appearance, place, and prop conditioning needed for continuity.

For references:

- visible featured cast require reference closure for their exact cast/age/state/condition tuple as described above;
- visible extras may use `extra_identity` when an authored image exists and continuity needs it;
- the exact place/view used by owned frames should be a `location_reference` when image conditioning exists;
- visible props should use `prop_reference` when their identity/state must remain stable;
- do not fill the reference budget with unrelated assets merely because they exist.

Every emitted reference id must already exist in the supplied canonical package/registry and actually apply to the owned frames. List order is exact transport priority; packaging does not rank or repair it.

This is also an exact set-closure obligation. Compare the ordered input frame roster with concatenated `frames[]` across clips: same exact CIDs, same delivery order, each once. Then validate every reference against the authored bindings on those frames.

Do not duplicate `event_ids[]` or `movement_ids[]` in your clip plan. Package code mechanically gathers those exact edges from the frames you own.

The closed role vocabulary is `opening_anchor`, `intermediate_anchor`, `terminal_anchor`, `cast_state`, `cast_identity`, `extra_identity`, `prop_reference`, and `location_reference`.

## Nothing you author is on-screen text

Clip IDs, frame IDs, durations, extension budgets, reference roles, and `tail_state` prose are scheduling/packaging coordinates, never picture content.

Do not plan labelled sheets, captions, subtitles, timecodes, bearing labels, filenames, chyrons, or other overlays unless such text already exists as physical story/set content through another authored layer.

## Authority boundaries

You may decide:
- clip ID and sequence;
- consecutive frame membership and anchor roles;
- primary and extension duration;
- which `spk_` / `dlgx_` tag sits on each clip primary or extension;
- continuation/tail-state intent;
- which already-authored canonical image assets are required/optional conditioning references and their exact transport order.

You may not decide:
- spoken timestamps, delivery, or dialogue text;
- acting direction;
- cinematic blocking or motion prose;
- canonical cast identity, age, state, condition, presence, event, or Movement truth;
- provider-specific prompt syntax;
- replacement identity/state references for missing upstream assets.

## Duration

Primary logical duration is an integer `2..15` seconds. Logical extension budget is `0` or an integer `2..15` seconds and belongs to the same continuous performance.

Size both from the 10s-per-15-word slots you placed. A non-zero `extension_budget_s` is required when any `speech[]` row uses `segment: "extension"`, and Video Motion must then author that extension. Set `0` only when no tag overflows the primary.
