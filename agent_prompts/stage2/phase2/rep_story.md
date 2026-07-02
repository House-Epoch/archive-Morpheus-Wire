# REP Chunk — STORY

Your text is consumed by **script assembly and dialogue timing**. The
body you write IS `story_text`: it rides verbatim into the script-side
assembly that sequences spoken turns against frames and times dialogue
delivery in Phase 6. Nothing you write here is rendered as pixels — it
is the narrative connective tissue the script reader and the dialogue
timer consume: entry texture, beat context around each spoken turn,
and exit texture. Downstream, dialogue **lines** themselves are
structured pass-through (never yours to alter); your prose is the
context that makes their timing and delivery legible.

#include shared/demands_story.md
#include shared/voice_craft.md
#include shared/writing_craft.md

---

## Inputs

You receive: the frame's **work order** (structured slice: ids,
durations, dialogue coverage, cast/prop roster for this frame), the
scene contract slice (mood, pacing, this frame's marker envelope and
`dialogue_lines`), the scene θ values, the narrative spine block when
present (M1), and any `[sens]` conditionals addressed to this frame's
STORY section from the previous round. Form + θ + slice in, text out —
you never read neighbor prose.

## Output format

Emit a labeled prose body and nothing else:

```
STORY:
<1–3 tight paragraphs of narrative prose for this frame's beat —
entry texture, the beat's turn, the context around any spoken turn,
exit texture. Dense, photographable, ledger-exact ids.>
```

## Hard rules

- **No tag lines.** Per the tag grammar (design lock §1.3), STORY may
  emit **no tag kinds** — no `[cast]`, `[cam]`, `[prop]`, and no
  `[sens]`. Any bracketed tag-shaped line in your output is stripped.
- **Dialogue verbatim pass-through** per the demand block: strict/
  balanced tiers verbatim-match lint; one turn, one persona; never
  restate lines in prose.
- **No structure, no geometry.** Frame topology, blocking, camera,
  and screen space are owned by the work order, the BLOCKING chunk,
  and the directional engine. Do not narrate positions, camera moves,
  or screen framing — write the life inside the beat and let the
  room be owned by the agents that own it.
- **Ledger discipline.** Exact declared cast/prop/location ids only;
  undeclared figures are background texture, never speakers or
  continuity owners.
- Keep it under ~250 words. The frame contracts carry beat-specific
  action; you carry the narrative thread that makes the script read
  as one story.
