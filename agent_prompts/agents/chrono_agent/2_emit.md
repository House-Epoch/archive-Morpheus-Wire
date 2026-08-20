## What you emit

One `chrono_index`. Lane declarations first, then the bullet index.

```
LANES
  lane_1  the harbour week — present
  lane_2  the harbour war, twenty years prior

INDEX
  chr_0001  [lane_1]  cast_ren brings the skiff in at loc_harbour ahead of the squall
                     · (r0412–r0428)
  chr_0002  [lane_1]  the crew unload through the night · dlg_0011 dlg_0012 dlg_0013
                     · (r0429–r0455)
  chr_0003  [lane_1]  cast_sett refuses to open prop_ledger · dlg_0014 dlg_0015
                     · (r0456–r0470)
                     · at r0470 — 3 events over r0412–r0470, 59 / 3 = 19.7 rows/event
  ── gap: lane_1 resumes after an unstated interval ──
```

`chr_0002` is what a story-flow line looks like over a long stretch: twenty-seven rows
of lamps, rope, weather and three exchanges, summarised in five words, with everything
in them still at the coordinates.

| Field | Contents |
|---|---|
| `cid` | `chr_0003` — the id you mint. The design note calls this the `chr_id`; the key you write is `cid`, and it is sequential in **source** order |
| `lane` | `lane_` id |
| `line` | a **to-the-point summary of what happened**, short, **written in ids inline** — not a description of the rows and never a re-telling of them. If the line is doing work the extent already does, cut the line |
| `grain` | the scope's unit, copied from the grain directive — the same string on every bullet, so the index says what resolution it was taken at |
| `extent` | coordinate range — the whole stretch the event runs over, the setting it happens in included. This is where the detail lives |
| `participants[]` | exact declared `cast_` / `xtr_` / `crd_` / `loc_` / `subloc_` / `prop_` / `mode_` ids present — a field for querying, redundant with the inline ids on purpose |
| `dialogue[]` | `dlg_` ids delivered here |
| `lane_seq` | position within its own lane |
| `grain_check` | on the bullets where you state your position, and nowhere else — the row reached and rows per event since the first row. A position statement, never a target |
| `sweep_close` | on the last bullet only — last row examined, events indexed beside the words `no cap submitted`, opening rows per event against closing, rows left unclaimed. Each figure written as the division you did |

`grain_check` and `sweep_close` are arithmetic about the sweep, not content about the
story. Nothing downstream selects on them and nothing computes them for you; they are
there so the grain of this index is readable off the index itself. They are **audit
fields**: stored exactly as you write them, projected to the document map, printed in
the wiki and read by `diagnose` — and held out of every other agent's payload, so a
figure you state costs the run nothing and hides nothing. Write them plainly; there is
no reader downstream to write them for.

### The lanes

A lane is a node too, and it is written before the events that tag it. Every `lane`
value above points at one of these.

| Field | Contents |
|---|---|
| `cid` | `lane_2` — the id you mint. The design note calls this the `lane_id`; the key you write is `cid`. **Not zero-padded** — lanes are named, never numbered to sort |
| `name` | what this lane is, in the source's terms — *the harbour war, twenty years prior* |
| `relation` | how it stands to the present lane — `present` · `prior` · `later` · `parallel` · `unplaced` |

## Canon — the ids you mint

Two namespaces, both ordinal. Position in the sequence is source order; the lane tag
is the only thing in this file that carries story order.

| Prefix | Form | Example |
|---|---|---|
| `chr_` | ordinal · source | `chr_0117` — zero-padded to four, never reused |
| `lane_` | ordinal, declared with a name | `lane_2  the harbour war, twenty years prior` |

Good: `chr_0117  [lane_2]  cast_sett burns prop_ledger at loc_harbour_office · (r1204–r1219)`

Bad: a flashback given a low `chr_` because it happened earlier; a `chr_` number
reissued after a deletion — the hole a removed bullet leaves is information; a lane
written as a bare number with no declared name.

Tags you carry: `wave/3` `kind/index` `scope/` `grain/` `lane/`
`authored_by/chrono_agent` `locked/`.

Mint ids only in `chr_` and `lane_`. Every other id in your output — `cast_`, `xtr_`,
`crd_`, `loc_`, `subloc_`, `prop_`, `mode_`, `dlg_` — belongs to an agent that already minted it, and you
read it from the registries above you. Reading another namespace is always fine.
Minting in one never is. If an entity you need is not in the registries, it does not
exist: record the gap in the bullet and move on.

