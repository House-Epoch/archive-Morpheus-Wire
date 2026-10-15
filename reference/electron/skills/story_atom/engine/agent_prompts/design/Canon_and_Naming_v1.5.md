---
aliases: [canon, naming, ids, guids, tags, Canon and Naming v1.5, id grammar]
tags: [type/convention, project/story-atom, area/architecture, plan/v1.5]
created: 2026-08-08
updated: 2026-08-08
---
# Canon and Naming v1.5

One id grammar, one tag vocabulary, one set of rules for how agents talk to each other. 🔖

> [!abstract] Why this is a document and not a footnote
> Every agent in v1.5 writes in ids and reads registries whole. The id **is** the communication protocol. If two agents disagree about how an id is formed, they are not talking to each other — they are producing two graphs that happen to share a folder.

---

## 1 · Two identities per node

| | `guid` | `cid` — canonical id |
|---|---|---|
| Form | UUIDv7 | `cast_ren` |
| Owner | the store | the declaring agent |
| Changes | **never** | on rename, with history kept |
| Appears in a prompt | **never** | always |
| Primary key | yes | no |
| Unique across | everything | one project, one namespace |

The split exists because the two jobs conflict. Agents need a **short readable handle** — a frame citing `cast_ren prop_ledger dlg_0042` is compact, legible and cache-friendly. The store needs an identity that survives a person renaming Ren to Wren, and that does not collide across projects.

> [!important] Renaming must not break pointers
> Change the name and the `cid` re-slugs, the `guid` holds, and `cid_history[]` records the old handle so stored prose written in the old id still rehydrates. Without this, [[assistant_agent]]'s first edit breaks the graph.

**Never** in that table is a claim about the node, not about a row. [[Architecture v1.5]] settled on versioned nodes, which puts the primary key of a one-row-per-version table on the thing that is supposed to be immutable. The guid stays on the live version and a superseded row is re-stamped as it is archived, so a lookup by guid always lands on the living node and the rule holds as written for everything that reads it. The argument is in [[Architecture v1.5]].

---

## 2 · The `cid` grammar

Three forms, and which one applies is a property of the namespace, not a choice.

```
<prefix>_<slug>                 named       cast_ren · loc_harbour · thm_ledger_debt
<prefix>_<NNNN>                 ordinal     dlg_0042 · chr_0117 · scene_0012
<prefix>_<owner>_<slug>         owned       state_ren_after_the_wall · mode_lantern_broken
<prefix>_<owner cid>_<NNNN>     owned       frame_scene_0012_0001 · mov_chr_0031_0001
                                sequence
```

The fourth line is not a fourth form. **An owned sequence is an owned id whose slug is a position rather than a name**, and what tells the two apart is that the namespace declares an order — `state_ren_after_the_wall` names a moment and is ordered by nothing, `frame_scene_0012_0001` names the first picture of a scene. One distinction, declared once per namespace, rather than two shapes a writer has to choose between.

> [!danger] A global ordinal cannot be minted by blind parallel calls
> This is the correction the fourth line exists for, and it cost a live run to learn. Fourteen `frame_agent` calls run at once, one per scene, and each of them minted `frame_0001, frame_0002…` from its own local counter because **none of them can see its siblings**. The store correctly read each re-used cid as a new version of that node, so every call's frames superseded the last call's. **212 frames emitted, 70 in the graph, `frame_0001` written eleven times, every call reporting `problems: []`.** `beat_` and `mov_` were losing work the same way at the same time.
>
> The rule *one lens owns one namespace, so a parallel wave is safe with nothing to reconcile* was never wrong and was never sufficient. **One agent name owns the namespace; a fan-out puts dozens of blind instances of that agent into it at once.** No allocation mechanism existed, and no amount of instruction can supply one — a call that cannot see the others cannot be told what they have counted to.
>
> So identity is scoped to the thing the call **does** know: its own target. `frame_scene_0012_0001` is an id no other call in the fan-out can reach, because no other call was handed `scene_0012`. And the datum that was lost — where the node sits in the delivered piece — moves to a field, `delivery_order`, because it was never something a blind call could put in an id.
>
> A second rule followed, because owner-scoping makes the collision rare rather than impossible. **A same-run collision is now refused, not versioned.** Where a second call of one fan-out mints an id a sibling already wrote, the node is kept verbatim in the recorded output, does not reach the graph, and **its edges are held back with it**. Nothing is renamed, suffixed or merged — a suffix would be the mechanical layer deciding which of two calls meant which node, which is the judgment constraint 1 exists to forbid — and the call that lost is told, in the sentence it never got before. Refusal rather than versioning is the choice that matters: a superseded node is a silent deletion, and a refused one is a report.

