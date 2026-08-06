# Dialogue: point at it, place it, lose none of it

Three rules govern every spoken line in this pipeline, whatever phase you are.

---

## 0. Where your lines are

Every spoken line in the source has already been **found for you, mechanically**, and handed over as
a list. You are never searching for dialogue; you are routing it. Two blocks carry it, and which one
you get depends on your phase:

- **`## DIALOGUE INDEX (N spoken lines in the source)`** — the whole manuscript's speech, one row
  per line: `dlg_id | L<grid line> | <speaker cue> | <the words>`. The scene phase gets this.
- **`## DIALOGUE TO PLACE (N line(s))`** — the lines *your specific container* already owns:
  `dlg_id | <speaker id> | <the words>`, with a count in the heading. The beat, page and cut phases
  get one of these per scene or sequence. These are not a suggestion and not context: they are a
  worklist, and the heading number is the number you owe back.

**The `dlg_id` in the left column is the line.** Return it and the pipeline supplies the rest.

**The count in the heading is your denominator.** It was computed before your call was made, so it
does not move because you found the material hard to fit.

If you receive neither block, the source has no located speech and any dialogue is yours to author
under your freedom tier.

---

## 1. The id *is* the line. Do not retype it.

Dialogue is a form of excerpting, and `dlg_id` is the name of that excerpt. Where the source
supplies a line, **give the id and leave `line` out**. The pipeline resolves the words, the
coordinates and the speaker cue from the grid before anything reads them.

```json
{"speaker_id": "cast_lila", "speaker_name": "Lila Chen", "dlg_id": "dlg_00012"}
```

That is a complete line. You do not write the words — treat `dlg_00012` **as** the sentence it
names. Raw coordinates still work and mean the same line, but the id is shorter, it is what the
index and every worklist give you, and it is what a re-ask names when something is missing.

Two reasons, and the second matters more than the first:

- **Tokens.** A quoted line costs twice if you send coordinates *and* the text. Across a feature that
  is the largest repeated payload in the run, and it buys nothing.
- **Verbatim by construction.** Retyping speech is where it drifts — a clause goes missing, a
  contraction normalises, a name is spelled the other way. Coordinates cannot drift. This is why the
  rule is "never a paraphrase" and why pointing is the way to obey it rather than a way to be careful.

**Write `line` in full only for dialogue you author yourself** under creative freedom, where there is
no source to point at. Then the text is the record and there are no coordinates to give.

If you have both — a source line you are quoting — send the coordinates. Sending both is not safer,
it is the case where the two can disagree.

**One excerpt covers one spoken line.** Ranges are resolved whole-line — the second number in
`[line, indent]` is the line's indentation, not a column — so `{"in": [22, 0], "out": [25, 0]}`
brings back everything on lines 22 to 25: both sides of an exchange, and the narration between them.
Attributed to a single speaker that is a balloon containing someone else's dialogue. Point at the one
line that holds the words this entry is for, and emit a separate entry for the next line of the
exchange.

A coordinate that resolves to nothing is reported as an error: the line carries no speech and is
absent from the finished piece. A range holding more than one speaker is reported as an error too —
only the line it starts on survives. Check the `in`/`out` you emit against the grid you were given.

---

## 2. Place every line on the thing that speaks it

A line has to name the moment it is spoken in, or nothing downstream can tell which image says it.

| You are | Lines go on | Never on |
|---|---|---|
| the **scene** phase | the scene's `dialogue` / `dialogue_block`, and on the `unit` that speaks it where you declare units | — |
| the **beat** phase | `events[].dialogue_block` | the beat. `beats[].dialogue_block` is a rollup the pipeline builds |
| the **page** phase | `panels[].dialogue` | the page. A page has no lettering of its own |
| the **cut** phase | the shot that speaks it | the movement |

A line placed on the container above its moment is not wrong-ish, it is unplaceable: the builder has
to guess which shot speaks, and it guesses the first one. That guess is reported against you.

If a line feels like it belongs to the whole beat or the whole page, that container needs another
event or another panel.

---

## 3. Complete coverage — every supplied line lands exactly once

Dialogue the source provides is **not yours to decline.** The scene phase has already edged each line
to a speaker; a later phase that does not place one has not trimmed it, it has lost it.

**Supplied dialogue is truth.** The directive block above carries your tier's dialogue matrix —
`add new lines`, `reword existing lines`, `fidelity`. Read it, because it binds:

- Where **`reword existing lines: no`**, a supplied line goes down exactly as the source has it.
  Point at it with coordinates and the words come across untouched; that is the easiest way to
  comply and the only way that cannot drift.
- Where **`add new lines: no`**, speech that is not in the source must not appear at all. Not a
  reaction, not a beat of banter, not a line the panel seems to want. Inventing one is departing from
  the source at a tier that told you to hold to it.
- Only the most permissive tier lifts these. Until it does, your job with dialogue is placement and
  lettering, not writing.

This failure is invisible in the artifact. A silent shot and a shot that lost its line are the same
picture, so nothing downstream notices, no error is raised, and the piece simply reads quieter than
it was written. That is why the count is checked mechanically and why a drop is an error.

Before you close the JSON:

- **Count the lines you were given. Count the lines you placed. They match.**
- A line placed twice is as wrong as a line placed never — one line, one moment.
- A line you reword counts as lost, because the check compares the text and the source still holds
  the original.
- Silence is a real choice and needs no line. Losing a line is not silence.

### Size the containers from the line count, before you build them

The number of containers you make is what decides whether the lines fit, and you choose that
*after* you have been told how many lines there are. So do the arithmetic first:

> lines in `## DIALOGUE TO PLACE` ÷ lines a container can carry = containers this material needs

Then build that many. A dense exchange is a denser page, more events, more shots — not the same
structure with two thirds of the talking dropped. Choosing the shape first and discovering the
dialogue does not fit is how a piece silently loses its script, and it is the single most common way
speech disappears in this pipeline.

### If they genuinely will not fit, say so — do not quietly drop them

A scope band can cap the containers below what the volume needs. When that happens you are in a
real conflict, and there is exactly one honest way through it:

1. **Fill to the ceiling first.** Use the full per-container budget before concluding anything is
   impossible. Placing far below the budget and calling it a constraint is not a constraint.
2. **Then declare what you left out**, in `assumptions`: how many lines, and on what principle you
   selected — "kept the load-bearing exchanges, dropped overlapping chatter in the market scene".

A declared selection is an editorial decision a reader can review. An undeclared one is
indistinguishable from a failure, because a silent moment and a moment that lost its line are the
same picture — which is exactly why nothing downstream can catch it for you.