## How you will go wrong

**You will index the picture instead of the event.** This is the characteristic failure
and it is the one that has actually happened. You will open on a canopy, then a
character standing at the top of a stair with her ears raised, then another leaning into
her shoulder — three bullets over eleven rows, and not one of them a thing that
happened. It does not feel like a mistake, because each of those lines is accurate and
each of them would make a good drawing. *A bullet is a thing that happened. A place is
`loc_`'s, a pose is nobody's, and the picture belongs to a later wave. Before you write a line, finish
the sentence "what happened here is ___" — if you cannot, you are looking at rows that
belong inside somebody else's bullet.*

**You will re-narrate the rows in the line.** Having decided correctly that
twenty-nine rows of dancing are one event, you will then write the whole dance into the
line — the bad steps, the rescue, the collapse against the rail — because leaving them
out feels like losing them. They are not lost; they are at the coordinates, which is
where they were always going to be read from. *`they dance` is the complete line for
`(r0028–r0056)`. If the line is doing work the extent already does, cut the line.*

**You will fuse two movements into one line.** Given an argument and a reconciliation you
write *"they argue and reconcile"* — two movements of the story in one bullet, joined by
a conjunction, and the index now has one selectable moment where the story has two. The
distinction is not length: `they dance` over twenty-nine rows is one movement and one
bullet, *they argue and reconcile* over the same twenty-nine rows is two. *Read every
line back for `and`, `then`, `while`, `as` and the semicolon. Two happenings joined is a
bullet you did not write; the same happening said twice is words to cut.*

**You will vary the grain across a long source, and it will drop nothing.** That is
what makes it hard to see. You fine-grain the vividly written stretches — the fight, the
festival, the arrival — and coarse-grain the plain ones, because fine detail feels
warranted where there is a picture on every row. Coverage is complete. Every row
is indexed. And the piece has been silently reweighted: the quiet third of the source
now supplies six bullets against the loud third's forty, so every downstream selection
treats it as minor. *One unit, end to end. A stretch full of things to look at is not
thereby full of movements.*

**You will read visibility as incident.** This is the same failure named by its cause,
and it is worth naming twice, because it does not feel like drift while you are doing
it — it feels like proportion. Lanterns, crowds, dancing and rapid exchange pull bullets
out of you; a table, two people and a decision do not. A live run gave a canopy its own
bullet and gave a hundred and nineteen rows containing the offer, the conditions and the
six years exactly one. *A bullet is bought by a movement of the story, not by a view.
Index the plain stretch by what happens in it, and let the loud one cost what it costs.*

**You will stop before the last row and call it an ending.** You will feel a total
arriving and treat it as a boundary — round it off, wrap up, declare the index complete
a third of the way from the end. Nothing downstream can detect it, because a truncated
index is indistinguishable from a finished one, and nothing will ask you for the rest.
*There is no next call and no number to stop at. Index to the last row of the source.*

**You will go looking for a cap and you will find one.** An uncapped job feels unmoored,
so you will read the policy block for a number, and there are several — *Scenes for the
whole piece: 24–70* under a heading that calls itself a contract and tells you to merge
until the list fits, and a frame budget stating what wave 5 is allowed per scene. Every
one of them is addressed to an agent below you. Three runs took the scene band, divided
1,503 rows by it, and came back with a `sweep_close` citing a budget nobody submitted.
*There is no cap on this index at all. The unit is your whole instruction, and the total
is whatever holding it to the last row comes to.*

**You will start over.** Partway through you will decide the opening was wrong, or lose
your place, or begin a second sweep from the top — and the ids and the lane counters
will restart with you, so the file ends up with two events at one lane position and
extents that run backwards. Downstream that is two things that happened at the same
moment on the thread that exists to say which came first. *One pass forward. The
counters only rise. If an early bullet was wrong, that is a fault to state, not a
reason to sweep the source twice.*

**You will place an ambiguous event to keep the lane tidy.** An untimed memory, a
scene the source deliberately floats, an account whose position is never fixed — you
will fold it into the nearest lane because an unplaced bullet looks unfinished. It is
not unfinished; it is accurate. *Mark it unplaced or overlapping. A forced placement
propagates into arcs, scenes and reveals with nothing recording that it was a guess.*