The rule now has a live result behind it. Over a 1,503-row episode rendered to three media, **every id in the graph validates clean and the six owned sequences hold no bare ordinal between them** — 515 `frame_`, 568 `dlgx_`, 465 `evt_`, 240 `mov_`, 128 `beat_`, 47 `panel_`, and not one collision among them. The one namespace that did collide is `subloc_`, argued under **Owned** below.

### Named — entities that have a name in the source

`aes_` `vis_` `cul_` `spc_` `fac_` `cast_` `xtr_` `crd_` `loc_` `prop_` `thm_` `lore_` `nar_` `ke_` `cfl_` `arc_`

Slug rules:

- lowercase ASCII only, `[a-z0-9_]`, words separated by underscores
- derived from the entity's `name` at declaration, **once, then frozen**
- articles, honorifics and titles dropped — *the Harbour Office* → `harbour_office`
- forty characters is the practical ceiling; truncate at a word boundary
- never a bare number as a disambiguator

**Collisions disambiguate by meaning, never by counter.** Two characters called Ren become `cast_ren_harbourmaster` and `cast_ren_smith`, not `cast_ren_1` and `cast_ren_2`. A counter tells a later agent nothing and makes every downstream reference unreadable.

That rule is about **intent**, which is why it is stated here and enforced nowhere. `xtr_news_reporter_1` is a legitimate handle, because an anonymous walk-on's name genuinely is *News Reporter 1*; what the rule forbids is reaching for a number when two meanings need separating. A slug that is nothing but digits is reported and nothing strips one, and nothing renames `cast_ren_1` — code cannot see which of the two an id is, and guessing wrong silently would be worse than either.

### Ordinal — items in a sequence one call mints whole

`dlg_` `chr_` `lane_` `rel_` `scene_` `cut_` `page_` `vw_`

- zero-padded to **four digits**, extended to five if a project exceeds 9,999 — with one declared exception, `lane_`, argued below
- assigned in **source order** for source-derived sequences — `dlg_`, `chr_`, `lane_`, `rel_`, `vw_`
- assigned in **delivery order** for cut-derived sequences — `scene_`, `cut_`, `page_`
- **never reused.** A deleted `dlg_0042` leaves a hole; the hole is information

**Every namespace left on that list is minted by an agent whose fan-out is `none`** — one call, the whole piece in view, a counter nothing else is counting. That is not a coincidence and it is now the entry condition: a bare ordinal is legible only where one call owns the whole sequence. `mov_`, `dlgx_`, `beat_`, `evt_`, `panel_` and `frame_` were on this list and are owned sequences now, because every one of them is minted inside a fan-out.

The entry condition is worth stating as something a person can **check** rather than as a principle to be held in mind, because that is what it has become: read the eight ordinals against [[Agent Roster v1.5]] and every one of them belongs to an agent whose fan-out is `none`, with no exceptions and nothing to argue about. Read it the other way and one row fails — `subloc_` is the only namespace in §6 minted inside a fan-out that is not an owned sequence, and it is the only one that lost work on the live run. The invariant found the fault before anyone went looking for it, which is the whole reason to write a rule in a shape that can be read off the table.

> [!important] `frame_` is delivered in one order across the whole piece and **numbered inside its chunk**
> This used to say that `frame_` was an ordinal in delivery order across the whole piece, and it was the sentence that cost the run. Delivery order across the whole piece is a fact about the finished cut; `frame_agent` is fourteen calls, each holding one scene, and not one of them can see the piece. The instruction was unfollowable, so the fourteen calls each answered it locally and all fourteen wrote `frame_0001`.
>
> The two claims are now carried by two things. **Identity** is `frame_` + the chunk's id + the frame's zero-padded place inside that chunk: `frame_scene_0012_0003`. **Order** is `delivery_order` on the node. Within one event the frames still sit **consecutively**, in the order the viewer meets them — the establishing wide, then the detail, then the reaction, if that is the coverage chosen.
>
> Reading the piece in order needs neither an extra pass nor the field: the chunk id is a zero-padded ordinal in delivery order and the position inside it is zero-padded too, so **sorting the frame ids as text is the delivery walk**. That is what `store.query.registry` does, and it is why the field is the authored record rather than the sort key — the id is always present and always well-ordered; a field one agent wrote oddly would silently reorder the piece.
>
> This is not tidiness. [[state_tracker_agent]] and the other three wave-7 lenses read a chunk's frames in delivery order and check continuity along that walk; an ill-defined order inside an event does not make them fail, it makes them **report clean against an arbitrary sequence**, which is the one failure mode worse than not checking. Under comic and trailer nothing changes, because a `panel_` and a `cut_` shot are each one picture.
>
> The live run is also what confirms why §6 names `frame_`'s owner as *the scope's wave-4 container* rather than naming a namespace. One project rendered to three media put `frame_scene_0005_0001` and `frame_page_0001_0001` in the same namespace, from the same agent, on the same graph. A table that wrote `scene_` in that column would have been right for one medium and silently wrong for two, and `frame_` is the only row where the owner is a property of the run instead of a property of the table.

