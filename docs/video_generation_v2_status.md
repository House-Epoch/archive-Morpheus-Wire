# Story Atom Video v2 execution — implementation status

This branch contains the Morpheus handler boundary described in PR #458.

## Authority boundary

Morpheus does not plan or reinterpret Story Atom Video v2. Story Atom supplies the complete high-confidence semantic contract. Morpheus never repairs Story Atom agent output and never decides what the clip *should have meant*. If required Story Atom data cannot be executed as authored, Morpheus reports a capability/contract block rather than substituting a different semantic answer.

Morpheus may only:

- materialize the exact Story Atom-declared media references;
- express those references in provider transport syntax;
- enforce factual provider capabilities without choosing which required Story Atom truth to discard;
- submit/poll/download;
- execute Story Atom-authored continuation windows;
- verify dialogue/media results;
- persist aliases/audits and export.

The separate Morpheus agent editor is outside this PR's scope.

The only information Morpheus sends back into Story Atom Video authoring is the read-only current render of Story Atom-authored frames. Clip Planner and Motion may inspect those pixels; Acting does not receive them.

## Implemented

- `storyatom.video_generation.v2` detection and closed-contract runtime path.
- Legacy-only graph enrichment; v2 never reopens Story Atom to recover timeline, voice, dialogue, frame, state, or other semantic fields.
- Active package reads follow the project's recorded Story Atom scope when one exists; low-level/migration contexts with no onboarding selection do not invent a film scope.
- Structured Story Atom Acting is the only dialogue authority for provider execution.
- Exact spoken words are kept separate from the Story Atom Acting timing/delivery block so legacy dialogue quoting cannot turn timestamps into speech.
- Story Atom canonical voice cards are consumed directly; missing featured-cast voice cards block v2 rather than triggering a lookup/inference in Morpheus.
- Hidden provider conditioning preset serializes Story Atom semantics; it does not create them.
- Provider prompt explicitly maps anonymous provider image slots back to Story Atom authority: reference image 1/opening anchor, then intermediate/terminal anchors in exact package order.
- Typed reference resolution for opening/intermediate/terminal anchors, cast state, props, and locations.
- Required-vs-optional reference authority survives resolution.
- Provider capacity guard blocks before generation when the handler cannot carry every required Story Atom reference. Morpheus may omit optional plates, never silently choose among required anchors/state refs.
- Chronological authored anchors are physically packed before optional plates.
- Rendered-frame manifest handoff recovers canonical scene/cut ownership from frame IDs when projections omit the redundant container field and withholds stale artifacts.
- Stage-5 orchestration runs Story Atom waves 9 -> 10 -> 11 and packages once before paid execution.
- Direct media CLI clip execution has the same idempotent authoring guard, preventing first-run/retry lane drift.
- Story Atom `clip_id` is the v2 ship unit; Morpheus does not invoke its legacy semantic clip planner for v2.
- Logical extension transport segmentation (for example 14 seconds as 10 + 4) carries Story Atom-authored continuation data without duplicating dialogue.
- Silent Story Atom-authored continuations execute even when Whisper has no dialogue to repair; Whisper verifies rather than deciding whether the continuation exists.
- Multi-frame clip aliases remain usable for UI lookup while final export de-duplicates logical clip artifacts.
- Provider execution audit records the preset, Story Atom Motion/Acting, exact reference order, optional drops, and submitted request.
- Explicit provider capability facts remain transport facts only. They do not authorize Morpheus to restage, repartition, rewrite, repair, or otherwise reinterpret a Story Atom clip.
- Regressions cover dialogue isolation, Acting timing separation, voice self-containment, extension segmentation, reference roles/order/capacity, rendered-frame context, and unique logical clip export.

## Validation note

GitHub Actions is currently unable to start this PR's jobs because the repository/account reports a billing or Actions spending-limit problem, so hosted red checks from that condition are infrastructure-blocked rather than test results. Draft PR settings also skip CodeRabbit's automatic detailed review unless manually triggered.