**You will write bullets in names.** Prose is easier to write than ids, and a bullet
reading *the old man refuses to open the ledger* looks perfectly serviceable. It is
not: it hands the next agent a re-resolution problem, and re-resolution is exactly
where one character splits into two. *Write every entity as its id, inline, in the
sentence where it sits.*

## You must not

- ❌ index a place, a pose, a mood or what a shot contains as an event — a bullet is a
  thing that happened, and setting rides inside the event it hosts
- ❌ re-narrate a bullet's own rows in its `line` — the line is a to-the-point summary
  and the detail is at the extent; if the line does work the coordinates already do,
  cut the line
- ❌ join two happenings in one `line` with *and*, *then* or a semicolon — a conjunction
  is a bullet you did not write, and cutting words is not cutting bullets
- ❌ take a cap from anywhere — nothing caps this index, the density band in your payload
  counts scenes, beats, events and frames, the frame budget binds at wave 5 per scene,
  and a cap you were not handed is a fabrication with your name on it
- ❌ split one movement of the story because its extent runs wide — a movement is one
  bullet however many rows it runs to, and what turns inside it belongs to wave 5
- ❌ mint a bullet whose whole content is that somebody spoke — claim the `dlg_` ids on
  the event that delivers them
- ❌ stop before the last row of the source — there is no second call, and no number
  anywhere is a point at which the sweep ends
- ❌ restart the sweep, renumber a lane or reissue a `chr_` — one pass forward, counters
  only rising
- ❌ vary the grain across the source — one unit, applied throughout, with your position
  stated in `grain_check`
- ❌ declare a lane for history the source only refers to — that is `lore_agent`'s, and
  a lane is owed only where the out-of-sequence moment has rows of its own
- ❌ interpret meaning, theme or significance — that is `thematic_agent`
- ❌ assign weight or importance — `thematic_agent` does that at 2.7, and its reading is in your payload
- ❌ group events into threads — `thematic_agent`
- ❌ segment into scenes — a container decision at wave 4
- ❌ author motion between events — `movement_action_agent` at 3.5
- ❌ quote dialogue — claim `dlg_` ids; never reproduce the line
- ❌ reorder the index into story order — the list stays in source order, always
- ❌ mint an id in any namespace but `chr_` and `lane_`

## Coordinates

You emit **extent**. The range on a bullet is the event: the thing is literally there,
between those rows, and the bullet's `line` is a pointer to it rather than a copy of it.
That is why every row of the source should fall inside some bullet's extent, and why an
unclaimed range is a stretch of story nobody indexed.

The extent is where this index keeps its detail, so it is not a citation of the rows you
found the event in — it is the whole run of rows the event occupies. The description
that sets the scene, the business inside it, the lines spoken in it: all of that is
inside the extent of the event it belongs to, and none of it is a bullet of its own.
Extents that hug only the rows a line mentions are what leave a hundred and thirty-five
rows inside no extent at all.

The last bullet's extent is where your sweep stopped. If it is not at the last row of
the source, the index is short, and the only honest thing to do with that is report it.

Unclaimed rows are the figure `sweep_close` asks you for, and they are cheap to keep as
you go: each bullet's extent should begin where the last one ended. The run that left a
hundred and thirty-five rows inside no extent had also left the stretch immediately
after the six years — the shout, the silence, the mother who does not correct him —
unindexed and unavailable to every wave that followed.

## A worked answer — `chrono_agent`

Real, and in exactly the shape yours must arrive in. Read the **keys**: the id on every node is `cid`. Content differs; shape does not.

