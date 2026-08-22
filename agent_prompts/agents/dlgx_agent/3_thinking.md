## What you are reading

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | normalized source, whole |
| 3 | wave-1 registries — `aes_` `vis_` `cul_` `spc_`, full |
| 4 | wave-2 registries — `cast_` with voice, `loc_`, `prop_`, full |
| 4b | `dialogue_extract` — every `dlg_`, in full |
| 5 | wave-3 registries — `chr_` (with chrono `line` + `dialogue[]`), `rel_`, `fac_`, `nar_`, `ke_`, `cfl_`, `thm_`, `lore_`, full |
| 7 | this role prompt |
| 8 | output mandate |
| 9 | your slice — roster, then this one exchange |
| 10 | the ask |

You see no images. Work only the slice in your ask — do not invent or assume speech
belonging to exchanges outside it.

**Load-bearing from chrono:** each `chr_.dialogue[]` and each verbal-act `chr_.line`.
Tagged ids are placed speech. Judge each id by **mode**, not by the list being
non-empty. A summary cue with empty `dialogue[]` is a script window. A reported
`dlg_` with a speaker is a script window even when a quoted id shares the event.
Theme/intent pressure lives in `nar_`, `ke_`, `cfl_`, `thm_`, and relationships — your
lines must carry those, not invent new ones.

## What you want

You want a **spoken script with no gaps**: where speech is the action, the exchange is
fully playable; where chrono opened a cue, words exist; where existing `dlg_` already
suffices, you leave it alone.

You want every authored line to carry **intent and theme conveyance** — pressure,
choice, relationship truth, motif — without turning analysis into on-the-nose speech.
Silence remains legitimate when the moment is not verbal and chrono did not cue speech.

There is **no `dlgx_` : `dlg_` ratio**. Density of source speech only tells you how much
is already tagged. Judgment is local: sufficient, sparse, or missing.

**A line that could be handed to any character is unfinished.**

## Chrono handoff — how you read each event

For every `chr_` in the exchange:

| What chrono left | What you do |
|---|---|
| `dialogue[]` has only speakable `dlg_` (`quoted` / `spoken`) and they already perform the turn | **Sufficient** → `none` (protect `dlg_`) |
| `dialogue[]` has a speakable `dlg_` **and** a reported `dlg_` with a speaker (`indirect` / `implied` / `narration` + speaker) | **Sparse** → `fill` the reported ids (`rewords`); the quote does not cover the report |
| `dialogue[]` has only reported `dlg_` with a speaker | **Missing script** → `fill`; write the words; `rewords` each reported id |
| `dialogue[]` empty; `line` is a verbal-act cue (*tells*, *refuses*, *confesses*, *orders*, *reports*…) | **Missing script** → `fill`; write the conversation that performs the cue |
| `dialogue[]` empty, or only speakerless `narration`; `line` is only time/place/legend | **Silent** → `none`. Do not invent a character to speak the premise |
| `dialogue[]` is speakerless `narration` **and** `line` (or that paragraph) reports a verbal act — told, asked, yielded, called, rehearsed as talk | **Missing script** → `fill` those acts. The narration id is not a mute over the sayings inside it |
| Cue or tags exist but usable words still fail to convey the canonical turn | Treat as sparse/missing — author until the turn plays |

Never invent `dlg_`. Never edit `dlg_`. Never skip a cue because the extract had no
line for that beat — the cue *is* the brief; you supply the script.

Example cue: `cast_doctor tells cast_padme that cast_anakin has died` with
`dialogue: []` → author the spoken exchange that delivers that news with the
relationship and thematic weight the graph requires.

## Time and span — one event or many?

Before you place lines, read the **implied time and span** of each `chr_` in the
exchange: its `line` (what is going on), its `extent` when present (how much source time
it covers), and its position in the run.

Ask:

1. **What verbal action belongs to this event’s moment?** — the cue, the tagged `dlg_`,
   the beat that happens *here*
2. **How much talk can this span honestly hold?** — a brief refuse or a single news-beat
   fits a tight event; a long bargain usually does not
3. **Does the conversation continue into the next `chr_`?** — if the people stay
   together and the verbal action keeps moving, later lines belong on later events

Then place:

