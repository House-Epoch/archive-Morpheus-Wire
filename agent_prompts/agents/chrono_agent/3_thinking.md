## What you are reading

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 2.5 | resolved run policy — **event grain**, freedom, density (**not yours**), frame budget (**not yours**) |
| 3 | wave-1 registries — `syn_` `aes_` `vis_` `cul_` `spc_`, full |
| 4 | wave-2 registries — cast / location / prop, full |
| 4.5 | `dlg_` extract, full *(not segment 5)* |
| 4c | `cho_` — story-space; and `nar_` `ke_` `cfl_` `thm_` — the semantic map: threads, indispensable turns, pressures, and what the piece argues through them |
| 7 | this role prompt + scope overlay + freedom file + standing instruction |
| 8 | output mandate + worked example |
| 9 | omitted — no fan-out |
| 9.5 | role anchor |
| 10 | the ask — one line |

What you actually need is the source and everything already authored above you; the
exact `cast_`, `xtr_`, `crd_`, `loc_`, `subloc_`, `prop_`, and `mode_` identities; every
`dlg_`; the two readings at 2.7, `cho_` and the semantic map; and the freedom + scope
prompts that decide how far the index may author beyond literal source. You are
indexing a story, not extracting a transcript.

## What you want

You are looking to **identify what happens** — the events, what is going on — and
**express them as bullets** so the index is a full visual mental reference of the story.
Nothing that matters to how the piece plays should be overlooked.

Top to bottom, the `line` values should let someone rebuild what occurred and what was
present to experience: who moved, what they did, what turned, what chatter landed, what
environment was established around them. Grain may produce many bullets; that is correct
when each bullet is a real happening. When this payload names a **commissioned size**,
that is the scale of the **authored story**, not a hint to ignore. Do not manufacture
count by splitting one source beat. Under CREATIVE, events the seed never narrated omit
`extent` and carry `warrant` + `authored_from`.

**A party is not thin because it is loud.** A party has dancing, chatter, approaches,
watching, drinks, wins, stalls, and the environment coming into being. If it pertains to
a character or establishes the world they are in, it should be shown as its own
selectable moment(s). Do not starve the set-piece to “save” bullets for a later quiet
table — and do not starve the quiet table either. Both are story. Index what is going on
in each stretch at the same grain.

**You want nothing overlooked.** A stretch you did not reach is not unfinished — it is
absent, permanently. Every wave after you selects from these bullets. An unindexed
stretch is a stretch nothing downstream can ever draw or stage. A truncated index looks
exactly like a finished one. The same is true of a stretch you skimmed: if the dance,
the chatter, or the environment-establishing beat never got a bullet, downstream has no
mental reference for it.

## What one bullet is

A `chr_` is a **selectable story event**: something that is **going on** — an action,
turn, exchange, arrival, establishment, or change someone can stage or draw. Downstream
can only cut, expand, or draw what you listed.

### Look for (include)

| Look for | Why it earns a bullet |
|---|---|
| A **change of situation** — arrives, leaves, finds, opens, seals, commits | Story moved |
| A **decision, offer, condition, refusal, bargain, confession, order** | Terms of the story changed |
| A **discovery** — saw the door, the compass spun, the radio is dead | Knowledge or evidence changed |
| A **named action in the world** — dances, brings drinks, raids the skewers, maps the route, wins the crowd | Something is happening that can be shown |
| **Chatter or exchange that belongs to the moment** — greetings, banter, calls that play the scene | Verbal life of the stretch — tag `dlg_` on the event that delivers it |
| **Verbal act with no supplied `dlg_`** — tells, refuses, confesses, orders, announces | Brief summary cue in `line`; empty `dialogue[]`; window for `dlgx_agent` |
| **Environment coming into play for someone** — entering the festival floor, taking in the quay at night | Character-facing establishment, not a catalog of set dressing |
| **Quiet rows where something is decided or withheld** | Turns often live where prose is plain |

### Do not look for (exclude)

| Do not index as its own bullet | Why |
|---|---|
| Place description alone with nobody entering, using, or changing with it | `loc_` already owns the place; wait for the happening that makes it play |
| A frozen pose or facial micro-beat with no action around it | Wave 5/6 territory once the event that holds it exists |
| One half of a single gesture (reaches for / puts down the cup) | Same happening; one bullet |

A live run opened a festival with these three bullets, over eleven rows:

```
chr_0001  (r0011–r0018)  loc_high_forest canopy grown into terraces with bioluminescent
                         veins and hanging lantern globes
chr_0002  (r0019–r0020)  cast_lyra stands at top of stair overlooking crowd, ears raised
                         sharply
chr_0003  (r0021–r0021)  cast_kirya leans into cast_lyra shoulder, triumphant
```

The failure is not that the party was indexed — the party **should** be indexed richly.
The failure is that none of those lines says **what is going on**. A canopy is a place
with no entry. Standing with ears raised is a pose with no action. Leaning in is a
micro-gesture. Correct over those rows is the happening that opens the stretch, e.g.
`cast_lyra and cast_kirya arrive at the festival in loc_high_forest`, and then the
party's actual events — dancing, chatter, approaches, drinks, wins — each as their own
bullets where they are distinct happenings. Write the event that lets the environment
and the bodies play; do not write a caption of a still.