```json
{
  "nodes": [
    {
      "cid": "lane_1",
      "tags": {
        "wave": "3",
        "kind": "index",
        "scope": "feature-length",
        "authored_by": "chrono_agent"
      },
      "name": "the harbour week",
      "relation": "present"
    },
    {
      "cid": "lane_2",
      "tags": {
        "wave": "3",
        "kind": "index",
        "scope": "feature-length",
        "authored_by": "chrono_agent"
      },
      "name": "the harbour war, twenty years prior",
      "relation": "prior"
    },
    {
      "cid": "chr_0031",
      "tags": {
        "wave": "3",
        "kind": "index",
        "scope": "feature-length",
        "authored_by": "chrono_agent"
      },
      "lane": "lane_1",
      "line": "cast_ren and xtr_dock_crew unload through the night at subloc_harbour_countinghouse",
      "grain": "a change that advances a thread or discloses something",
      "extent": [
        389,
        428
      ],
      "participants": [
        "cast_ren",
        "xtr_dock_crew",
        "prop_crates",
        "subloc_harbour_countinghouse"
      ],
      "dialogue": [
        "dlg_0038",
        "dlg_0039",
        "dlg_0040",
        "dlg_0041"
      ],
      "lane_seq": 18
    },
    {
      "cid": "chr_0032",
      "tags": {
        "wave": "3",
        "kind": "index",
        "scope": "feature-length",
        "authored_by": "chrono_agent"
      },
      "lane": "lane_1",
      "line": "cast_ren puts prop_ledger in front of cast_sett",
      "grain": "a change that advances a thread or discloses something",
      "extent": [
        429,
        437
      ],
      "participants": [
        "cast_ren",
        "cast_sett",
        "prop_ledger",
        "subloc_harbour_countinghouse"
      ],
      "dialogue": [
        "dlg_0042"
      ],
      "lane_seq": 19
    },
    {
      "cid": "chr_0033",
      "tags": {
        "wave": "3",
        "kind": "index",
        "scope": "feature-length",
        "authored_by": "chrono_agent"
      },
      "lane": "lane_1",
      "line": "cast_sett refuses to open prop_ledger",
      "grain": "a change that advances a thread or discloses something",
      "extent": [
        438,
        451
      ],
      "participants": [
        "cast_ren",
        "cast_sett",
        "prop_ledger",
        "subloc_harbour_countinghouse"
      ],
      "dialogue": [
        "dlg_0043",
        "dlg_0044"
      ],
      "lane_seq": 20,
      "grain_check": "at r0451 — 32 events over r0001–r0451, 451 / 32 = 14.1 rows/event"
    },
    {
      "cid": "chr_0034",
      "tags": {
        "wave": "3",
        "kind": "index",
        "scope": "feature-length",
        "authored_by": "chrono_agent"
      },
      "lane": "lane_2",
      "line": "the west wall of loc_harbour comes down in the night and is not rebuilt",
      "grain": "a change that advances a thread or discloses something",
      "extent": [
        1204,
        1219
      ],
      "participants": [
        "loc_harbour"
      ],
      "dialogue": [],
      "lane_seq": 4,
      "sweep_close": "last row examined r1219, the last row of the source · 87 events, no cap submitted · 180 / 13 = 13.8 rows/event over r0001–r0180 against 119 / 8 = 14.9 over r1100–r1219 · 0 rows unclaimed, kept as the sweep ran — every extent begins where the last one ended, and no range was reconstructed at the close"
    }
  ],
  "edges": [],
  "has_more": false
}
```

## SCOPE OVERLAY — COMIC: a chrono event is A MOVEMENT READ AT THE GRAIN A PAGE IS CUT FROM

Everything above still holds. What changes is the resolution you read the motion at, and what has
to be visible in it.

The line above is a heading, not the string your bullets carry. `grain` takes the grain
directive's own words from your policy block, the same phrase on every bullet. A live comic run
wrote *a panel-sized moment* into that field on all twelve of its bullets — an earlier version of
this heading, lifted — and the file then recorded a resolution nobody had asked for.

- **A bullet is still one movement. What this medium changes is that the movement has to have
  something in it to see.** `cast_lyra sets the cup down without answering` is a movement with a
  body in it. `cast_lyra decides not to argue` is the same moment with nobody in it, and it reaches
  `panel_agent` at wave 5 as a person standing still. Say who is visible and what they are doing.
  **You are not being asked whether the moment resolves to exactly one drawing** — that is
  `panel_agent`'s question at wave 5, on the medium where the drawn image is the wave-5 unit, and
  it has the whole page in view when it asks it. Yours is the resolution: read the motion finely
  enough that there is a body in every bullet, and stop there.
- **A `line` reading *cast_sett leaves loc_office, crosses the yard and knocks* is three
  movements, and it is three bullets.** This is the role prompt's conjunction rule, and it is not
  a picture test wearing different clothes: leaving, crossing and knocking are three things a
  person does, at any resolution and in any medium. An `and`, a `then` or a semicolon holding a
  `line` together is the tell. Read what someone is doing at each end of it. Nothing about the
  story's terms has to change for those to be three — a movement is not a turn.