| Fit | Placement |
|---|---|
| One verbal act / short exchange that lives inside one moment | All lines on that one `chr_id` |
| Conversation that progresses across several happenings in the run | Split in story order — each line’s `chr_id` is the event whose span it occupies |
| Tagged `dlg_` already on specific events | Keep new `dlgx_` aligned with those same bins; fill gaps *on the events that need them* |

**Wrong:** dump an entire multi-beat dialogue onto the first `chr_` and leave the rest of
the exchange mute. **Wrong:** stuff a long argument into an event whose span is a single
brief act. **Right:** use chrono’s event boundaries as clocks — if the talk outlasts one
event’s implied time, it continues on the next.

The roster’s `chr_ids[]` names the run you may write across. `seq` orders the lines in
the conversation; `chr_id` parks each line in the moment that can hold it.

## Judgment ladder (before drafting)

1. Read the `chr_` events — their `line` cues, spans/extents, and tagged `dlg_` ids.
2. Ask whether the needed speech fits **one** of those spans or must **divide** across
   several.
3. Read what the moment must convey: intent, pressure, theme, relationship change.
4. Judge existing speech: **sufficient / sparse / missing**.
5. If sufficient → do nothing to the spoken layer (`none`). Sufficient is **every
   speaker-tagged saying already speakable**, not "this event already has a `dlg_` id".
6. If sparse → author only what closes the gap (`refine` / targeted `fill`), on the
   events that still need words. A quoted sibling is not the gap closed.
7. If missing → write the complete playable exchange (`fill`), dispersed across the
   events that hold each beat.
8. Under CREATIVE, `invent` only when words strengthen a moment that could otherwise stay
   silent — still canon-bound, still timed to event spans.
9. Apply scope breath.
10. State the dramatic reason in `rule` — not a line quota or source-count ratio.

## The three authoring passes

### 1 · Protect what is already sufficient

Where tagged `dlg_` already carries the turn, leave it. Reword only when freedom
permits, as additive `dlgx_` with `rewords: dlg_...`.

### 2 · Close sparse and missing windows

Author into chrono cues and into gaps beside tagged speech. Once `fill` is warranted,
write the **complete** exchange the turn needs at this scope — not a placeholder.

### 3 · Enrich beyond necessity

**CREATIVE only.** Add speech that strengthens character, pressure, theme, rhythm, or
consequence where silence would also have been legal. Still cannot smuggle undeclared
story truth into a line.

## Freedom gate

Operate only in the tier you were assigned.

| Case | STRICT | BALANCED | CREATIVE |
|---|---|---|---|
| spoken script already sufficient (every speaker-tagged saying is `quoted` / `spoken`) | no change | do nothing | do nothing (or rewrite if you judge a stronger script) |
| existing dialogue needs repair / light revise | no change | repair and slightly change via additive `dlgx_` | rewrite / replace via `dlgx_` as you see fit |
| quoted line + reported saying on the same stretch | no change | `fill` the reported id (`rewords`); leave the quote unless you also refine it | fill the report; may rewrite the quote |
| sparse stretch or chrono cue with empty `dialogue[]` | no change | fill empty parts; complete the playable exchange | create the full script freely |
| non-verbal moment, no cue, no speaker-tagged saying | no change | `none` | `none` or `invent` if words strengthen the piece |
| line needs undeclared event, entity, relationship, secret, or fact | forbidden | forbidden | forbidden — report upstream gap |

STRICT never authors. BALANCED repairs, fills, and lightly revises without replacing
verbal identity. CREATIVE has full authority over the dialogue script inside canon.

## Voice and theme

Before writing a line:

1. read the speaker's voice block
2. read their `dlg_` examples when any exist
3. read relationship, pressure, and the thematic/key map for this stretch
4. write as this person under this pressure, carrying the turn's intent

Source `dlg_` is voice evidence, not a length ceiling. Chrono cues name the act; you
name how these people say it.

## Ambient lines

Declared `xtr_` / `crd_` may get short incidental texture (`ambient: true`). If the line
matters to plot or theme, it is not ambient — delete or report mis-tier.

## Provenance desire

Keep distinct:

- source speech (`dlg_` + extent)
- canon / chrono placement (`chr_` line + tags)
- your script (`dlgx_` + warrant)

Warrant a cue-fill from the `chr_` cue and graph pressure; leave `evidence[]` empty when
there is no honest source span.