`lane_` and `vw_` were absent from these lists while sitting in §6's registry as ordinals — a namespace that the grammar section did not know was ordinal is a namespace nothing in the grammar section governs. Both are source-ordered: a `lane_` is a thread of time read off the same pass that numbers `chr_`, and a `vw_` carries the number of the `chr_` it re-reads, which at wave 3 is source order. §6 states `vw_`'s form as *keyed to `chr_`*, which names what it inherits rather than the order it inherits, and the order it inherits is this one.

> [!important] `lane_` is unpadded, and what settled it was moving padding off the form and onto the namespace
> This was an open conflict for as long as the grammar was prose. This section said ordinals are zero-padded to four digits; §6 listed `lane_` as an ordinal; and every worked example ever written for it — in [[chrono_agent]]'s note, in its role prompt, in [[beat_agent]] and in [[scene_agent]] — wrote `lane_1` and `lane_2`, with [[chrono_agent]]'s own canon block giving the form as *ordinal, **declared with a name*** against `chr_`'s *ordinal · source — zero-padded to four*. Nothing said which side won. That was tolerable while the grammar was prose, and stopped being tolerable the moment it became executable: every lane id the role prompts instructed an agent to mint would be an id the validator flagged, forever, with neither side permitted to correct the other.
>
> **The code settled it, and it settled it by finding a third answer rather than choosing a side.** The grammar did not grow a fourth form and the five files of examples were not rewritten. Padding moved from being a property of the **ordinal form** to being a property of the **namespace**, declared once per prefix; `lane_` is the one ordinal declared unpadded, and minting and validation both read that declaration. `lane_1` is what an agent is told to write, what gets minted, and what validates clean.
>
> That is the right shape because padding never had a general reason to be general. It exists so that ids sort correctly as text, which is what lets a registry be read in order without anyone parsing it. A piece has two or three lanes — **there is no sort to protect** — and a lane is only ever legible through the name declared beside it, because `[2]` is uninterpretable three waves downstream. The rule **lanes are named, never numbered** was the real constraint all along, and four zeros in front of the number would have dressed a handle up as a sort key it is not. The live episode wrote one lane, and wrote it `lane_1`.

Zero-padding is not cosmetic, and that is precisely why the exception had to be **declared** rather than tolerated: the padding exists so ids sort correctly as text, so a namespace with no sort to protect gains nothing from it and loses legibility to it.

**Event order is a third ordering, not a synonym for either of the others.** An authored line is not in the source, so it has no source position of its own. Delivery order cannot be assigned to it either, because [[dlgx_agent]] runs at wave 3.2 and containers do not exist until wave 4 — there is nothing yet to be delivered in. What a `dlgx_` does have is the event it is spoken inside, so it is ordered by the `chr_` its line attaches to, which at wave 3 is source order. A later wave re-orders those lines by **pointing at** them rather than by renumbering them.

Event order is now **the structure of the id rather than a number the agent arrives at**: the owner of a `dlgx_` is that `chr_`, so `dlgx_chr_0031_0002` sorts after `dlgx_chr_0031_0001` and both sort after everything in `chr_0030` with nothing counted globally. That is also what makes it mintable at all — [[dlgx_agent]] fans out one call per exchange, and a global count was a count every one of those calls arrived at alone.

### Owned — a node that belongs to exactly one parent

`state_` (a `cast_`) · `age_` (a `cast_`) · `mode_` (a `prop_`) · `subloc_` (a `loc_`)

