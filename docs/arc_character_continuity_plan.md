> **Historical reference (before graph authority v2).** Viewer protocols described here are retired and do not govern current execution. Current authority is `storyatom/contracts/graph_authority.py`; optional text context is `storyatom/context/audience.py`.

# Arc character continuity architecture

This change evolves `arc_agent` from a thin start/turn/end interpretation into a character-continuity layer that walks each featured `cast_` across the entire story and appends readable character truth onto the relevant `chr_` ranges.

Northstar: `chr_` says what happens and when. `arc_` says who this person is through that part of the story: how they feel, behave, respond, carry themselves, relate, choose, resist, and change or remain consistent. The `chr_` references bound the prose to the canonical timeline; they do not replace the prose.

Arc does not subdivide `chr_` into finer events. One progression bullet may span one `chr_`, several contiguous `chr_`, or a larger meaningful run. The bullet should cover one coherent phase of that person's existence in the story.

Preserve the useful top-level summary (`from`, `to`, `shape`, `cost`, `visible`) but add a required `progression[]` of prose bullets. Each bullet must include temporal bounds to the relevant `chr_` range and text describing the character truth for that stretch.

Arc progression should include only what materially helps later agents understand the person: emotional position, behavioral tendencies, response to pressure, wants/avoidance, relationship posture, decision style, broad physical bearing/carry, what they are doing in their personal story, and how those things shift or hold.

Do not repeat the `chr_` event summary. Do not write choreography, blocking, detailed physical performance, frame composition, or video timing.

Graph model: Arc should append/edge onto the `chr_` timeline. The relationship must be walkable both from `arc_` to the `chr_` ranges it covers and from a `chr_` to the active arc progression for relevant cast.

## Scheduling — binding

Arc needs canonical `chr_` bounds, so it runs after Chrono. Movement needs to know who the person is before it authors how they perform, so it cannot remain a blind sibling of Arc.

```text
wave 3    : chrono_agent
wave 3.4  : arc_agent
wave 3.5  : movement_action_agent + other legitimate 3.5 siblings
```

`arc_agent` is carved out to **wave 3.4**. Movement stays at 3.5 — the trailer skips wave 5 entirely, and 3.5 is where it gets motion at all.

The old `arc_agent` instruction celebrating blindness from Movement is **intentionally superseded**. That independence was correct while Movement only answered how a happening is physically done; it is not correct now that Movement authors character-aware event-local performance.

Other 3.5 parallelism is preserved. `states_agent`, `presence_agent` and `viewer_agent` do not depend on Arc and are not made consumers because Arc moved.

Frame, Panel and terminal Video resolve active Arc **directly**. Arc is not copied through Movement as the only access path.

## The no-node rule is preserved

`progression[]` does not abolish the mis-tier guard.

```text
featured but flat      -> arc_ with meaningful progression[]
featured and changing  -> arc_ with meaningful progression[]
incidental / mis-tier  -> no arc_
```

A flat character is not an irrelevant character: a person who stays loyal while that loyalty is tested in costlier contexts has real continuity. A body that appears once, is never meaningfully followed, and carries no character-continuity burden does not acquire an arc merely because the field exists.

Emission contract when an arc **is** emitted: `progression[]` required and non-empty; every segment carries readable prose; every segment bounded in canonical `chr_` order; active progression deterministically resolvable for participating cast at the relevant events; stable/no-change progression is valid; `turns: []`, `cost: "None"`, copied `from -> to` and generic filler are not valid substitutes.

Downstream intakes:

- `movement_action_agent` (wave 3.5) consumes active arc progression plus `chr_` to author event-local acting and physical performance consistent with who the character is at that point.
- `page_agent` receives relevant progression over its bagged `chr_` events as character-continuity context for page rhythm, emphasis and page-turn placement. Page must not rewrite Arc or use it to invent events.
- `panel_agent` receives active progression for cast participating in each panel's `source_events[]`, and uses it alongside `mov_` to choose the drawn instant. Do not mechanically print raw Arc prose into the comic generation prompt when the panel description already expresses it.
- `frame_agent` consumes active arc progression as character context when deciding which authored reaction, posture, expression, or visual instant matters. It must not let arc replace movement or blocking.
- terminal `video_agent` consumes active arc progression as late character-behavior continuity context in addition to frames, `mov_`, dialogue, state/presence, atmosphere, sound, and final render context. Arc helps preserve behavioral consistency across generated time but does not directly author video action or timing.

Keep authority acyclic: `chr_` exists first; arc annotates it; movement/frame/video consume arc. Arc must not mint or alter `chr_`.

The implementation should update the role prompt, notes, schema/canon representation, graph edges, working-set/load-bearing declarations, downstream intake contracts, diagnostics, examples, and tests together.