# Demands — STORY chunk

This block is the STORY chunk's contract terms. Unlike the other three
demand blocks it absorbs **no** FCW fields — it is deliberately
marker-free (the CI bijection test asserts zero absorption markers
here). Dialogue is structured pass-through, never free prose; most
"story" content lives in Stage 1 and the narrative spine, not the
frame contract.

## Dialogue verbatim pass-through (hard rules)

- Dialogue **lines never ride in your prose**. Spoken turns arrive as
  structured pass-through from Stage 1 / the scene contract's
  `dialogue_lines`; your prose contextualizes them — it does not
  restate, paraphrase, extend, or reorder them.
- At `strict` and `balanced` tiers, every spoken turn you reference
  must match the supplied/source dialogue **verbatim** — a
  deterministic verbatim-match lint runs on these tiers. If no exact
  source dialogue exists, the beat is silent; do not invent lines.
- At `creative` and `unbounded` tiers, new dialogue may be created
  when the story needs it, written as full spoken turns in the
  structured channel — still never improvised inline in prose.
- One spoken turn belongs to one individual persona. Never attribute
  speech to a plural/team/crowd id (`cast_reporters`, `cast_all`,
  `cast_team`). A murmuring crowd is atmosphere, not a speaker.
- Delivery direction is one phrase of performance, not stage
  direction: "humble rising to resolute", "wry undercut", "bitter,
  won't meet her eyes". No camera moves, no screen positions.
- Characters act while they talk. Every speaking beat carries
  concrete physical business the frame can photograph — hands, a
  prop, an eyeline break — never a static talking head.

## Prose posture

- Prose is **descriptive texture between the frames**, not stage
  direction: the late light, the duffel at her feet, the smell of
  fried oil — not "she walks to the window" (that is a blocking
  beat, owned elsewhere).
- Density over length: a line earns its place if it establishes a
  clear visual moment, advances plot or character, or lands a spoken
  turn. Cut everything else.
- Manifest ledger discipline applies: exact declared ids only; no
  aliases, no invented entities; undeclared figures stay background
  texture and never own dialogue or continuity.

## Narrative-spine demands (placeholder — M1)

<!-- PLACEHOLDER: when the Stage-1 narrative spine (plan M1) ships,
its demand lines land here: honor `story_spine` (logline, arc[],
throughline) and this beat's `beat_intent` / `entry_state` /
`exit_state` / `arc_position`. Until M1 lands, treat the Stage-1
beat slice and scene prose context as the spine's stand-in. This
placeholder carries no absorption marker by design. -->