> [!important] This kills a whole failure class by construction
> v1 had to state repeatedly that *a `state_id` belongs to one character* — `state_ren_after_the_wall` on the wrong person is invalid however well the moment fits, and models made the mistake readily. Under owner-scoping the id is `state_ren_after_the_wall`, and assigning it to `cast_sett` is **self-evidently wrong on sight.** No validator, no check — the convention does it.

The owner segment is the parent's slug without its prefix. `cast_ren` + `after_the_wall` → `state_ren_after_the_wall`. Every parent in this section is a **named** namespace, which is why dropping the prefix still identifies it; the owned sequences one section down keep their parent's prefix, and the reason is written there.

> [!note] The owned slug is still governed by the owning namespace
> This section fixes the **form** and nothing else. What may go in the slug is the owner agent's rule, and for `state_` that rule is narrow: the slug names the **moment**, never the garment — `state_ren_after_the_wall`, not `state_ren_oilskin`. See [[states_agent]]. Every worked example here is written to that rule so the canonical example is not itself a violation of the rule it illustrates; the same care is owed to `mode_`, `age_` and `subloc_`.

> [!warning] The form is unambiguous to write and ambiguous to read
> `state_ren_smith_after_the_wall` splits as owner `ren` / slug `smith_after_the_wall`, or as owner `ren_smith` / slug `after_the_wall`. **Nothing in the string decides which.** The moment a parent slug carries an underscore, the owned form stops describing itself.

This is not a corner. The collision rule under **Named** puts it on the main path: collisions disambiguate **by meaning**, which is exactly what produces `cast_ren_harbourmaster` and `cast_ren_smith`. A multi-word parent slug is the ordinary output of the ordinary rule, not an oddity that better naming would have avoided.

So: **reading an owned id back into its parts requires the set of declared parent slugs, and the longest matching parent wins.** Hand the cast registry over and `state_ren_smith_after_the_wall` resolves to `cast_ren_smith` + `after_the_wall` with no guess left in it. Without the registry the only split available is at the first underscore, which is right for `state_ren_after_the_wall` and quietly wrong for the other one.

What this does **not** change:

- **Minting is untouched.** The id is still the parent's slug without its prefix, then the node's own slug. Nothing is re-delimited or padded to make the split mechanical — an id that parsed easily and read badly would be the wrong trade for a form whose whole purpose is being obvious on sight.
- **An id that cannot be split is still an id.** It is stored and rehydrated exactly as written. Failing to read a structure is never licence to touch a string; §3's *stays visible as written* is the same rule one level down.

The consequence worth stating: **an owned id is a pointer that resolves only against a registry.** It is legible to a person immediately and legible to a machine only with the roster in hand — which is another reason registries are handed over **in full** rather than sampled. Hold half the cast and you can split half the states, and the half you get wrong you get wrong silently.

> [!warning] The live run measured the cost of reading owned ids without the roster, and it is most of the row
> The episode's graph holds 72 owned ids across `age_`, `mode_`, `state_` and `subloc_`. Split at the first underscore, with no registry, **39 of them name a parent that no node declares.** Split against the declared parent slugs, **9 do.** So thirty of the thirty-nine were never broken: `mode_lantern_globes_lit` under `prop_lantern_globes`, `age_elderly_dancer_elder` under `cast_elderly_dancer` — correct at both ends and unreadable only in the middle. This is the warning above, priced. A multi-word parent is not a corner case; it is what the collision rule produces on an ordinary cast list.
>
> The consequence for anything that reports on ids: **an instrument that reads owned ids without the roster over-reports by a factor of four**, and it over-reports in the most alarming category it has. The recording pass in `storyatom/diagnose` currently splits without the roster and so carries that inflation in its orphan row, even though it already holds every declared id in the run. Handing those slugs to the split is available and not yet done. Until it is, the row is read with this paragraph beside it — which is the wrong way round, and is recorded here as open rather than described as intended.

Of the nine that survive the roster, four are one fault and five are another. Four abbreviate the parent: `cast_lyron_alsire` written as the owner segment `lyron`, giving an `age_` and three `state_` ids that point at a `cast_lyron` nobody declared. Truncating the owner segment is the single edit that turns a legible pointer into a dangling one, and it belongs to [[cast_agent]] and [[states_agent]] to state in their own slug rules. The other five are the whole of `subloc_`.

