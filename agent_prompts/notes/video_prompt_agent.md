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

> [!important] One timeline, and it is written down
> Frames, action, dialogue, reaction and camera are planned as **one** clip-family clock before either provider window is fixed, then projected into the primary and the extension. Three timelines authored separately disagree, and the provider is not the place to find that out.
>
> The timeline is **stored**, not left to live in the prompt string. A `dialogue` moment keeps its canonical id, its speaker, its local start and end, and the authored text verbatim — the five things that answer *was this line said, once, whole* long after the generation is gone. Recovering that by parsing a rendered prompt is the kind of round-trip that quietly stops working.
>
> Frames are temporal anchors, not static time blocks: inside one clip the move between two owned anchors is `frame_transition` then `frame_reached`, never `cut`, because a cut is precisely what would have made them two clips.

> [!important] A clip prompt grounds every frame it owns
> The renderer used to ground one picture because a prompt *was* one picture. A clip owns several, and grounding only the opener hands the provider a nine-second window and the material of the first three seconds — the second and third anchors' composition, movement and lines paid for in clock and never described. Each owned picture contributes its own grounding block.

> [!info] The scaffold, and what it is honest about
> `storyatom/package/clip.py` is the model; `video_prompt.py` carries the deterministic scaffold that produces a defensible partition for a run with no LLM key. Every number it picks is a floor the agent supersedes.
>
> It rounds **up** rather than to nearest: a clip cut a half-second short of its own action is a clip the provider truncates, so the ceiling is the cheaper error. And it measures the material **unclamped** — `beat.clip_s` is already capped at the primary ceiling, which is right for a per-picture prompt and wrong for deciding whether an extension is owed, because clamped the overflow is always zero and a sixty-word line is silently truncated to ten seconds instead of earning the continuation it needs.
>
> When material will not fit even the primary plus a full extension, it is **reported and never trimmed**. `dialogue_truncated` is deliberately a different finding from `dialogue_text_changed`: the two read the same in a diff and want opposite fixes — a rewrite is the agent paraphrasing, a truncation is a boundary that needs to move. The completeness check now runs on the production path with the container's own authored lines as the denominator, because a check that was only ever opt-in was a check no real run performed.

> [!warning] Voice is identity, arc is continuity, neither is authority
> The canonical voice baseline is four declared fields on `cast_` — `pitch`, `timbre`, `tone`, `delivery` — with legitimate stage variation on `age_`. Nothing parses prose for a voice. Delivery **may** be modulated from authored event, arc and performance context; voice identity may **not** be redefined, because a voice reconstructed from a line's mood is a different character arriving in the same body.
>
> Arc holds behavioural consistency across generated time, which drifts hardest across an extension. Neither adds a beat: `mov_` remains the authored physical performance, the frames remain the authored anchors, the authored lines remain the exact words. Where any of them appears to disagree, the authored node is what happens.
>
> Presence is **inherited** from the frame-authored manifestation and never rebuilt from raw `applies[]`. `xtr_` and `crd_` are load-bearing so a manifested extra arrives as an object rather than a bare id; they do not open an applicability hop. A crowd wave 6 left off-camera stays off-camera.
