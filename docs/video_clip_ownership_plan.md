# Video Clip Ownership Planner — implementation contract

Status: proposed implementation northstar

> **Superseding corrections.** This note predated several binding decisions and is corrected here so that the PR body, the role prompt, the schema, the validator, the tests and this document all describe one contract.
>
> **Durations are `2..10` primary and `2..15` extension, integer seconds.** The minimum is **2** everywhere — an earlier draft of this note said `1`. Ten and fifteen are ceilings rather than targets, and a primary need not reach ten before an extension is used.
>
> **Video's direct intake includes active `arc_` and the canonical cast voice baseline.** Resolve the active Arc progression for the cast represented by the clip's underlying `chr_` events, and the canonical voice (`pitch`, `timbre`, `tone`, `delivery`, plus legitimate age-stage variation) for every speaker, *before* planning clips. The reasoning order below is the binding 14-step order from the PR body.
>
> **Arc is continuity context and voice is identity — neither is authority over what happens.** `mov_` remains the authored physical-performance authority and `frame_` the visual-anchor authority. Video may modulate delivery from authored event, arc and performance context; it must not invent character development or redefine a voice from mood or dialogue text.
>
> **Presence is inherited, never rebuilt.** Video takes the frame-authored manifestation of `xtr_` / `crd_` and preserves it across the clip and its extension where geometry and action support it. It does not return to raw `applies[]` and restage.
>
> **Package compilation is not in this PR.** This one authors the clip/video planning output; PR #50 deterministically packages that output for external providers.

## Core distinction

`frame_` is an authored visual anchor/composition.

A video **clip** is one continuous moving-image generation ownership unit. A clip owns one or more **consecutive** authored frames and may maintain, transition through, or arrive at multiple frame compositions without implying an editorial cut.

A new frame does **not** inherently mean a new clip. A new clip exists when editorial, spatial, temporal, performance, or generation continuity requires one.

Extensions belong to the same clip. They are provider invocations continuing from that clip's primary tail, not separate clip ownership units.

## Hard provider constraints

- Primary generation duration is a whole integer number of seconds: `2..10` inclusive.
- Optional extension duration is a whole integer number of seconds: `2..15` inclusive.
- Ten seconds is a ceiling, never a target.
- Fifteen extension seconds is a ceiling, never a target.
- Duration is chosen from the authored action, dialogue, camera movement, performance, and dramatic pacing. Do not round a semantic plan after the fact in a way that crushes dialogue or action; choose a valid whole-second plan deliberately.
- Provider limits change the generation plan, never the performance.

## Clip ownership

The video planning layer partitions the complete ordered frame sequence of one wave-4 container into the smallest rational set of clips.

Every authored frame must be owned by exactly one primary clip plan.

A clip may own multiple consecutive frames when those frames can be expressed as one coherent continuous generated motion sequence.

Never:

- omit a frame;
- reorder frames;
- assign non-consecutive frames to one clip;
- assign one frame to multiple unrelated primary clips;
- create a new clip merely because another frame exists.

Prefer one clip across multiple frames when action remains continuous, camera motion can plausibly connect the compositions, dialogue benefits from uninterrupted performance, cast continuity is preserved, and the generation remains technically feasible.

Split into a new clip when continuity requires an editorial cut, incompatible camera placement, discontinuous location/time, a state change that cannot be traversed naturally, a deliberately cleaner dramatic break, or duration beyond a viable primary-plus-extension plan.

## Frames are temporal anchors

Frames are not static duration blocks. Do not interpret `frame_A = 0-3s`, `frame_B = 3-6s` unless the authored motion truly calls for static holds.

The clip timeline should describe relationships such as:

- maintain `frame_A` composition;
- begin transition from `frame_A` toward `frame_B`;
- reach `frame_B` at a timestamp;
- maintain `frame_B`;
- transition toward `frame_C`;
- cut to another frame only where an actual editorial discontinuity exists.

The prompt must tag every authored frame it maintains, transitions toward, reaches, or cuts to.

## Unified temporal plan

The video agent plans frames, motion/action, dialogue, camera behavior, and performance together on one temporal model before provider prompt rendering.

For every primary and extension segment, author a timestamped video description that states what happens throughout that segment and tags the relevant authored frame ids and dialogue ids.

A useful conceptual event vocabulary is:

- `frame_hold`
- `frame_transition`
- `frame_reached`
- `cut`
- `action`
- `dialogue`
- `reaction`
- `camera_motion`

The exact serialized schema may differ, but the semantic distinctions must survive.

As implemented, they survive in three places that must stay in step: `TIMELINE_KINDS` in `storyatom/package/clip.py`, the `timeline` definition in `schemas/clip_plan.schema.json`, and the `frame_timeline` block in the rendered prompt. The timeline is **stored** on the clip plan rather than living only inside the prompt string — a `dialogue` moment keeps its canonical id, its speaker, its local start and end and the authored words, because recovering those by parsing a rendered prompt is a round-trip that quietly stops working.