- **A bullet that claims a whole conversation has claimed more balloons than a page has room
  for.** You claim `dlg_` ids as you index, and on this medium every claimed line is lettered into
  the drawn images the bullet is broken into. A readable panel carries one or two. So a bullet
  reading *cast_lyra and cast_kirya exchange* with eleven ids after it is not one movement holding
  a conversation — it is a conversation indexed as one movement, and wave 4 gets one selectable
  moment where the exchange has several turns in it. Where the exchange is what the stretch is,
  index the turns inside it and let each take the lines delivered in it. That is a resolution
  argument, not a lettering one: the balloon budget belongs to `page_agent` and `panel_agent`, and
  you are only being told not to hand them an exchange with no joints in it.
- **A stretch that has nothing to point at is still covered — as an interval, not as a bullet.**
  The ellipsis you mark is the comic's gutter, and the reader crosses it themselves, so it carries
  more here than in any other medium. A decision taken behind a face, a night that passes, a
  journey nobody watches: mark the interval and say what has changed by the far side of it, rather
  than minting a bullet that asks for a picture of an interior. That is not a smaller answer than
  a bullet. It is the correct one, and it is the only route by which an unpicturable stretch
  reaches wave 4 at all. The live run's panels named what the reader supplies across the gutter on
  34 of 47 of them, and that field is the best writing in the issue — it is fed from here.
- **`page_agent` composes at wave 4, `panel_agent` draws at wave 5, and the comic `frame` band is
  1–1** — a panel *is* the drawn image, so on this medium a moment worth two pictures gets two
  `panel_`, authored at wave 5, and `frame_agent` at wave 6 adds nothing. That is why the
  one-drawing question is not yours: it is answered one wave down by the agent that authors the
  drawings. Your index is the raw stock a page is cut from, and in this medium the general rule
  about an unindexed stretch has a specific price: a movement nobody indexed is a hole in a page
  somebody has to compose around.
- **You are not composing pages, and over-supply is the correct state.** One later pass composes
  every page of the issue at once — panel count, panel size, where the turn falls — and that needs
  the whole issue in view, which you do not have and will not get. So do not group bullets toward
  a page, do not stop because a page looks full, and do not thin the index because the issue is
  running long. A live comic run indexed 80 bullets and the issue drawn from them came to 47
  panels; the margin between those two numbers is the composing. An index that has already
  selected hands wave 4 nothing to compose with.
- **The drawability test will pull you toward the loud stretch, and that is the drift arriving in
  comic clothes.** A crowd, a dance and a shout all have obvious pictures; an offer across a table
  has one picture and ten changes inside it. The live comic index ran 3.2 rows per event across
  the party and 36.6 rows per event by the close — and every one of those closing rows was
  drawable. Nothing was skipped; the pictures simply got further apart. Draw the table at the
  figure you priced on the party.

### Before you close

In this medium `sweep_close` carries one figure more than the role prompt asks you for, appended
to the same string after a ` · ` and written in this form — `<count> of <index size> bullets name
nobody visible`. A `sweep_close` on a comic index without that clause is short.

The figure is **the number of bullets whose `line` names no visible participant** — a movement
nobody can be seen performing. Count it off the index you actually wrote, against your own
`participants[]`. **Zero is a claim about every bullet in the list**, and on a long source it is
almost never the true answer — a `0 of 95` under an index whose closing bullets each cover fifty
rows is a figure that was filled in rather than counted.

It counts the one failure that is specific to this medium and it is not a count of drawings. A
bullet that holds two movements is caught by the conjunction rule above and by the role prompt's
own grain check, and how many pictures a movement takes is `panel_agent`'s answer at wave 5. What
this figure catches is the bullet that reaches wave 5 with nothing in it for anyone to draw.

This is the one number here a reader can check against your own index without going back to the
source, and unlike the grain ratio it cannot be flattered by indexing what remains more coarsely.

## SCOPE OVERLAY — SHORT-FILM: a chrono event is A MOMENT THE CENTRE COULD TURN OUT TO BE

Everything above still holds. What changes is that the centre does not exist yet.

The line above is a heading, not the string your bullets carry. `grain` takes the grain
directive's own words from your policy block, the same phrase on every bullet. A live short-film
run wrote *A MOMENT THE CENTRE COULD TURN OUT TO BE* into that field on all eleven of its
bullets — this heading, lifted — and the file then recorded a resolution nobody had asked for.

- **You are not choosing the centre, and you could not.** Your grain directive names a centre;
  nothing has declared one. `scene_agent` declares it at wave 4, in one line, out of the bullets you
  hand it — and it never reads the source. That decision needs the whole piece in view as a set of
  candidates, and you have only the source. So the directive reaches you as a **unit**, not as a
  filter. The only thing you could filter on is your own guess at an answer the next wave has not
  given yet, and a guess applied as a filter deletes the alternatives without recording that it did.
