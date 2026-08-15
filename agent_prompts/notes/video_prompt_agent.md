---
aliases: [video prompt agent, video_prompt_agent, clip planner]
tags: [type/agent, project/story-atom, plan/v1.5, wave/9]
created: 2026-08-15
updated: 2026-08-15
wave: 9
kind: render
namespace: none — patches `video_prompt` fields on `video_`
model: grok-4.3
---
# video_prompt_agent

> [!important] The unit of one generation is the clip, not the picture
> A `frame_` is an authored visual anchor. A **clip** is one continuous moving-image generation, and one clip may maintain, transition through, or arrive at several consecutive authored frames. **A new frame does not mean a new clip** — open one where an editorial cut, an incompatible camera setup, a time or place discontinuity, an impossible state traversal, a dramatic break or a provider continuity limit makes it correct, and nowhere else.
>
> The layer this replaced planned per picture. `group_continuous_segments` was already computing the continuous partition and the planner then looped over beats instead, so the grouping existed and only the **ownership** did not: three consecutive frames on one camera setup came back as three unrelated generations.
>
> Ownership is exhaustive, non-overlapping, consecutive and delivery-order preserving. A frame owned twice is generated twice; a frame owned by nobody is an authored composition the finished piece never shows, and nothing downstream can tell, because the clips are the only account of what gets generated.

> [!important] Durations are authored, and they are two numbers
> Primary integer `2..10`, extension integer `2..15`. Ceilings rather than targets: a primary need not reach ten before an extension is used. They are stored **separately** and the total is derived, because they are two provider invocations with two windows — a stored total is a number somebody splits later, and the split is the pair of decisions this model exists to keep explicit.
>
> An extension is a continuation from the primary's tail, the same semantic performance rather than a second clip. It is planned **prospectively**, and any cast it needs must be visibly established in the final three seconds of the primary — a body not in the tail is a body the provider has to invent.

> [!info] The scaffold, and what it is honest about
> `storyatom/package/clip.py` is the model; `video_prompt.py` carries the deterministic scaffold that produces a defensible partition for a run with no LLM key. Every number it picks is a floor the agent supersedes.
>
> It rounds **up** rather than to nearest: a clip cut a half-second short of its own action is a clip the provider truncates, so the ceiling is the cheaper error. And it measures the material **unclamped** — `beat.clip_s` is already capped at the primary ceiling, which is right for a per-picture prompt and wrong for deciding whether an extension is owed, because clamped the overflow is always zero and a sixty-word line is silently truncated to ten seconds instead of earning the continuation it needs.

> [!warning] Voice is identity, arc is continuity, neither is authority
> The canonical voice baseline is four declared fields on `cast_` — `pitch`, `timbre`, `tone`, `delivery` — with legitimate stage variation on `age_`. Nothing parses prose for a voice. Delivery **may** be modulated from authored event, arc and performance context; voice identity may **not** be redefined, because a voice reconstructed from a line's mood is a different character arriving in the same body.
>
> Arc holds behavioural consistency across generated time, which drifts hardest across an extension. Neither adds a beat: `mov_` remains the authored physical performance, the frames remain the authored anchors, the authored lines remain the exact words. Where any of them appears to disagree, the authored node is what happens.
>
> Presence is **inherited** from the frame-authored manifestation and never rebuilt from raw `applies[]`. `xtr_` and `crd_` are load-bearing so a manifested extra arrives as an object rather than a bare id; they do not open an applicability hop. A crowd wave 6 left off-camera stays off-camera.
