# What a `chr_` bullet is, and what it is not

The index drifted 12x inside one episode and nobody could say why from the
prompt alone. This is why: **chrono has been writing at panel granularity.** A
bullet describing what a picture contains gets dense wherever the prose is
visually rich and thin wherever it is not â€” which is exactly the measured slope,
2.9 rows per event across the party against 36.0 after the offer lands. The
party is not more eventful than the offer. It is more *visible*.

A `chr_` is **story flow**: a debrief of what happened, in bullets.

Two things carry the weight and they carry different things:

| | |
|---|---|
| `line` | a **to-the-point summary**. Short. What happened, not how it looked |
| `extent` | the coordinates, and they are as **granular** as the material needs |

The detail is not lost when the line is short â€” it is at the coordinates, and
anyone can go and read it. That is this system's own rule, **read full, write
pointer**, applied to the index. A line that re-narrates its own rows has
duplicated the source into a field that exists to point at it.

The specifics of *how* a moment plays belong to `beat_` at wave 5, which expands
one story event into about four finer ones, and to `frame_` at wave 6, which
composes the picture.

---

## The same rows, indexed both ways

Source `r0011`â€“`r0129`, the opening of the festival. 119 rows.

### What the live run produced â€” panel granularity, wrong

```json
{"cid": "chr_0001", "extent": [11, 18], "lane_seq": 1,
 "line": "loc_high_forest canopy grown into terraces with bioluminescent veins and hanging lantern globes"}

{"cid": "chr_0002", "extent": [19, 20], "lane_seq": 2,
 "line": "cast_lyra stands at top of stair overlooking crowd, ears raised sharply"}

{"cid": "chr_0003", "extent": [21, 21], "lane_seq": 3,
 "line": "cast_kirya leans into cast_lyra shoulder, triumphant"}
```

Three bullets over eleven rows, and **not one of them is a thing that
happened.** `chr_0001` is set dressing â€” a place, which `loc_` already owns.
`chr_0002` is a pose. `chr_0003` is a pose. A reader of this index cannot tell
you what occurs at this party, only what it looks like. At this rate the 119
rows above take roughly 35 bullets.

### What it should be â€” story flow, summarised

```json
{"cid": "chr_0001", "lane": "lane_1", "lane_seq": 1, "extent": [11, 27],
 "line": "cast_lyra and cast_kirya arrive at the festival in loc_high_forest",
 "participants": ["cast_lyra", "cast_kirya", "loc_high_forest"]}

{"cid": "chr_0002", "lane": "lane_1", "lane_seq": 2, "extent": [28, 56],
 "line": "they dance",
 "participants": ["cast_lyra", "cast_kirya", "crd_dancers"]}

{"cid": "chr_0003", "lane": "lane_1", "lane_seq": 3, "extent": [57, 62],
 "line": "cast_lyra takes in the whole of Lyr below her",
 "participants": ["cast_lyra", "loc_high_forest"]}

{"cid": "chr_0004", "lane": "lane_1", "lane_seq": 4, "extent": [63, 76],
 "line": "cast_lyra dances with an elder and wins the crowd",
 "participants": ["cast_lyra", "xtr_elderly_dancer", "crd_dancers"]}

{"cid": "chr_0005", "lane": "lane_1", "lane_seq": 5, "extent": [77, 88],
 "line": "cast_lyra gets hungry and raids the fish skewers",
 "participants": ["cast_lyra", "xtr_fish_cook", "subloc_food_terrace"]}

{"cid": "chr_0006", "lane": "lane_1", "lane_seq": 6, "extent": [89, 97],
 "line": "hunters remark on Commander Alsire's daughter",
 "participants": ["cast_lyra", "xtr_older_hunter", "xtr_hunters_companion"]}

{"cid": "chr_0007", "lane": "lane_1", "lane_seq": 7, "extent": [98, 111],
 "line": "cast_kirya brings drinks",
 "participants": ["cast_lyra", "cast_kirya"]}

{"cid": "chr_0008", "lane": "lane_1", "lane_seq": 8, "extent": [112, 117],
 "line": "cast_bok watches cast_lyra from the drink table and cannot approach",
 "participants": ["cast_bok", "cast_lyra"]}

{"cid": "chr_0009", "lane": "lane_1", "lane_seq": 9, "extent": [118, 129],
 "line": "bridge workers tease cast_bok and he spills his drink",
 "participants": ["cast_bok", "cast_lyra", "xtr_bridge_workers"]}
```

**Nine bullets over 119 rows.** Read the `line` values top to bottom and you
have the party: they arrive, they dance, she eats, Bok cannot ask. That is the
test â€” **the index read alone should tell you what happens.**

Note `chr_0002`. Twenty-nine rows of dancing â€” the open circle, the crowd
adopting them, the bad steps, Kirya steering her clear, the heel-tap, the
collapse against the rail â€” and the line is **"they dance"**. Every one of
those moments is still there, at `[28, 56]`, for the wave that needs them.
Wave 5 is what turns those rows into four beats; wave 3 is not.

---

## The rules this encodes

**A bullet is something that happened.** Not a place, not a pose, not a mood,
not what a shot contains. `chr_0001` in the live run describes a canopy; a
canopy is not an event and `loc_high_forest` already holds it.

**The line is a summary and the extent is the detail.** If the line is doing
work the coordinates already do, cut the line. *"they dance"* over `[28, 56]`
is complete; *"cast_lyra dances recklessly, cast_kirya keeps steering her
clear, and they end in a laughing collapse against the rail"* is the same
bullet with the source copied into it.

**Setting rides inside the event it hosts.** Rows 11â€“18 describe the forest.
They are not their own bullet â€” they are covered by the arrival that happens in
them. That is how coverage stays complete without set dressing becoming a story
event, and it is why the extent runs `[11, 27]` and not `[19, 27]`.

**One bullet may span many moments when they are one movement of the story.**
Twenty-nine rows and six distinct actions are one bullet if the story's answer
to "what happened here" is *they danced*. If you are writing the second half of
a gesture as its own bullet, you are at beat granularity.

**Speech is not an event.** `chr_0007` covers four exchanges of dialogue,
because what happened is that Kirya brought drinks. The lines are `dlg_` nodes
and chrono claims them on `dialogue[]` at index time (mode A only — not by later extent overlap).
them and never sees them.

**Density follows incident, not visibility.** The party is loud, crowded,
richly described, and almost nothing happens in it â€” nine bullets for 119 rows.
The offer that follows is quiet, plain, and changes everything the story is
about; it earns *more* bullets per row, not fewer. The measured 12x slope runs
the wrong way for exactly this reason.

---

## What this does to the arithmetic

At panel granularity the index has no natural size â€” it tracks how vividly the
prose is written, which is why it drifted. At story-flow granularity it tracks
the story, and a frame budget becomes meaningful:

| | live run | this grain |
|---|---|---|
| `r0011`â€“`r0129` | ~35 bullets | 9 bullets |
| rows per bullet | ~3.4 | ~13 |
| whole episode (1,503 rows) | 80 (and drifting) | roughly 40â€“60 |

`budget.py` derives 38â€“50 story events from a 150-frame job and 100â€“133 from a
400-frame one. **The lower band matches this grain exactly.** The upper band
asks for 11 rows per bullet, which is still this granularity â€” so the
arithmetic holds at both ends. What it will not survive is a return to
panel-level bullets, which would blow through any cap by an order of magnitude
and call it thoroughness.