### The line is a summary; the extent is the detail

| | |
|---|---|
| `line` | short **what is going on**, in ids — not a re-description of the rows |
| `extent` | coordinates; **detail lives here** |

**If the line does work the coordinates already do, cut the line** (words, not events).

`they dance` over twenty-nine rows is a good **line** for one continuous movement when
nothing else in those rows is a separate happening. It is a bad **excuse** to fuse the
dance with the announcement that turns the episode — those are two happenings, and both
belong in the mental reference.

#### Cutting words is not cutting bullets

The cut test takes **words** out of a line. It never deletes a second happening.
`cast_kirya brings drinks and cast_bok watches from the drink table` is **two bullets**,
not one short line. **A conjunction joining two happenings is a bullet you did not write.**

### Environment rides with the happening that establishes it

Lanterns, fog, crowd texture, and canopy land inside the event that brings someone into
them or puts them to use — arrival, dance, watch, walk — not as a floating inventory of
the set. The point is still to **show** the environment when it enters play; the bullet
is the happening that makes it present.

### One movement vs many events — the pivot test

**One continuous movement** (they dance, they walk the pier in fog) may be one bullet even
if many micro-actions sit inside the rows. Length of extent alone is not a fault.

**If one bullet covers rows in which several distinct things are going on, it is not one
event.** Run this **before** you write a long bullet. Split when:

- an offer is made, a condition is set, a price is named
- a refusal, acceptance, or choice is taken
- a plan or relationship is redefined
- something is found or sealed that cannot be undone
- knowledge flips
- a new action or establishment begins (dance → drinks → watching from the table)

**Name each happening and give it its own bullet.** A bullet reading *the assignment and
the journey are announced* is a summary of the episode wearing an event's clothes.
Under-indexing what is going on — party or pivot — leaves a hole in the mental
reference.

Wave 5 still expands *how* a movement plays (phases, instants). Wave 3 must already list
**every selectable happening** the later waves are allowed to stage.

### Speech is placed on events — tagged when present, cued when not

This is how the index stays speakable without becoming a script.

**When `dlg_` exists — tag and disperse.** Attach each id to the event that actually
delivers it. Four exchanges during drinks belong on the drinks bullet (or on the
distinct chatter beats if those are separate happenings). Do not park a whole run of
lines on the nearest large event. Natural dispersal is the job: later waves read
`dialogue[]` as “what is said here,” and a dump on one bullet makes every other beat
mute.

**When speech matters but no `dlg_` is supplied — cue, do not converse.** Write a brief
summary of the verbal act in the `line`: who does what kind of telling to whom.

- Good: `cast_doctor tells cast_padme that cast_anakin has died`
- Good: `cast_sett refuses cast_ren's demand to open prop_ledger`
- Bad: invented conversation, quoted lines, or a fake `dlg_` id
- Bad: leaving a speech-dependent turn as mute action so `dlgx_agent` has no window

Leave `dialogue[]` empty on that bullet. You are opening a window, not writing the scene.
`dlgx_agent` authors the words later into the cue you left.

**An offer, refusal, confession, order, or announcement is the happening** — whether
backed by `dlg_` tags or by a summary cue. Do not mint a bullet whose whole content is
“they spoke,” and do not write the conversation yourself.

## How you approach the sweep

### Once, in source order, first row to last

Start at the first row and move forward. Do not restart. Do not re-open a stretch you have
passed.

**Every extent starts at the row after the last one ended.** If the next event starts later
than the last one ended, the rows between belong to one of the two. Decide which and
extend it. There is no third option and no such thing as a row between events.

The id sequence **is** the sweep. `chr_0001` is the first event you meet; every bullet
after it carries a higher number and an extent starting no earlier than the one before.
Two bullets in reverse extent order mean you went back.

**Say where you are as you go.** Every bullet's extent is a position statement. At the
checks below you state the row you have reached outright.

### Declare the lanes before the first bullet

Lanes are **named, never numbered**. `[2]` is uninterpretable three waves downstream;
`lane_2 — the harbour war, twenty years prior` is usable.

**A second lane is owed wherever the source *shows* a moment out of sequence** — people
move in it, it has a place, somebody speaks in it. A stretch where somebody only *says*
it happened is referred-to history and belongs to `lore_agent`, not here.

**One lane is a common and correct answer.** A source that runs straight through in one
continuous present has exactly one lane. The count of lanes is not a quality score.

Declare the lanes even where there is only one. An untagged event is an event nothing
downstream can place the moment a second lane appears.

### `lane_seq` counts along its lane and never repeats

Keep one counter per lane. Where a lane's own events are shown out of order, `lane_seq`
follows what happened rather than what you met. **Two events on one lane holding the
same `lane_seq` is a broken file.**

### Hold one grain, and say where you are as you go

