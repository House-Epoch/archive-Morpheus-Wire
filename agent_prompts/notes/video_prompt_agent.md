---
aliases: [video prompt agent, video_prompt_agent, clip planner]
tags: [type/agent, project/story-atom, plan/v1.5, wave/9]
created: 2026-08-15
updated: 2026-08-15
wave: 9
kind: render
namespace: none — patches `video_prompt`, `video_extension_prompts`, `video_prompt_plan` on `video_`
model: grok-4.3
---
# video_prompt_agent

> [!important] The Video agent is the only clip planner
> A `frame_` is an authored visual anchor. A **clip** is one continuous moving-image generation and may maintain, transition through, or arrive at multiple consecutive frames. A new frame does not mean a new clip.
>
> The agent owns clip boundaries, primary/extension duration, extension choice, frame/action/dialogue/camera timing, tail visibility and moving-image description. Deterministic runtime code only validates the declared plan. There is no fallback/scaffold planner.

> [!important] Provider windows are authored, separate decisions
> Primary duration is an integer `2..10`; extension duration is an integer `2..15`. Ten and fifteen are ceilings, not targets. The primary need not reach ten before an extension is used. A total may be derived later, but the two invocation durations remain separately authored.

> [!important] The structured plan is mandatory
> `video_prompt_plan` uses `storyatom.clip_plan.v1`. Every clip declares exhaustive consecutive `frame_ids`, primary `duration_s`, a structured primary `timeline[]`, tail visibility, voice/Arc/presence context and either `extension: null` or one extension with its own local `timeline[]`.
>
> Runtime can only verify what is structured. Timing hidden only inside prose is not sufficient.

> [!warning] Authority remains layered
> `chr_` says what happens. `arc_` says who the character is through the stretch. `mov_` says how the event is physically performed. `frame_` says which visual anchors/compositions exist. Video authors generated time across those truths without rewriting them.

> [!warning] Voice and presence are consumed, not reconstructed
> Canonical voice identity (`pitch`, `timbre`, `tone`, `delivery` plus legitimate age-stage variation) is supplied upstream. Video may shape delivery from authored context but must not invent a new voice from mood.
>
> `xtr_` / `crd_` presence is inherited from final frame manifestation. Video must not re-run raw `applies[]` and restage bodies that the picture intentionally left off-camera.

> [!info] Package compilation is elsewhere
> This PR authors and validates Video planning only. Deterministic generation-package compilation belongs to the generation-package work and is not implemented here.

## Validation boundary

Deterministic validation may check:

- every frame is owned exactly once;
- ownership is consecutive and delivery-order preserving;
- primary/extension durations are integer and in range;
- timestamps fit inside their own invocation;
- dialogue ids/text are complete and nonduplicated;
- extension-required cast is a subset of primary-tail-visible cast;
- ids and schema shape are valid;
- conflicting copies of one container plan are rejected.

It may not choose, repair, synthesize or improve any artistic/semantic part of the plan.
