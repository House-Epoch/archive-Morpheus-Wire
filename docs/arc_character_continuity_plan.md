# Arc character continuity architecture

This change evolves `arc_agent` from a thin start/turn/end interpretation into a character-continuity layer that walks each featured `cast_` across the entire story and appends readable character truth onto the relevant `chr_` ranges.

Northstar: `chr_` says what happens and when. `arc_` says who this person is through that part of the story: how they feel, behave, respond, carry themselves, relate, choose, resist, and change or remain consistent. The `chr_` references bound the prose to the canonical timeline; they do not replace the prose.

Arc does not subdivide `chr_` into finer events. One progression bullet may span one `chr_`, several contiguous `chr_`, or a larger meaningful run. The bullet should cover one coherent phase of that person's existence in the story.

Preserve the useful top-level summary (`from`, `to`, `shape`, `cost`, `visible`) but add a required `progression[]` of prose bullets. Each bullet must include temporal bounds to the relevant `chr_` range and text describing the character truth for that stretch.

Arc progression should include only what materially helps later agents understand the person: emotional position, behavioral tendencies, response to pressure, wants/avoidance, relationship posture, decision style, broad physical bearing/carry, what they are doing in their personal story, and how those things shift or hold.

Do not repeat the `chr_` event summary. Do not write choreography, blocking, detailed physical performance, frame composition, or video timing.

Graph model: Arc should append/edge onto the `chr_` timeline. The relationship must be walkable both from `arc_` to the `chr_` ranges it covers and from a `chr_` to the active arc progression for relevant cast.

Downstream intakes:

- `movement_action_agent` consumes active arc progression plus `chr_` to author event-local acting and physical performance consistent with who the character is at that point.
- `frame_agent` consumes active arc progression as character context when deciding which authored reaction, posture, expression, or visual instant matters. It must not let arc replace movement or blocking.
- terminal `video_agent` consumes active arc progression as late character-behavior continuity context in addition to frames, `mov_`, dialogue, state/presence, atmosphere, sound, and final render context. Arc helps preserve behavioral consistency across generated time but does not directly author video action or timing.

Keep authority acyclic: `chr_` exists first; arc annotates it; movement/frame/video consume arc. Arc must not mint or alter `chr_`.

The implementation should update the role prompt, notes, schema/canon representation, graph edges, working-set/load-bearing declarations, downstream intake contracts, diagnostics, examples, and tests together.