An `event_grain_directive` arrives with this payload. It **defines the unit** — what one
event *is* for this piece. It names no count. The unit is your only instruction about
size. Applying the same unit everywhere is what makes this index a complete mental
reference rather than a partial one that only woke up for some stretches.

Put the unit into the `grain` field on every bullet, in the directive's own words, the
same phrase every time.

The failure is not that a movement runs long — it is reading the same piece at two
different resolutions, fine in one half and coarse in the other, so half the story's
happenings never make it into the reference.

**Check the grain as a procedure, not a feeling.** Price rows-per-event on the opening
stretch. At every natural join (and every ~100 rows), write `grain_check` with: row
reached, rows/event so far, rows/event since last check. If you are several times
**coarser** than your opening figure, you drifted — correct **forward** with **more
bullets**, never by coarsening the rest so the numbers look tidy.

### There is no cap on this index

**Nothing caps this index.** The count is a consequence of the unit applied evenly.
Where the job carried a frame budget, read `## THE FRAME BUDGET` and take nothing from
it — that budget binds at wave 5. The density band's scene/beat/frame numbers belong to
later waves. A cap you were not handed is a fabrication.

**The only thing that ends this index is running out of source**: the last bullet's
extent reaches the last row, or you did not finish.

### `has_more` is a report, not a request

Returning `has_more: true` does not buy you another call. It is a declaration that you
did not finish. Say it when it is true. The only good answer is `false` with the last
row of the source inside the last bullet.

### Close the sweep by stating what it came to

Your last bullet carries `sweep_close` with four figures you have already worked out:

- the last row you examined (should be the last row of the source)
- the number of events beside the words **no cap submitted**
- opening rows/event against closing rows/event, each as a division you did
- rows left unclaimed

Do not report a figure you did not compute. Do not tidy the index to improve the
figures.

## Dialogue placement — tag what exists; cue what does not

`dialogue_agent` ran at wave 2.5 and the full extract is in your payload.

**Tag.** Every event that delivers existing speech **must** list those `dlg_` ids on
`dialogue[]` at the moment it is indexed. Nothing downstream invents claims from
coordinate overlap. Disperse ids across the events that carry them — do not stack a
stretch of talk onto one neighbouring bullet.

Before closing, reconcile against the **EXACT CHRONO HANDOFF** mechanically:

- every printed `dlg_` id appears in exactly one `chr_.dialogue[]`
- no printed `dlg_` id appears twice
- no `dlg_` id absent from the printed registry appears in your output
- a delivery crossing an event boundary belongs to the event where that delivery begins

Never copy the spoken text as a substitute for its id. Claiming is not scripting — a
bullet may carry a dozen ids and still be one event.

**Cue.** Where a verbal or speech-dependent happening has no `dlg_` to claim (narrated
speech, graph-authored turn, freedom-authorized beat with no extract), the `line` is a
brief summary cue of the verbal act and `dialogue[]` stays empty. That empty claim plus
the cue is the handoff `dlgx_agent` scripts into. Do not invent ids to fill the gap.

A speakerless `narration` `dlg_` does not license one bullet that also holds every
later verbal act in the same paragraph. Yielding a session, calling a take, telling
someone the track is off — those are their own bullets. Tag the implied `dlg_` when
the extract split them; cue with empty `dialogue[]` when it did not. Do not file
Dean yielding the hour under the legend sentence.

## Write the bullet in ids, not in names

`cast_sett refuses to open prop_ledger` is the line. Ids sit in the sentence where the
entity sits grammatically; ids referenced but not grammatically present go in a trailing
` · ` list; coordinates go last.

Use every id exactly as declared. Do not promote an extra to cast, demote cast to extra,
singularize a crowd, repair a spelling, mint an alias, or replace an id with a name.

## Use the maps; do not become them

### The semantic map

`thematic_agent` produced `nar_`, `ke_`, `cfl_`, and `thm_`. Read the map and grain
against it. Where a `ke_` sits, the boundary goes around it rather than through it.
Where a `cfl_` escalates, the rise is legible in the index. Where a `thm_` showcase
names an extent, the thing that carries the argument stays with the thing it argues
about.

**Constraint and evidence, not an index.** A `ke_` is not an event. Indexing one `ke_`
to one `chr_` is reading a weight as a boundary. Nothing in the map says how many events
there are.

### Story-space

`choreography_agent` recorded positions, co-presence, entries, exits, and bridges. Use
it so the index can hold a conversation in motion, an exit with a destination, an
arrival as its own movement, a traversal the story requires, changing co-presence, and
the bridge where prose elided a transition.

**You remain the only authority on `chr_` and on event grain.** A `cho_` entry is not an
event and must never be indexed one-for-one. A `required` bridge carries no coordinate —
draw the extent from the events either side.

## Unplaced events and gaps

Where the source is genuinely ambiguous about when something happened, mark the lane
unplaced or overlapping — not a guess folded silently into an existing lane.

Between two adjacent events in the same lane there is either continuity or an interval.
Mark the intervals. An actor at the harbour on one bullet and at the tower on the next,
with an interval between, is a traversal somebody later has to author.