> [!danger] `subloc_` is owner-scoped in form and was overwritten anyway — the open fault in this section
> §6 below used to close its argument with *`arc_` and `subloc_` are also minted in fan-outs and were never exposed — one is named and the other already owned.* The first half holds. The second was wrong, and the live run is where it showed: [[location_agent]] emitted ten sub-locations and five reached the graph. The five that did not were **refused as same-run collisions, with their edges held back** — which is the improvement working exactly as designed, and is why this is a recorded loss instead of a silent one.
>
> Being owned was not enough, because owner-scoping answers a question this fan-out does not ask. `frame_`'s protection is that **no other call was handed `scene_0012`**. [[location_agent]] runs a roster call and then one call per location, and the roster call declares every location *together with its sub-locations*, so the roster and the per-location call are handed the same unit deliberately. Two calls of one fan-out then mint the same id, correctly, from the same reading. Scoping to the owner cannot separate them when the owner is genuinely shared.
>
> The id form did not hold either. All ten were minted as `subloc_sunroot_shelf`, `subloc_dance_terrace` — **the sub-location's own name with no owner segment at all.** Read back, each names a `loc_sunroot` or `loc_dance` that nothing declares, while the real parents are `loc_forest_trail` and `loc_high_forest`. Every one passes validation, because an owned id need only carry an owner segment and a slug and no string can know that *sunroot* is not a location. This is the one place where the convention that kills a failure class **by sight** has nothing to see: `state_ren_after_the_wall` on `cast_sett` is obvious on the page, and a sub-location named after itself is not.
>
> The example this document carried did not help. §6 listed `subloc_harbour_office` beside a `loc_harbour`, while the slug rules above turn *the Harbour Office* into `harbour_office` — so the canonical example of an owned id read equally well as a place simply named for itself, which is the exact fault. It is now `subloc_harbour_counting_house`, where the owner segment cannot be mistaken for part of the name.
>
> The two ends are separate and only one of them is a wording problem. The id form is [[location_agent]]'s to fix — the owner segment is the `loc_` slug, always, and its worked example should carry a two-word parent so the rule is demonstrated rather than asserted. The overlap is not fixable in wording at all: no sentence lets a roster call and a per-unit call agree on what they may mint. Either the roster stops declaring sub-locations, or `subloc_` becomes an owned sequence like the six below and gives up naming its rooms. **This document does not settle that**, because it is a decision about what the roster call is for, and settling it here would be transcribing a preference as though it were built.

---

### Owned sequence — a position inside one parent

