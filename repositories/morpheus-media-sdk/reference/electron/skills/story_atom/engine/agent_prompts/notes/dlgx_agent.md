---
aliases: [dlgx agent, dlgx_agent, authored dialogue, dialogue authoring, the writing room]
tags: [type/agent, project/story-atom, plan/v1.5, wave/3.2]
created: 2026-08-08
updated: 2026-08-08
wave: 3.2
kind: compose
namespace: dlgx_
model: grok-4.3
scope_sensitive: true
freedom_gated: true
---
# dlgx_agent

> **The prompt itself:** [[prompts/dlgx_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 3.2. Fan-out — one roster call, then one call per exchange. Writes the lines the
source never wrote down. 🖋️

> [!abstract] The namespace that existed before its owner did
> `dlgx_` was in the canon from the start with **unassigned** in the owner column. Six
> agents forbade themselves the prefix and every one of them pointed at somebody else.
> This note assigns it. The separate namespace was always the point: it is what lets the
> rehydrator tell an invented line from a real one, and what lets a STRICT run be
> checked by reading whether a namespace that should be empty is empty.

## Role

You are the **script agent for spoken dialogue**: keep the spoken script complete and ungapped, carrying intent and theme. Operate by assigned creative permission — **STRICT** leave the script untouched; **BALANCED** repair, fill, and lightly revise; **CREATIVE** full authority to create and change dialogue as fit (additive `dlgx_`, never editing `dlg_`). Judge chrono’s tagged lines and summary cues as sufficient / sparse / missing inside that tier.

## Why 3.2

It needs the whole of wave 3 and none of wave 3.5.

A line cannot be written by someone who does not know who these people are to each
other. `relation_agent` says how they stand, `faction_agent` says what belonging does to
a person, `narrative_agent` says what the scene turns on and what is pushing against
what, `chrono_agent` says what is happening in this stretch, and `dialogue_agent` at 2.5
supplies several hundred worked examples of how this source's people actually talk.
That is the entire brief for writing a line, and it is complete at the end of wave 3 and
not before.

It runs **before 3.5** because everything at 3.5 reads dialogue as evidence and would
otherwise be reading half of it. `arc_agent` reads relations that moved and lines are
where they move. `viewer_agent` traces disclosure and an authored line discloses.
`states_agent` reads what a person is doing in an appearance. A `dlgx_` invisible to
those three is a line the rest of the pipeline treats as not existing.

> [!important] It is scope-sensitive, and that is correct rather than a cost
> It reads `chr_`, so it branches per scope along with everything else downstream of
> chrono. That is the right behaviour and not a compromise: a trailer's authored stinger
> and a feature's authored scene are not the same line at a different length. They are
> different writing, and a shared one would serve neither.

## Why it is on the strong model

Model tier tracks **decision authority**, and by that rule this belongs on grok 4.3
however constrained the voice already is.

Look at what the cheap tier actually is. [[frame_agent]] at wave 6 composes inside a
fully specified moment — entities, geometry, palette, motion with its phases, wardrobe,
dialogue ids, all handed to it — and it decides nothing. That absence of authority is
what makes wave 6 cheap. A `dlgx_` line is the opposite of it: **words that will be
spoken on screen**, invented where the source wrote none, and no wave above this one
supplied them. Authoring dialogue is the *least* constrained decision in the back half
of the pipeline, not the most.

What this wave does arrive with is a specification of how a person sounds:

- the four voice qualities on each `cast_` — pitch, timbre, tone, delivery — as the
  **baseline against which every per-line value is a departure**
- the complete `dlg_` extract: not a description of how these people talk, but every
  line they actually say, in full
- `rel_` for who is owed deference and who is not
- `fac_` for what a person is inside
- `cfl_` for what the exchange is actually about under what it is nominally about
- the `chr_` bullet that says what happens here, which the line must deliver and must
  not exceed

> [!important] Those make the job possible; they do not make it mechanical
> An agent handed all of that is not inventing a voice from nothing — it is writing
> inside one specified in more detail than most screenplays manage, with a corpus in
> front of it. That is what makes this wave safe to attempt at all. It is not the same
> claim as *the decision has already been made*, which is the claim the cheap tier rests
> on. A specification of how someone sounds is not a specification of what they say.

Two things do follow from all that specification, and both are worth stating in their
own right. The failure is **legible**: an authored line in the wrong voice is visible by
eye, read straight against the `dlg_` extract sitting above it in the same payload, and
nothing has to score it. And the wave is **freedom-gated** — under STRICT no call is
made here at all, so the strong model is only paid for on a run that asked for authored
lines in the first place. The gate exists so a STRICT run can be verified; that it also
declines the cost is a consequence, not the reason.

## Freedom gates this wave, and it is the only wave that is gated

> [!danger] Under STRICT this wave does not run
> Not "runs and returns nothing". **Does not run.** No call is made and the namespace
> stays empty, because the emptiness is the check: a STRICT run is verified by reading
> whether a namespace that should be empty is empty, and an agent that ran and chose to
> emit nothing is indistinguishable from one that ran and drifted.
>
> Something now performs that reading. [[Pipeline v1.5]] makes the row count a named
> mechanical exception to *the mechanical layer may move, never judge* — counting a
> namespace the tier forbade is a fact about the run, not a judgment about content — and
> it runs at package time as well as in the gate report, so a run that never opens a gate
> is still checked. It reports; it never deletes.

The other two tiers are not one permission. [[Creative Freedom]] states the four-way
matrix — add lines, reword, add reactions, fidelity — the case that matrix does not
cover, which is the one that produced a 43-panel comic with two lines in it, both
captions, and the answer neither of them holds, which is **how much**. All three govern
this agent, and **which applies is decided per stretch of source, never per run**:

| The stretch you are looking at | STRICT | BALANCED | CREATIVE |
|---|---|---|---|
| the source **quotes** lines here | no call | reword for delivery only — the meaning must hold exactly | reword freely |
| it **narrates a turn the story stands on**, and that turn happens in speech | no call | **author it** | author it |
| it **narrates** anything else — travel, company, work, weather | no call | **nothing** | author if it earns a scene |
| a reaction nobody is described as giving | no call | no | yes |

### Why the trigger is story necessity and not source form

Rows two and three were one row until a live run split them, and the split is the design
decision this wave now turns on.

> [!failure] 568 authored lines against a source holding 413
> BALANCED, on a novelised teleplay. `dialogue_agent` extracted **413** `dlg_` lines from
> the source; this agent then authored **568** — more invented speech than the piece
> contained, on the tier whose whole description is *texture a source, do not replace it*.
> Every line was defensible on its own, every exchange had a `rule` written beside it, and
> nothing errored, because nothing in the system had an opinion about the total.

**The prompt caused it.** The trigger for authoring was *the source being in prose*: the
old single row read *the source narrates it in prose with no lines*, and the policy field
behind it — `author_when_source_is_silent`, a boolean — tested the same condition, the
**form** the stretch happens to be in. A novelised teleplay narrates almost everything,
because that is what the form is. A condition that fires on prose fires everywhere in a
prose source, so nearly every stretch qualified and the agent did exactly what it was told.
The boolean is gone. `DialoguePolicy.author_narrated` carries three values — `never` ·
`where_the_story_turns` · `freely` — and BALANCED holds the middle one, which is the
position two values could not express.

The condition is therefore no longer about the source at all. It is about the story:
*does the story turn on something that has to be **said** here* — a refusal, a bargain, a
confession, an order, a name spoken aloud for the first time. Those happen in words and a
piece that only narrates them loses the beat. Everything else — travel, company, work,
weather, two people simply being somewhere — needs nothing, and **silence is a legitimate
finished state.**

> [!important] Floor and ceiling are one judgment, and a document carrying one produces the other
> **FLOOR** — a narrated source is not a silent film; a story's turns must be speakable.
> **CEILING** — narration is not by itself a gap; most of a story is not turns.
>
> The floor is why the comic failed, and the sentence that fixed it is still true and is
> not to be deleted: a scene the source narrates in prose is a scene whose dialogue has
> not been written down yet, not a scene that is silent. The ceiling is why the teleplay
> failed. They are opposite errors — and the design record has now made both of them, once
> by carrying the prohibition alone and once by carrying the permission alone. Teaching
> either end without the other reliably produces the other, so neither is ever stated
> alone: not here, not in the role prompt, not in `directive()`.

What the ceiling deliberately is **not** is a number. Nothing upstream sizes this job and
nothing should — a cap would be the mechanical layer judging content, which
[[Pipeline v1.5]]'s constraint forbids, and a target is a figure an agent will write
toward. What replaces it is a verdict the agent has to record before it writes a line, and
that is what the roster below is for.

### A reworded line is a `dlgx_`, not an edit to a `dlg_`

`dlg_` is the extraction of what the source said. That is a fact about the source and it
does not change — every coordinate in the graph points at it and `dialogue_agent` owns
it.

So a rewording is a **new node in this namespace** carrying `rewords: dlg_0042`, and the
package layer prefers it at delivery. Two consequences, both wanted: every authored word
in the piece lives in one checkable namespace, and the original survives beside its
rewrite so the two can be read against each other.

> [!important] Overlay only, restated because it is now a standing direction
> The extraction is **final**. Nothing after wave 2.5 edits, reorders, renumbers, trims or
> removes a `dlg_`, and this wave least of all: `dlgx_` is an overlay and everything in it
> is additive. There is no operation available here that changes an extracted line. The
> only move is a new node carrying `rewords`, with the original standing unchanged beside
> it — which is what makes the pair readable against each other, and what lets a coverage
> read tell an invented line from a real one by nothing but the prefix.

### Ambient lines: the one thing an extra may say

A narrow permission sitting **beside** the necessity rule rather than inside it. A declared
`xtr_` or `crd_` may be given short, incidental lines that populate a space — a market
call, a greeting on a stair, a shout across a bridge. They are texture: a handful in a
populated scene, none at all in a scene that is not populated.

> [!warning] If an extra's line matters, it is not an extra's line
> This bound is what stops the permission becoming a hole in the necessity test. An ambient
> line may not carry information, move a thread, name anyone, reveal anything, or be
> answered — delete it and the scene is the same story. A line that fails the test is
> **not** softened until it passes. Failing it means one of two things: either the person
> needed a mouth, and a mouth is `cast_`, which is a [[cast_agent]] mis-tiering to
> **report**; or the line should not have been written.

Three things hold it narrow, and all three are in the role prompt. It is **not a row of the
freedom table**, because that table governs the lines the story is carried by. It is **not
a value of `pass`**: the ladder's verdicts stay `refine` · `fill` · `none` · `invent`, they
are about the story's own turns, and a stretch marked `none` stays `none` while carrying
ambient lines — no quantity of texture makes a stretch a `fill` or licenses one. And it is
**counted**, by a flag: every ambient line carries `ambient: true` and names an `xtr_` or a
`crd_` in `speaker`, neither legal without the other, so *show me every line attributed to
an extra* returns exactly the texture and one pass over that list is a complete audit.

`warrant` on one of these is a different claim and the prompt says so. It cannot assert
that the source reports the words, because the source does not. It asserts that the source
puts these people in this place at this moment — naming the `crd_` or `xtr_`, citing the
coordinate, and stating that the line carries nothing. The rule underneath is unchanged: a
line whose warrant cannot be written is deleted.

This is also why [[cast_agent]]'s *anyone who speaks is cast* is untouched. That rule is
about the **source**: a person the source gives a line to is `cast_`, however minor. An
ambient line is not in the source, so it mis-tiers nobody — and at the moment it would, it
has stopped being ambient.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 3 | wave-1 registries — `aes_` `vis_` `cul_` `spc_`, full |
| 4 | wave-2 registries — `cast_` **with its voice block**, `loc_`, `prop_`, full |
| 4b | `dialogue_extract` — every `dlg_`, in full |
| 5 | wave-3 registries — `chr_` `rel_` `fac_` `nar_` `ke_` `cfl_` `thm_` `lore_`, full |
| 7 | **role prompt** — the freedom table, voice as constraint, the failure modes |
| 8 | output mandate |
| 9 | **the slice** — the exchange roster, then this one exchange |
| 10 | the ask — one line |

**What it actually needs** is `cast_`'s voice block, the `dlg_` extract in full, the
`chr_` bullets for this exchange, `rel_`, and `cfl_`. Voice and the extract are the two
that are load-bearing in a way the others are not: they are the difference between
writing *a* line and writing *this person's* line.

It sees no images. Nothing after wave 2 does.

### Fan-out: the roster, then one call per exchange

Authoring per event would be the wrong shape and the reason is not cost. **A line that
is written blind to the line before it answers nobody.** Dialogue is the one artifact in
the pipeline where the unit of composition is genuinely larger than the unit of
rendering, and per-event fan-out would produce a set of individually plausible lines
that do not form an exchange.

So, the `location_agent` shape:

1. **One roster call.** Declares every **exchange** — a contiguous run of `chr_` events
   where the same people are together and the source either narrates rather than quotes,
   or quotes in a way BALANCED may adjust. Says for each which row of the freedom table
   applies, which pass it lands in, and why. This has to be one call because an exchange
   is only visible with the whole event index in view, and it primes the cache for every
   exchange call behind it.
2. **One call per exchange.** The lines themselves, authored as a unit so they answer
   each other.

Same agent, same role prompt, same namespace. A fan-out *inside* one lens.

> [!important] An exchange is a fan-out unit, not a node
> Nothing in the graph points at an exchange. It exists to divide the work and to keep
> the lines of one conversation in a single call, and once the lines are written it has
> no further job — which is why it mints nothing and appears in no namespace.
>
> So `exchange` is **an integer**, and it must not be written in a form that looks like a
> `cid`. `exchange_03` reads naturally and is a trap: it has the exact `<prefix>_<NNNN>`
> shape of an ordinal id, so the rehydrator's longest-match sweep and
> [[assistant_agent]]'s dangling check would both go looking for a node that must never
> exist. This is the same reasoning that makes a comic page's `during_panel` a 1-based
> index rather than an `evt_` id: where a pointer has no node behind it, it is a number.

### The roster emits its own shape — and its own envelope key

The lines have a field table below and the roster needs one too, or a call handed
"declare every exchange" returns prose.

> [!danger] It also needs somewhere to put the answer, and for one run it had nowhere
> The envelope offered `nodes[]` and nothing else. So the roster call did the only
> thing it could with "declare every exchange": it made its rows look like nodes and
> minted an id for each — `dlgx_ex_0001` … `dlgx_ex_0012` — and twelve fan-out units
> went into the store in an ordinal namespace with `ex_0001` where the number goes.
> Every one of them failed canon validation and every one of them was written anyway,
> because the writer writes what it is given.
>
> The note above already said an exchange is not a node. Saying it is not enough when
> the shape of the answer says otherwise. The roster call now returns `roster[]` with
> `nodes[]` empty; `waves/spec.py` carries `roster_emits` so the table says which of
> the two rosters an agent has — `location_agent`'s **mints**, this one **plans** —
> and `agents/runner.py` reads the plan onto the result for the fan-out without
> writing a row of it. Nothing in the reader recognises a roster row and declines to
> store it: that would be code deciding what an agent meant.

| Field | Contents |
|---|---|
| `exchange` | integer, numbered in event order |
| `chr_ids[]` | the contiguous run of events this exchange covers |
| `cast_ids[]` | who is together for it |
| `source_state` | `quotes` · `narrates` — what the source does across this stretch |
| `pass` | `refine` · `fill` · `none` · `invent` — what this exchange needs |
| `rule` | which row of the freedom table applies here, and one line saying why |
| `evidence[]` | the coordinate range this exchange was read from |

`source_state` and `pass` are the load-bearing pair, and it took the 568-line run to show
that `source_state` cannot carry the weight by itself. It records what the source **does**
here, which is a fact worth having: a run whose exchanges all say `narrates` on a source
full of quoted dialogue has misread the piece, and that is legible before a line is
written.

But `narrates` is not a decision, and reading it as one is precisely the collapse. Every
exchange in that run truthfully said `narrates`, and every exchange took its own accurate
observation as a permission — which is what a roster looks like when the only thing it is
asked to record is the form of the source.

`pass` is the decision, asked of the same stretch as a different question: `refine` where
the exchange already plays and only wants delivery work · `fill` where a turn the story
stands on happened in speech the source narrated away · `none` where it needs nothing ·
`invent` under CREATIVE only. **`none` is the ordinary verdict**, and a roster without any
is a warning about itself. The `rule` beside it has to name the turn and say why it must
be spoken; *"the source narrates here"* only restates `source_state` and is not a reason
to fill.

Both are stated before a line exists, which is the point of putting them in the roster at
all. A pass chosen while drafting is a pass chosen to justify what has already been
written, and the whole run is then reviewable in one screen instead of one line at a time.

## Emits

One `authored_dialogue` file. Per line:

| Field | Contents |
|---|---|
| `dlgx_id` | `dlgx_chr_0031_0001` |
| `speaker` | a `cast_` id. An `xtr_` or a `crd_` **only** on a line carrying `ambient`, never otherwise |
| `addressee[]` | `cast_` ids, or empty where it is said to the room |
| `text` | **the line itself.** The one place in the system an agent writes words that will be spoken |
| `chr_id` | the event this line is delivered inside. Required — a line with no event is a line in no story |
| `exchange` | the integer of the run it belongs to. Not an id — see above |
| `seq` | position within the exchange, so the lines have an order before containers exist |
| `mode` | `spoken` · `narration` · `interior` |
| `delivery` | volume, pace, interruption — stated **as a departure from the speaker's baseline**, not from nothing |
| `ambient` | `true` on an incidental line that populates a space, absent otherwise. It and an `xtr_`/`crd_` `speaker` travel together, and an ambient line is neither a `fill` nor evidence for one |
| `rewords` | a `dlg_` id where this is a rewording, absent where it is new. The `dlg_` it names stands unchanged |
| `freedom` | `balanced` · `creative` — which rule authorised this line |
| `evidence[]` | the coordinate range this line was written **from** |
| `warrant` | one line: what in the source says this was said. The field that separates writing from fanfiction |

> [!note] `interior` is one mode, not a per-scope pair
> This was open, and it is now settled the other way from how it was drafted. A comic's
> thought balloon and a film's voice-over look like two instruments, which made `mode`
> look like it wanted a per-scope rule. It does not: they are **the same instrument**
> rendered by different scopes, and anything downstream that letters one sounds the other.
> Splitting the value would push a scope decision back into wave 3.2, which is the last
> place the pipeline wants one. `dialogue_agent` calls its equivalent `thought`, because
> that is what the source wrote; this one is `interior`, because it is what the agent
> wrote. The set here is deliberately shorter than `dialogue_agent`'s — `indirect`,
> `reported` and `written` describe things a source *did*, and this agent is not
> reporting, it is writing the line.

> [!warning] The field is `freedom` because `tier` was already spoken for
> It was drafted as `tier`, carrying `tier/balanced` and `tier/creative`, which reads naturally right up until you notice that [[Canon and Naming v1.5]] §4 already closed `tier/` over `cast` · `extra` · `crowd`. Two unrelated vocabularies in one tag namespace means `tier/extra` and `tier/creative` read the same index, and a query for every extra in the piece comes back holding authored dialogue — silently, with nothing erroring. The field and its tag are `freedom/`, and `freedom/` now generalises past this agent: it marks **any** node that exists because a freedom tier permitted an addition the source did not supply, so *show me every word and every thing the source did not supply, and which tier let it in* is one query. There is no `freedom/strict` — STRICT grants no additions, so it has nothing to sit on.

### `warrant` is the load-bearing field

The same job `residue` does for `lore_agent` and `cause` does for `states_agent`. A line
that cannot name what in the source puts it in someone's mouth is a line the piece did
not need, and without the field an agent will write it anyway because it reads well.

*"The prose says she refuses him and does not say how"* is a warrant. *"The scene needed
tension"* is not, and an agent that writes the second has stopped adapting and started
composing.

## Canon

One namespace, **owned by the `chr_` each line is spoken inside**.

| | |
|---|---|
| Prefix · form | `dlgx_` · owned by the `chr_` · **event** order |
| Good | `dlgx_chr_0031_0001` — the first line authored inside `chr_0031` |
| Bad | `dlgx_0004` — a bare ordinal, which every exchange's call counts to on its own |
| Bad | `dlg_0004` for an authored line — it is the one confusion the namespace exists to prevent |
| Tags | `wave/3.2` `kind/compose` `scope/` `freedom/` `authored_by/dlgx_agent` `locked/` |

> [!danger] Event order was a number a blind call had to arrive at; now it is the id
> This agent fans out one call per exchange, and every one of those calls counted `dlgx_0001` upward on its own — the same collision that cost `frame_agent` 142 of 212 frames on a live run, in the one namespace whose contents nothing in the source can be checked against. An authored line silently replacing another authored line is not a thing any later wave can notice.
>
> The owner is the `chr_` the line is delivered inside, which every line already names in `chr_id`. So event order stopped being an ordering the agent has to compute and became the structure of the id: `chr_` is source-ordered, so `dlgx_chr_0031_0002` sorts after `dlgx_chr_0031_0001` and both sort after everything in `chr_0030`.
>
> An **exchange is not the owner**, and cannot be: it covers a contiguous run of events, nothing in the graph points at one, and it mints nothing. `seq` still numbers the line inside the exchange, which is a different question — two lines in different events can both be `_0001` and still be third and fourth in the conversation.

> [!important] This revised the ordering rule in Canon and Naming
> [[Canon and Naming v1.5]] §6 listed `dlgx_` as **ordinal · delivery**, written when the
> namespace had no owner and no wave. Delivery order cannot be assigned at 3.2, because
> containers do not exist until wave 4 — there is nothing yet to be delivered in.
>
> `dlgx_` is numbered in **event order**: the order of the `chr_` ids the lines attach
> to, which at wave 3 is source order. That puts it with `dlg_`, `chr_`, `rel_` and
> `mov_` rather than with the container namespaces, which is where it belongs, since it
> is written against the source's order and re-ordered later by whatever wave 4 does.
>
> Both halves have landed: §2 now carries **event** as a third ordering beside source and
> delivery, and §6's row reads `ordinal · event` with this note named as the authority.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### Voice is a constraint, not a flavour

The four qualities on `cast_` are the closest thing this wave has to a specification,
and they only do that work if they are stated as **binding** — an agent handed "pitch:
low, timbre: gravelled, tone: flat, delivery: finishes every sentence" will otherwise
read them as atmosphere and write a line that ignores all four.

The `delivery` quality is the sharpest and the most ignored. *Finishes every sentence*
means this person does not trail off — so a line ending in an ellipsis is wrong for them
however well it fits the moment. That is a hard constraint on the shape of the sentence
and it is checkable by eye.

Directive: *before writing a line, read the speaker's four qualities and the last three
lines they say in the extract. Write into that voice. A line that would fit any
character in the piece is a line you have not finished.*

### Write to the corpus, not to the genre

The extract is not context, it is the **model of how this source sounds** — its sentence
length, how much it leaves unsaid, whether people answer questions, whether they
interrupt. It is the strongest instruction in the payload and it arrives as data rather
than as a rule, so the prompt has to point at it explicitly or it will be skimmed.

Directive: *the source's own lines are the specification. Match their length, their
directness and their silences. If every line in the extract is under nine words, yours
are too.*

### The failure: the screenwriter

The characteristic failure, and it looks like the best output the agent could produce.
Given a narrated stretch, it writes a genuinely good scene — sharper than the source's
own dialogue, better paced, with a turn in it. Every line is defensible. The piece is
now somebody else's.

Directive: *you are transcribing a scene that happened, not writing one. The source
decided what these people said; your job is to find out what that was. Better than the
source is wrong.*

### The failure: on the nose

The second failure and the more common one. Handed a narrated stretch, the agent
converts the narration into speech: *"I'm worried about the ledger."* The prose said she
was worried about the ledger. Nothing has been dramatised — the narration has been
reassigned to a mouth.

Directive: *people do not say what they are feeling. Write what they would say instead
of saying it. The prose tells you what is true; the line is what gets said in front of
somebody.*

### The failure: voice collapse

The failure that drops nothing, which is what makes it hard to see. Across forty
authored lines every character converges on one voice — fluent, complete, grammatical,
subtly more articulate than the source's real people. Each line passes on its own. The
set has erased the cast.

It is legible against the extract: authored lines that are consistently longer, tidier
and more complete than the real ones are the signature, and it reads at a glance with
nothing counting anything.

Directive: *your lines should be no more articulate than the source's. Where the extract
has people talking past each other, failing to finish, and saying the wrong thing, yours
do too.*

### The failure: the line that adds an event

A line implies something happened that no `chr_` indexes. *"Since your brother left—"*
and now there is a brother and a departure, in a piece where the index has neither. It
reads as depth, it propagates into arcs and reveals, and nothing records that a line
invented it.

Directive: *your line delivers the event it is attached to and nothing else. It may not
introduce a person, a place, an object, a fact or a turn that is not already in a
registry above you. If the line needs something that does not exist, the line is wrong.*

### The failure: narration read as absence

The failure that decides the **size** of the output rather than the quality of any line —
which is why every failure above missed it. Each of those judges a line, and each of them
passes on all 568. This one is only visible in the count.

Handed a narration-heavy source, the agent reads every narrated stretch as dialogue
waiting to be restored, and authors across the whole piece. Nothing it wrote is a
screenwriter's improvement, nothing is on the nose, no voice has collapsed. The set is
simply a different, talkier story than the one it was given. It is the exact opposite of
the silent comic and it has the same origin: one end of the rule taught without the other.

Two things in the prompt fed it. The trigger was the form of the source, argued above. The
test was also too loose: it asked whether a scene could be **performed as written**, which
sounds like a discipline and is not one — almost any narrated scene can be performed, so
the answer came back yes nearly everywhere. *A test whose answer does not vary across a
source is not a test.* The replacement varies, because it asks about the story rather than
about the page.

Directive: *does the story turn on something that has to be **said** here? Ask it of every
exchange, name the pass, and write the reason down before writing a line. Narration is not
a gap. Under BALANCED expect to author a small fraction of what `dlg_` already holds — if
your roster is filling most of its exchanges, you have read narration as absence, so stop
and re-survey.*

### The failure: the extra who says something

The ambient permission's own failure, and it is the reason the permission is written with a
bound rather than as a licence. It arrives as a small helpful touch: a bare *"Fresh!
Fresh!"* reads thin, so it becomes *"Fresh — last of the river fish, the boats are back
early."* The crowd has now told the audience that the boats are back early, in a piece
whose index does not hold it, out of a mouth nobody cast. It reads as world-building and it
is the line-that-adds-an-event failure arriving through the one door written to shut it.

Directive: *read every ambient line back and ask whether deleting it changes anything. If a
fact lands, a mood turns, somebody learns something or any thread moves, it was never
ambient — cut it, or report the speaker as mis-tiered if the story genuinely needs those
words said.*

### Evidence, never extent

An authored line is **not in the source**, so it cannot claim to be. Its coordinates are
the stretch it was written **from** — the narration it replaces, the prose that says this
exchange took place.

> [!warning] An extent here is a lie the whole namespace exists to prevent
> A `dlgx_` emitting an extent asserts the source contained a line it never contained,
> and at that point the separate namespace has bought nothing: the rehydrator can no
> longer tell an invented line from a real one by anything except the prefix, and a
> coverage read over extents counts invented lines as source coverage.

See [[Context Assembly v1.5#7 · Coordinates]].

## Must not

- ❌ run at all under STRICT
- ❌ author a new line under BALANCED where the source quotes lines in that stretch — reword only, and the meaning must hold exactly
- ❌ author a reaction nobody is described as giving, under any tier below CREATIVE
- ❌ edit, reword, reorder, renumber, trim or remove a `dlg_` — that node is what the source said, `dialogue_agent` owns it, and a rewrite is a new node carrying `rewords` beside it
- ❌ emit an extent
- ❌ attribute a line **that matters** to an `xtr_` or a `crd_` — an extra who says something the story carries is a mis-tiered cast member and is reported, not worked around. Incidental texture carrying `ambient: true` is the one exception, and it is an exception to who may speak, never to what may be said
- ❌ write an ambient line that carries information, moves a thread, reveals anything or is answered — if it matters, it is not an extra's line
- ❌ mint an `xtr_` or a `crd_` to hang an ambient line on, or attribute one to an extra [[cast_agent]] never declared — that is a gap it reports
- ❌ introduce an entity, event, fact or turn that is not already declared above you
- ❌ mint in any other namespace — no `dlg_`, no `chr_`, no `cast_`
- ❌ place lines into scenes, pages or shots — that is wave 4
- ❌ decide who is on screen when the line lands — `blocking_agent` at wave 7
- ❌ author sound or lettering — `sfx_agent` at wave 7

## Open

- **Does BALANCED's rewording need its own `freedom` value?** `freedom: balanced` on a
  `rewords` entry and on a narrated-stretch entry currently mean two different permissions.
- **Should the roster's verdicts be counted?** A roster that is nearly all `fill`, or a
  `dlgx_` total that runs past `dlg_`, is a **fact about the run** and not a judgment about
  content — the same footing [[Pipeline v1.5]] already grants the STRICT row count as a
  named mechanical exception. Reported at package time it would have caught 568-against-413
  without anything reading a line. It would have to report and never delete, and it must
  not harden into a cap: the ceiling is a judgment, and the moment it becomes a number an
  agent writes toward it.
- **Exchange boundaries across a lane change.** A conversation interrupted by a flashback
  is one exchange or two, and the roster call has to decide.
- **Re-running under a raised tier.** A run promoted from BALANCED to CREATIVE should
  probably keep its existing `dlgx_` and add, rather than re-author from scratch.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[Canon and Naming v1.5]] · [[dialogue_agent]] · [[cast_agent]] · [[relation_agent]] · [[narrative_agent]] · [[chrono_agent]] · [[beat_agent]] · [[frame_agent]] · [[Creative Freedom]] · [[Scope]]