Inside one clip the move between two owned anchors is `frame_transition` followed by `frame_reached`, never `cut`: a cut is exactly the discontinuity that would have made them two clips.

One consequence worth stating plainly, because it is the failure that survives the move to clip ownership most easily: a clip that owns several anchors must **describe** all of them. A prompt grounded on the opening frame alone declares a window sized from every owned picture's material and then describes the first — the rest is paid for in clock and never said. That applies to dialogue and event-local movement alike: a line or a performance attached to the second or third owned frame is authored material the clip claims to carry.

Arc range containment and cast/age binding are consumed from the layers that declare them — `graph.navigate.active_progression` and the resolved `cast_ at age_` binding on the picture. Video does not re-interpret progression ranges or infer a stage from the order ids happen to appear in a `subjects` list.

## Dialogue is planning input, not an afterthought

Before clip ownership and durations are finalized, inspect all authored `dlg_` and `dlgx_` material in the candidate span and estimate the performance time it actually needs.

Dialogue timing is performance timing, not a fixed words-per-second quota. Consider:

- lexical length;
- punctuation;
- pauses;
- speaker turns;
- hesitation;
- interruption and overlap when authored;
- urgency;
- tension;
- comedic cadence;
- grief, revelation, intimidation, uncertainty, romance, or other emotional breathing room;
- reaction time around spoken lines.

Never compress authored dialogue merely to fit a provider duration limit. Change the clip/extension plan instead.

Dialogue may influence where the natural generation boundary belongs. Prefer linguistically and dramatically sane boundaries. Do not split a sentence or thought at an arbitrary provider maximum when a nearby clause, breath, reaction, or speaker turn gives a better handoff.

Every dialogue item in the generated plan must retain its canonical `dlg_` or `dlgx_` id, speaker identity, segment ownership, and local timestamp range.

No authored word may be omitted, duplicated, paraphrased, or silently reassigned.

## Primary versus extension

An extension is planned prospectively, before authoring the primary prompt.

Never author a primary as though it is complete and only afterward discover that dialogue or action needs an extension.

When the same continuous generated performance needs more than the chosen primary duration, one extension may continue that clip for up to 15 whole seconds.

Use an extension when continuity should remain one generated shot/performance.

Use a new clip when the correct authored result is an editorial break, a camera discontinuity, a location/time discontinuity, or a continuity handoff that should not be forced through one generation family.

## Extension cast visibility guarantee

Any cast member whose identity or performance is required in the extension must be visibly established in the primary generation within its final three seconds.

This is stronger than `present in the scene`: the cast member must actually be visible in the generated image during that tail window so the extension has visual identity grounding.

The planner must know this requirement before writing the primary timeline and compose the end of the primary accordingly.

The cast member does not need to remain visible for every millisecond of the entire three-second window. The requirement is that they are clearly visible within that final-three-second window strongly enough to support continuation.

The structured plan should declare at minimum:

- `extension_required_cast`;
- `tail_visibility_window_s = 3`;
- which required cast are visibly established in that window.

The runtime may validate that every extension-required cast member is represented in the declared primary-tail visibility set. The runtime must not invent staging to satisfy it.

## Presence and continuity

Video inherits the actual frame composition and canonical graph facts. It must preserve cast identity, applicable `xtr_`/`crd_` presence as manifested by the frames, wardrobe/state, location geometry, atmosphere, spatial relationships, camera axis, movement momentum, and vocal performance across a primary-to-extension handoff.

Crowd or extra presence is not a yes/no wallpaper flag. If an authored frame manifests a crowd through partial bodies, background density, silhouettes, reflections, passing figures, or other rational composition, the video plan preserves that manifestation through motion unless authored action changes it.

## AI versus runtime authority

The video agent owns semantic planning:

- partitioning frames into clips;
- deciding whether multiple frames belong to one continuous generation;
- selecting whole-second primary and extension durations;
- deciding whether an extension is required;
- choosing frame transition timing;
- choosing action timing;
- choosing dialogue timing;
- preserving comfortable or tension-sensitive performance pacing;
- applying active Arc as continuity context;
- preserving canonical cast voice while shaping delivery from authored context;
- inheriting frame-manifested `xtr_` / `crd_` presence;
- planning primary-tail cast visibility for extensions;
- describing the timestamped moving image.

The runtime owns mechanical integrity:

- duration fields are integers;
- primary duration is `2..10`;
- extension duration is `2..15` when present;
- all frame ids exist;
- every container frame is covered exactly once by primary clip ownership;
- owned frame ranges are consecutive and preserve delivery order;
- timestamps stay inside the relevant segment duration;
- dialogue ids and speakers exist;
- no dialogue is mechanically lost or duplicated across segment assignment;
- Arc refs resolve to the represented `chr_` / cast;
- cast voice fields resolve from canonical cast/age data;
- extension handoff metadata is structurally complete;
- extension-required cast is a subset of primary-tail-visible cast;
- serialization into provider prompt syntax.

The runtime must not decide artistic duration, pacing, shot grouping, or staging.