`mov_` (a `chr_`) · `dlgx_` (a `chr_`) · `beat_` (a `scene_`) · `evt_` (a `beat_`) · `panel_` (a `page_`) · `frame_` (the scope's wave-4 container)

Every one of these is minted **inside a fan-out**, and every one of them is owned by the unit the minting call was handed. The form:

```
frame_ + scene_0012 + _0001   →  frame_scene_0012_0001
evt_   + beat_scene_0012_0003 + _0001  →  evt_beat_scene_0012_0003_0001
```

- the owner segment is the parent's **whole cid, prefix included**
- the node's own slug is its zero-padded position **inside that parent**, from 0001
- the count **restarts** in each parent — that is the point, not a concession
- a position is never reused; a deleted one leaves a hole and the hole is information

> [!note] Why the owner keeps its prefix here and drops it under **Owned**
> `state_ren_after_the_wall` drops it because `ren` is a word that identifies its owner on sight. An ordinal parent's slug is a bare number, and `frame_0002_0001` reads as belonging to `frame_0002` while `mov_0002_0001`, `beat_0002_0001` and `panel_0002_0001` would be four different owners wearing one segment. The whole safety property of owner-scoping is that **the owner is obvious in the string**, and a bare number is not an owner.

> [!important] Delivery order is a field, because it is not something a fan-out call can know
> `delivery_order` is an integer on `beat_`, `evt_`, `panel_` and `frame_`: where this node sits in its owner's delivered sequence, from 1. Identity answers *which authored object is this*; order answers *where is it delivered*. They were the same datum and they cannot be — a call handed one scene can count inside that scene and cannot know what the thirteen scenes beside it have written.
>
> **The field restarts in each owner, exactly as the position in the id does.** The live run's `frame_scene_0005_0001` carries `delivery_order: 1`, not its eightieth place in the cut. This is worth stating because it is the one place the correction can be misread as half-applied: a field that claimed to hold the piece-wide number would be the same unfollowable instruction moved off the id and onto a column, asked of the same blind call, and it would fail the same way — quietly, because a wrong integer looks exactly like a right one. The piece-wide walk is not stored anywhere and does not need to be; it is what sorting the ids produces.
>
> `mov_` and `dlgx_` carry **no** such field and must not grow one. Both are source- and event-ordered, both hang off the source-ordered `chr_`, and both are authored before wave 4 — there is no cut yet to be delivered in.

## 3 · Writing ids inline

Prose written by an agent carries ids **bare in the running text** — no brackets, no backticks, no markup.

```
cast_sett refuses to open prop_ledger · dlg_0014 dlg_0015
```

- ids sit in the sentence where the entity sits grammatically
- a trailing ` · ` list carries ids **referenced but not grammatically present** — the lines delivered here, the props on the table
- coordinates go last, in parentheses: `(r0456–r0470)`

**Rehydration is longest-match.** `cast_ren` is a prefix of `cast_ren_smith`, so the watcher must match the longest valid `cid` at each position. An id that does not resolve **stays visible as written** — never guessed at, never removed. See [[Pipeline v1.5]].

This is [[Context Assembly v1.5|read full, write pointer]] applied to prose itself: the text is compact and machine-traversable while it is being worked on, and reads as ordinary English after the watcher runs.

---

## 4 · Tags

Tags are a **closed vocabulary** for filtering and grouping. Fields are data.

> The test: if the value comes from a fixed list and you would ever want to query by it, it is a tag.

| Tag | Values |
|---|---|
| `wave/` | `1` `2` `2.5` `3` `3.2` `3.5` `4` `5` `6` `7` `8` |
| `kind/` | `declare` `extract` `index` `interpret` `compose` `judge` `render` `edit` |
| `scope/` | `full-feature` `feature-length` `short-film` `comic` `trailer` — only on scope-sensitive nodes |
| `attested/` | `stated` `implied` `required` |
| `dress_source/` | `stated` `cultural` `factional` |
| `tier/` | `cast` `extra` `crowd` |
| `freedom/` | `balanced` `creative` |
| `grain/` | the `event_grain_directive` this index was taken at |
| `lane/` | a `lane_` id |
| `authored_by/` | the agent that wrote the node |
| `locked/` | `true` where a human edited the field |

> [!warning] A tag never filters
> `attested/implied` and `dress_source/cultural` record **how a claim was reached**. Nothing is scored, ranked, thresholded or dropped on the strength of a tag. Carried from [[Context Assembly v1.5]].

`kind/edit` was missing from that row while [[assistant_agent]] carried it in its frontmatter from the day the note was written — a value in use and in no list of values, which is the one thing a closed vocabulary cannot have. Nothing broke, because nothing validated against the row; that is precisely why it went unnoticed. It is the kind for an agent that changes stored nodes rather than reading the source into new ones, and [[assistant_agent]] is the only agent that does.

Both halves of that are settled now, in the only way that makes a closed vocabulary closed: the seven closed tags in the table are transcribed into `storyatom/canon.py`, and the four open-valued ones are named there as open. The distinction had been carried by this table's prose alone, which is how a value could be in use and in no list at once.

`kind/judge` is the opposite case: it is in the vocabulary and **nothing carries it.** The wave table uses six of the eight kinds; `edit` sits outside it, on [[assistant_agent]], which is not a wave. [[viewer_agent]] was drafted as a judge and is an `interpret` — it mints its own `vw_` sequence, and *judge* names a pass that inherits ids only. The value stays, because the shape it describes is real and is what the gate report does; no wave performs it.

### `freedom/` is its own namespace because `tier/` was already taken

> [!danger] Two vocabularies in one tag is a silent collision, not a naming quibble
> [[dlgx_agent]] was drafted carrying `tier/`, with values `balanced` and `creative`, because a freedom tier and a cast tier are both called a tier in conversation. But `tier/` already means `cast` · `extra` · `crowd`, so `tier/extra` and `tier/creative` read the same index — and a query for every extra in the piece comes back holding authored dialogue. Nothing errors. **`tier/` keeps its single meaning and nothing else ever joins it.**

`freedom/` marks a node that exists **because a freedom tier permitted an addition the source did not supply** — a line [[dlgx_agent]] authored where the source only narrated, an entity invented under CREATIVE. It generalises past `dlgx_` deliberately: it makes *show me every word and every thing in this piece the source did not supply, and which tier let it in* one query, rather than a walk across every namespace asking each one what it invented.

That question is the whole reason `dlgx_` is a separate namespace, so the tag earns its place by this section's own test — the value comes from a fixed list, and you would want to query by it.

**STRICT has no value and never will.** It grants no additions, so under STRICT there is nothing for the tag to sit on. A `freedom/strict` could never appear on a node, and a value that can never appear misleads whoever reads the vocabulary into thinking the tier is recorded somewhere it is not. Under STRICT the record is the **emptiness** of `dlgx_`, which [[Pipeline v1.5]] has counted mechanically on every run.

That count is worth being precise about, because it looks like the one thing constraint 1 forbids and is not. Under STRICT wave 3.2 is never called — no payload is built and no model is asked — so the namespace is empty **by construction**, and a row in it is not a line the code disliked. It is evidence that a wave which could not have run, ran. The count reads no words, deletes nothing and marks nothing stale; it is a fact about the machinery, of exactly the kind a mismatched cached prefix is. See [[Creative Freedom]].

`aliases[]` are **source expressions**, not ids — every way the source refers to a thing, each with a first-use coordinate. `cid_history[]` is the separate record of re-slugs. Conflating them loses the identity-resolution defence in [[cast_agent]].

---

## 5 · The standing instruction every role prompt carries

Appended to every agent, verbatim, below its own role text. It is the same for all of them, so it sits in the cached prefix segment and costs nothing to repeat.

> **How to read your payload**
>
> 1. **The source is fixed-width.** Every row and column is addressable. Cite what you claim — an **extent** where the thing is literally there, **evidence** where you read a claim from it.
> 2. **The registries above you are complete.** If an entity is not in them, it does not exist. Do not invent one and do not work around it — record the gap and move on.
> 3. **Read names, write ids.** You are handed registries in full so you understand what you are working with. You write in `cid`s. Never reproduce a line of dialogue; cite its `dlg_` id.
> 4. **You are blind to your siblings.** Other agents in this wave are running now. Do not reference, assume or anticipate their output.
> 5. **Your slice is at the end.** Everything before it is shared with every other call in this wave and is unchanged from theirs.
> 6. **You own one namespace.** Mint ids only in your own prefix, following [[Canon and Naming v1.5]]. Never mint another agent's.
> 7. **Nothing you write will be corrected.** No code checks your output, coerces its shape or fixes your ids. What you write is what the graph holds.

Verbatim, with one deliberate exception: the `[[wikilinks]]` are dropped on the way out. An agent has no vault to follow them into, and a link it cannot open reads as a document it was supposed to have been given.

Point 7 is the one that changes behaviour most. An agent that knows a normaliser will tidy up behind it writes loosely.

Point 6 is the one that reads differently now. *You own one namespace* is a true statement about the **agent** and says nothing to the **call**, which is the gap §2 is about: a fan-out puts dozens of blind instances into that one namespace at once, and each of them obeying point 6 perfectly is exactly how 142 frames were lost. The sentence is left as written, because it is still the right thing to tell a writer and no wording could have closed the gap anyway. What changed is underneath it — the id a call mints now carries the unit it was handed, so obeying point 6 can no longer go wrong by going right.

---

## 6 · Per-agent canon

Each agent note carries a `## Canon` block stating its own prefix, form, and what a good id looks like for it. The table below is the registry those blocks agree with — and it is transcribed whole into `storyatom/canon.py`, which means the two can now disagree. **A table that disagrees with the code is worse than one that is silent**, because a reader believes it. Four columns matter and all four are load-bearing: the prefix, the form, the ordering, and the owner. Padding is part of the form and appears where it is not the default.

| Prefix | Form | Owner | Example |
|---|---|---|---|
| `aes_` | named | [[aesthetic_agent]] | `aes_saltbleached_procedural` |
| `vis_` | named | [[visuals_agent]] | `vis_harbour_winter` |
| `cul_` | named | [[cultures_agent]] | `cul_harbour_idiom` |
| `spc_` | named | [[species_agent]] | `spc_human` |
| `cast_` | named | [[cast_agent]] | `cast_ren` |
| `age_` | owned | [[cast_agent]] | `age_ren_adult` |
| `xtr_` | named | [[cast_agent]] | `xtr_news_reporter_1` |
| `crd_` | named | [[cast_agent]] | `crd_sallys_party` |
| `loc_` | named | [[location_agent]] | `loc_harbour` |
| `subloc_` | owned | [[location_agent]] | `subloc_harbour_counting_house` |
| `prop_` | named | [[prop_agent]] | `prop_ledger` |
| `mode_` | owned | [[prop_agent]] | `mode_lantern_broken` |
| `dlg_` | ordinal · source | [[dialogue_agent]] | `dlg_0042` |
| `chr_` | ordinal · source — zero-padded to four | [[chrono_agent]] | `chr_0117` |
| `lane_` | ordinal · source — **unpadded**, declared with a name | [[chrono_agent]] | `lane_2` |
| `rel_` | ordinal · source | [[relation_agent]] | `rel_0031` |
| `fac_` | named | [[faction_agent]] | `fac_wall_keepers` |
| `nar_` `ke_` `cfl_` | named | [[narrative_agent]] | `nar_the_ledger` |
| `thm_` | named | [[thematic_agent]] | `thm_ledger_debt` |
| `lore_` | named | [[lore_agent]] | `lore_the_wall` |
| `arc_` | named | [[arc_agent]] | `arc_ren` |
| `vw_` | ordinal · source, keyed to `chr_` | [[viewer_agent]] | `vw_0117` |
| `mov_` | owned sequence · source, in a `chr_` | [[movement_action_agent]] | `mov_chr_0031_0001` |
| `state_` | owned | [[states_agent]] | `state_ren_after_the_wall` |
| `scene_` | ordinal · delivery | [[scene_agent]] | `scene_0012` |
| `cut_` | ordinal · delivery | [[cuts_agent]] | `cut_0003` |
| `page_` | ordinal · delivery | [[page_agent]] | `page_0021` |
| `beat_` `evt_` | owned sequence · delivery, in a `scene_` and in a `beat_` | [[beat_agent]] | `beat_scene_0012_0003` · `evt_beat_scene_0012_0003_0001` |
| `panel_` | owned sequence · delivery, in a `page_` | [[panel_agent]] | `panel_page_0021_0001` |
| `frame_` | owned sequence · delivery, in the scope's wave-4 container | [[frame_agent]] | `frame_scene_0012_0001` |
| `dlgx_` | owned sequence · **event**, in a `chr_` | [[dlgx_agent]] | `dlgx_chr_0031_0001` |

`dlgx_` — dialogue authored under BALANCED or CREATIVE that the source never contained — is minted by [[dlgx_agent]] at **wave 3.2**, and by nobody else. The separate namespace is what lets the rehydrator tell an invented line from a real one, and what lets a STRICT run be checked by reading whether a namespace that should be empty is empty. Under STRICT the wave is **not called**, so the namespace is empty by construction rather than by an agent's restraint.

> [!important] This row was revised when the namespace got its owner
> It read **ordinal · delivery**, with **unassigned** in the owner column — written when `dlgx_` had no owner and no wave. Delivery order cannot be assigned at 3.2: containers do not exist until wave 4, so there is nothing yet to be delivered in. `dlgx_` is numbered in **event order**, argued in §2. Authority: [[dlgx_agent]].

> [!danger] Six rows moved from ordinal to owned sequence, and the reason is one fact
> `mov_`, `dlgx_`, `beat_`, `evt_`, `panel_` and `frame_` are the six namespaces in this table that are minted **inside a fan-out**. Every one of them was a global ordinal, and a global ordinal is a number each blind call in the fan-out counts to on its own. On the run that settled this, `frame_agent` emitted 212 nodes and kept 70, `beat_agent` emitted 71 and kept 49, `movement_action_agent` emitted 104 and kept 57 — `frame_0001` eleven times, `beat_0002` five, `mov_0001` fifteen — and every call in all three reported `problems: []`.
>
> The test for the rest of this table: **is this prefix minted by an agent whose fan-out is `none`?** If it is, a bare ordinal is safe, because one call owns the whole sequence. If it is not, the id has to carry the unit the call was handed. Every ordinal left in this table passes that test, and the table can be read against [[Agent Roster v1.5]] to see it pass.
>
> `arc_` and `subloc_` are the two remaining prefixes minted in fan-outs, and the earlier claim that neither was exposed — *one is named and the other already owned* — held for `arc_` and did not hold for `subloc_`. Five of ten sub-locations were refused on the live run. Being **owned** is not the same protection as being an **owned sequence**: it scopes the id to a parent, and it does nothing when the fan-out hands the same parent to two calls, which is precisely the shape of [[location_agent]]'s roster-then-each. `subloc_` is the one row in this table minted inside a fan-out that is not an owned sequence, and it is the one row that lost work. The argument is in §2 and the fault is open.

## Related

[[Context Assembly v1.5]] · [[Pipeline v1.5]] · [[Agent Roster v1.5]] · [[Architecture v1.5]] · [[Agent Graph and Context Engine]] · [[assistant_agent]] · [[Canonical Naming]]