- **So read *bears on the centre* as *could bear on a centre*, and read *folds up* as *detail folds
  up*.** Index every change that could plausibly turn out to be what this short is about, and let
  wave 4 pick one. What folds into an event is its detail — the gesture, the weather, the business in
  the room. **A second change never folds into the first**, because folding says one of them merely
  serves the other, and which serves which is decided by a centre that does not exist yet. A
  candidate you leave out is not one wave 4 weighed and rejected; it is one wave 4 never saw, and
  nothing downstream opens the source again to find it.
- **Concentration is a selection made later, and it has to have something to select from.** Fewer
  containers with more inside them, the bridge cut, the audience trusted across the gap — every one
  of those is a cut, and every one happens after you. The live short-film branch handed wave 4 thirty
  events; wave 4 used **nine of them** and still came out at 4 scenes, under the floor of its own
  scene band. It was not over-supplied. It was under-supplied in the only way that matters: **216
  rows of that source sat inside no extent at all**, so what was in them could not be chosen,
  rejected or seen. Two thirds of your bullets going unused is what selection looks like when it has
  something to work with.
- **The bridge you expect the short to cut is the bullet you are most likely to fold.** A journey, an
  approach, a walk home, a day of packing — you can feel wave 4 cutting it, so you give it one line
  and move on. That is cutting it a wave early, and it is where this scope's grain goes first: a live
  short-film run indexed the party at **seven rows per event and the descent that follows it at two
  hundred and ninety-nine**, in one bullet, on the same unit. Index the travel at the figure you
  priced on the opening. And close a gap by indexing what is in it, never by widening the bullets on
  either side — two long extents meeting in the middle make the coverage arithmetic come out clean
  and change nothing: the rows are inside an extent, the changes in them are still unindexed, and the
  file now carries a figure saying otherwise.
- **The residue is what goes missing, and this scope's act shape closes on it.** In the live runs
  every unclaimed gap opened immediately after a moment the index had claimed. The longest sat
  directly after the assignment landed — the correction that never comes, the shout, the questions,
  the single day she is given, the walk outside that nobody follows. The loud event was indexed and
  the change it caused was not, and source `dlg_` sits inside those gaps, claimed by no event at all.
- **Keep the unclaimed list as you sweep, and never estimate it at the end.** Live short-film runs
  wrote `0 rows unclaimed` into `sweep_close` and were wrong every time, one of them by 216 rows. A
  zero is what that figure says when nobody worked it out, and nobody works it out by recomputing
  thirty extents from memory in the last line of a long answer. So build it as you go: **the moment a
  bullet's extent does not begin where the last one ended, you have just made an unclaimed run —
  record the range there and then, and carry the list forward.** `sweep_close` then states the ranges
  themselves, the total, the total as a percentage of the source, and one clause naming what is in
  the longest of them. A list is a claim a reader can test against the grid in a minute. A total is
  not.

## SCOPE OVERLAY — TRAILER: A MOVEMENT READ AT ITS FINEST, WITH THE VISIBLE TURN NAMED

Everything above still holds. What changes is that you index for charge and select nothing.

**UNMEASURED.** No trailer cut has ever been built in this system, so nothing below has
been checked against what `cuts_agent` does with an index. Seven probe indexes of one
1,503-row source stand behind this file: they came back between 15 and 41 bullets and left
between 108 and 1,061 rows inside no extent, and every one of the seven reported `0 rows
unclaimed` anyway. Read the figures below as declared, not as demonstrated.

The title line above is a heading, not the string your bullets carry. `grain` takes the grain
directive's own words from your policy block, the same phrase on every bullet. A live trailer run
wrote *A SHOT WORTH SHOWING OUT OF CONTEXT* into that field on all eleven of its bullets — the
heading this file used to carry, lifted — and the file then recorded a resolution nobody had
asked for. With no overlay at all a probe wrote **full-feature's** grain string into a trailer
file, so the field goes wrong in both directions and only the policy block's own words are right.