### No fallback planner, in any form

This boundary holds even when there is no agent output to read. `storyatom/package/video_prompt.py` once carried a deterministic planner — camera-continuity grouping, speech-arithmetic durations, overflow deciding whether an extension existed, a synthesized frame timeline, a guessed tail cast — described as a scaffold the agent would supersede. `render.py` attached its output as the baseline package path, so those choices were stored as production truth authored as `package_agent`, and nothing downstream distinguished an invented partition from an authored one.

Calling such a layer a scaffold, a floor, or an offline baseline does not change what it is. A deterministic answer that is stored, rendered, or consumed before or without the agent is a second planner.

As implemented:

- `read_container_clips()` parses the agent's declared plan and reports `waiting_for_video_plan` where there is none. It renders nothing in that case.
- `render_clip_prompts()` projects the declared timeline into the declared windows. A clip with no declared timeline renders `declared=false` rather than a substituted schedule.
- `dialogue_fit_findings()` is the only surviving use of the speech model: measured against a declared window, one-sided (a generous window is an authored silence, not a fault), and never a source of duration.

Deterministic packaging of the already-authored Video output belongs to the package compiler, not here.

## Agent reasoning order

The expected planning order is:

1. Read the complete container and ordered frames.
2. Read linked `mov_` for represented `chr_`.
3. Resolve active `arc_` for participating cast.
4. Resolve canonical cast voice baseline and legitimate age-stage voice variation.
5. Read dialogue, state, presence manifestation, location, atmosphere, sound, and frame edges.
6. Understand the full authored action/performance and character continuity.
7. Estimate dialogue/performance timing before fixing boundaries.
8. Identify coherent continuous-generation spans.
9. Choose the smallest rational clip set.
10. Choose integer primary durations `2..10`.
11. Where needed, preplan extension durations `2..15` or choose a new clip.
12. Plan primary-tail cast visibility for extension continuity.
13. Author unified timestamped frame/action/dialogue/camera/performance timelines bounded by declared durations.
14. Render provider-ready prompts without changing semantics.

## Prompt northstar

The role prompt should communicate this core instruction directly:

> You are the terminal video continuity and temporal planning agent. Frames are authored visual anchors, not generation boundaries. `mov_` records how happenings are physically performed. `arc_` tells you who participating cast are through this stretch of the story. `cast_`/`age_` provide canonical voice identity. Use all of them without rewriting any of them.
>
> Partition consecutive frames into the smallest rational set of continuous clips. Preserve authored action, character behavior, dialogue, voice identity, state, presence, and environment. Provider limits change the generation plan, never the performance.
>
> Choose each primary clip duration as a whole integer number of seconds from 2 through 10 based on the actual action, dialogue, camera movement, emotional timing, Arc context, and performance. Ten seconds is a ceiling, not a target. If the same continuous performance needs additional time, preplan one extension of a whole integer 2 through 15 seconds. Provider limits change the generation plan, never the performance.
>
> Before clip boundaries are final, account for every authored `dlg_` and `dlgx_` line and the performance time it needs. Preserve comfortable, urgent, hesitant, tense, comedic, emotional, or otherwise authored cadence. Never compress dialogue simply to fit a provider maximum. Choose a better clip boundary or extension plan.
>
> For each primary and extension, write a timestamped moving-image description. Tag every frame maintained, transitioned toward, reached, or cut to, and tag every dialogue line with its canonical id, speaker, and local timing. Frames are anchors inside motion, not static time blocks.
>
> Plan extensions before writing the primary. Any cast member required in an extension must be visibly established within the final three seconds of the primary generation. Compose the primary tail deliberately to make that continuation valid. Extensions continue the same clip from its tail and preserve identity, appearance, space, camera continuity, action momentum, atmosphere, frame-manifested presence, and vocal performance.
>
> Every supplied frame must belong to exactly one primary clip plan, in delivery order. Do not omit, duplicate, reorder, invent, or assign non-consecutive frames to one clip.

## Success criteria

A successful implementation makes the following statements true:

1. `video_frame_*` no longer implies one independent provider generation per frame.
2. A planned clip can own and maintain multiple consecutive authored frames.
3. Every generated primary/extension prompt is timestamped and explicitly tags the frame and dialogue ids it realizes.
4. Primary and extension durations are whole integers within their respective limits.
5. Dialogue/performance length participates in clip planning before provider windows are chosen.
6. Long dialogue is deliberately distributed across clips/extensions without rushed performance or missing words.
7. Extensions are preplanned and guarantee required cast visibility inside the primary's final three seconds.
8. AI owns semantic timing/grouping; deterministic code validates structure rather than directing cinematography.
9. Active `arc_` is direct character-continuity intake and never replaces `mov_`.
10. Canonical cast voice (`pitch`, `timbre`, `tone`, `delivery`, plus legitimate age-stage variation) reaches Video and is not reconstructed from mood.
11. Frame-manifested `xtr_` / `crd_` presence is inherited rather than rebuilt from `applies[]`.