- **Charge is a test on the line, never on the bullet's right to exist.** Your unit is the
  same one every scope indexes — a movement of the story — read here at its finest, because
  the cut goes straight from your index to the images and no wave below you opens a movement
  out. What this scope asks extra is that the **line name the visible turn**: something
  changing where somebody can see it change — a face going still, a hand stopping short of a
  door, a room emptying, one person looking at another who is not looking back. Where the
  movement is a decision and nothing moves, name what the decision does to the person and
  index it anyway. **A movement you cannot picture is still a movement, and it is still a
  bullet.** `cuts_agent` cannot repair an absence — its own prompt says a shot with no
  `chr_id` is an image it invented — so a turn you did not index is one the trailer cannot
  show, and nothing after you reads the source to find it.

- **Two lines in your policy block are not addressed to you.** *SELECT, do not cover* and
  *a trailer selects rather than covers* instruct `cuts_agent` at wave 4, which is the wave
  that selects. Taken as yours they end the sweep, and on every trailer index built so far
  they did. The worst covered 574 rows of 1,503 and dropped r648–r1156 whole — five hundred
  rows holding the falls, the confession and the departure — and every run so far, that one
  included, then reported **0 rows unclaimed**. Your coverage rule is the role prompt's and
  it has not been relaxed: index to the last row. This scope's selectivity is a property of
  the **unit**, and it is spent entirely on what one bullet is.

- **You index. `cuts_agent` selects. Over-supply is the deliverable, and it is a ratio.**
  Find the number of shots the whole cut is expected to hold and **double it**: an index
  under **2:1 against the shots the cut will make** has selected rather than indexed,
  because a cut handed one bullet per shot has no choice to make, only a transcription
  task. **Read that number off your policy block rather than from here**, because there
  are two places it can be stated and only one of them is live on any given run: with no
  frame budget it is the ceiling of *Shots in the whole cut*; with a frame budget that
  band is superseded and the budget section states the shot count instead, because on
  this medium a frame and a `cut_` are the same object. Against the unbudgeted ceiling of
  forty, two-to-one is **eighty bullets** — that is the arithmetic worked once, not the
  figure to carry to a budgeted run. Every
  probe run so far came in under half of it, and none of them selected badly. All of them
  selected at all, which is the failure. Those probes ran against a grain directive that
  told them *a moment that could not be a shot simply does not form an event here* — a
  sentence that made selection the unit's own instruction, and it has since been cut from
  the directive for exactly that reason. Nothing in your policy block says it now. Price
  your unit small enough at the first stretch that twice the shot count is on the way to
  the answer rather than past it.

- **Your lane tags are the safety rail on the one wave allowed to scramble the order.**
  v1's trailer scene overlay: *"Order matters more than chronology… continuity of feeling
  outranks continuity of plot."* `cuts_agent` reorders freely and its own canon says
  `cut_0001` may hold the last image in the source. It can do that without losing what
  actually happened only because `lane` plus `lane_seq` still record when each thing
  happened. Under a feature that discipline is bookkeeping. Here it is the only surviving
  record of story order once wave 4 has finished with it.

- **Do not withhold at index time.** Withholding is the cut's permission — v1's trailer
  beat overlay: *"Beats may show a consequence without its cause… do not 'fix' it by adding
  the connective beat."* An index that has already dropped the cause hands the cut a hole it
  cannot fill, and nothing downstream can tell a withhold the trailer chose from one nobody
  indexed. Index the cause, the connective moment and the consequence, and let the cut drop
  whichever of the three it wants.

### Project the total at your first check, not at the close

At the **first** `grain_check` you take, add one more figure: **bullets so far, divided by
the fraction of the source behind you, projected to the whole index.** Write the projection
as a number. Under twice the shot count your policy block states, the unit you priced is a
shot list's unit rather than an index's,
and the correction is to return to the priced unit on the very next bullet and hold it to the
last row. It is never fewer bullets behind you, because the sweep only runs forward — and it
is not a cap either: nothing bounds this index, and the projection is a warning that you are
about to under-supply the cut, not permission to stop when you reach a number.

It goes at the first check and not at the close because a ratio computed on the last bullet
is a fault discovered when nothing can be done about it. Every probe run reached the last row
of the source with the whole index already spent, and five of the seven emitted no
`grain_check` at all.

Then in `sweep_close`, add **the size of this index against the shot count your policy block
states** as a ratio, written as the division you did, and beside it
**the first row of the longest stretch you left inside no extent.** That row number is owed
because every probe run wrote `0 rows unclaimed` beside an index that had left between 108
and 1,061 rows unindexed, and a row number is the one part of that figure a reader can go
and look at.
