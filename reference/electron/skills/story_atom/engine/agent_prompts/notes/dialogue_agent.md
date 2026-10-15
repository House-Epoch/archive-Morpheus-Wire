---
aliases: [dialogue agent, dialogue_agent, dialogue extract, dlg]
tags: [type/agent, project/story-atom, plan/v1.5, wave/2.5]
created: 2026-08-08
updated: 2026-08-08
wave: 2.5
kind: extract
namespace: dlg_
model: grok-4.3
---
# dialogue_agent

> **The prompt itself:** [[prompts/dialogue_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 2.5. Alone. Extracts every saying the source reports, in order, attributed — and the narration, as a voice and a position. 💬

> [!abstract] The output is a vocabulary, not a list
> `dialogue_extract` is read in full by every agent downstream, and every one of them is instructed to **write** using `dlg_` ids instead of reproducing text. That makes it a language the whole back half speaks. A language has to exist before anyone can be asked to speak it — which is the entire reason this lens no longer sits inside wave 3. Read full, write pointer — see [[Context Assembly v1.5]].

## Role

Answers **what is said, by whom, and how**. It is the only agent that reads speech off the source; everything after it points at what this agent found.

> [!important] The unit is a thing somebody said, not a quotation
> *She told him to go* is speech. *They argued about the crossing* is speech whose words the source withheld. *Somebody in the crowd called the count* is speech with a speaker the source did not name. All three get an entry. Quotation marks are the easiest evidence that somebody spoke and they are never the requirement — the live run that read them as the requirement returned 413 entries and **every single one** was `mode: spoken, attribution: tagged`. See [[Dialogue Coverage]].

## Why it runs alone, between waves 2 and 3

`dlg_` ids are not this agent's output in the way `cast_` ids are [[cast_agent]]'s output. They are **the notation the rest of the pipeline writes in**. A scene lists the lines delivered in it. A frame is handed the line being said in it. A beat, a panel, a shot, an arc, a disclosure step — all of them point at `dlg_`. Held inside wave 3, that notation was being minted at the same instant six other lenses were writing sentences that wanted to use it, so none of them could.

The fix is structural, not textual: pull the one lens everything wants to cite out of the parallel block and run it first, on its own. It costs one extra call in a wave that was already only a handful. What it buys is four things wave 3 previously could not have:

- [[chrono_agent]] events can **claim** the `dlg_` ids delivered in them, inline. An event that carries speech says so in the bullet, and a `dlg_` claimed by no event becomes visible as a line the index never placed
- [[relation_agent]] can cite `dlg_` ids as evidence for address and hierarchy. Vocatives are the best evidence of a relationship in any source — who gets a title, who gets a first name, who stops using a title partway through — and until now that agent could only cite coordinates and hope the join at 3.5 landed on the right line
- [[narrative_agent]] can point at lines rather than ranges. A thread whose turn is a refusal now names the refusal
- [[thematic_agent]] can carry a theme on a spoken line — `carriers[]` takes a `dlg_` id directly instead of a range that resolves to one later

It still runs blind to wave 3, in the other direction: `rel_`, `fac_` and `thm_` do not exist when it runs, so addressee resolution is read off the source — the vocative, the turn order, who is physically present — never off a relation edge. That is unchanged and deliberate. The dependency is one-way, which is what makes the new position safe.

**An addressee may be a `crd_`.** [[relation_agent]] now draws address edges onto crowds, and it draws them from this field — so the permission has to be stated here rather than assumed, or the two notes disagree about what `addressee[]` can hold. *"Brothers—"* is a vocative and its target is a mass; the alternatives are dropping the addressee or naming some individual who happened to be standing in it, and both destroy the edge downstream.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 3 | wave-1 registries — `aes_` `vis_` `cul_` `spc_`, full |
| 4 | wave-2 registries — `cast_registry`, `location_registry`, `prop_registry`, full |
| 7 | **role prompt** — indirect speech, one delivery per id, attribution, tone vs delivery, narration as voice and position |
| 8 | output mandate |
| 9 | — *(no fan-out, no continuation; one call over the whole source)* |
| 10 | the ask — one line |

**What it actually needs** is the source first and the `cast_registry` second. The registry is what lets a line be attributed to an id rather than to a name this agent would have to invent, and that single dependency is what fixes the position — it must run after wave 2 and it wants to run before wave 3, and 2.5 is the only place both are true. `cul_` earns a smaller place — how a person addresses someone is idiom, and it is what makes `tone` legible rather than generic. `loc_` and `prop_` are in the payload for cache reasons; nothing here turns on them.

**The registry is a reading, not the census, and the prompt now says so.** v1.5 told this agent that a speaker with no `cast_id` does not exist and the line should be dropped. That was written when the roster was assumed complete, and the live run disproved the assumption from both ends: [[cast_agent]] returned exactly the eleven people carrying a speaker tag, its `xtr_` tier empty, and this agent found no line it could not attribute — because it was only reading the speaker tags too. Six people the source gives narrated speech to have no node anywhere in that graph and nothing in either output says so. The dependency is unchanged; what changed is what happens at its edge. See *A speaker the registry does not hold*, below.

## It primes the cache for wave 3

Being alone between two waves has a second consequence worth stating outright. This is the call that **writes the prefix** — source, wave-1 registries, wave-2 registries — that wave 3's six lenses then read cheaply. In the old arrangement one of seven parallel calls paid for the write and the other six raced it, which is the cold fan-out problem [[Context Assembly v1.5]] warns about. Now the write lands before the block opens.

So the extra call is not really extra. It is the priming call wave 3 needed anyway, doing useful work while it warms the prefix. See [[Context Assembly v1.5#1 · The payload is built most-stable-first]].

## Emits

One `dialogue_extract` file, in source order:

| Field | Contents |
|---|---|
| `dlg_id` | `dlg_0042` — sequential in source order |
| `speaker` | a `cast_`, `xtr_` or `crd_` id. **Absent** where the registry holds nobody |
| `speaker_gap` | the source's own expression for the speaker plus the coordinate of its first use — written only where `speaker` is absent |
| `addressee[]` | `cast_`, `xtr_` and `crd_` ids where the source establishes them |
| `line` | text taken **verbatim** from the source — the speaker's words on `quoted`, the narrator's sentence about the saying on `indirect` and `implied` |
| `extent` | coordinate range |
| `mode` | `quoted` · `indirect` · `implied` · `thought` · `written` · `sung` · `narration` |
| `voice_source` | **narration entries only** — `identified` · `selected` · `none`. See below |
| `distance` | **narration entries only** — interior · close · observational · omniscient · documentary |
| `tense` | **narration entries only** — and whether it holds |
| `access` | **narration entries only** — which `cast_` ids this narrating position can enter, **and where it demonstrably cannot** |
| `attribution` | `tagged` · `alternation` · `context` · `inferred` · `unnamed` — how the speaker was reached |
| `tone` | the emotional register of **this** delivery |
| `delivery` | how it is said — volume, pace, interruption, what it is doing to the listener |
| `overlaps[]` | the `dlg_` ids this line is spoken over, absent where it is not |

Plus one `coverage` object beside `nodes[]` — `last_row_examined`, `source_last_row`, and `silent[]`. See *The coverage it declares when it closes*.

## Canon

One ordinal namespace, assigned in **source** order — the order a reader meets the line, never the order a cut delivers it.

| | |
|---|---|
| Prefix · form | `dlg_` · ordinal · source |
| Good | `dlg_0042` — zero-padded to four |
| Bad | `dlg_0042` — unpadded ids stop sorting as text, and a registry read in order without parsing is what the back half depends on |
| Tags | `wave/2.5` `kind/extract` `authored_by/dialogue_agent` `locked/` |

> [!important] Ids are never reused, and a hole in the sequence is information
> A deleted `dlg_0042` leaves a gap, and the gap says a line was cut. Renumber to close it and that fact is gone, together with every citation in [[chrono_agent]], [[relation_agent]] and [[thematic_agent]] that pointed at it. This is the vocabulary the whole back half writes in, and its ids appear bare in running prose more than any others in the system.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### Indirect speech is dialogue — and the modes had to be reworked before it could happen

The single most important instruction in this agent, the one that fixes v1's worst failure, and the one v1.5 stated and did not get.

> *"She told him she wouldn't go."*

That is a spoken line the prose narrated instead of quoting. If the extractor only catches quotation marks, a prose source produces a nearly empty dialogue file — and that is exactly how [[Creative Freedom|a 43-panel comic came back with two lines in it]]. The failure was blamed on a permissions contradiction, but the deeper cause is that nothing had ever established the speech was *there*.

Directive: *a stretch the source narrates in prose is a stretch whose dialogue has not been written down yet, not a stretch that is silent. Extract it with `mode: indirect` or `mode: implied` and the source's own wording.*

**The v1.5 prompt already carried that directive and the live run returned zero indirect entries.** 413 nodes, all `mode: spoken`, all `attribution: tagged`, over a source that narrates speech at least nine separate times. A directive that loses to punctuation nine times out of nine is not a directive that needs saying louder. Three things were wrong underneath it.

**The enum did not have a home for half the cases.** `indirect` and `reported` were two names for one thing, so an extractor unsure which to use could reach for neither and stay well-formed. And there was no mode at all for *the source says an exchange happened and withholds its words* — *they argued for most of an hour*, *a singer called for partners to change*, *the whole terrace answered*. Nothing in the enum described those, so they were not entries anyone was refusing to write; they were entries nothing had asked for. The enum is now `quoted` · `indirect` · `implied` · `thought` · `written` · `sung` · `narration`: `spoken` renamed to say what it tests for, `reported` folded into `indirect`, and `implied` added for the withheld exchange.

**`line` meant one thing and now means two, said out loud.** On `quoted` it is the speaker's words. On `indirect` and `implied` it is the source's own sentence *about* the saying, copied verbatim — narrator's words, not speaker's. That was always true and was never written down, which left an extractor with a field labelled *the line, verbatim* and a saying with no line in it. The rule that follows is now explicit and it binds downstream: **an `indirect` or `implied` entry is never rendered as speech.** If such a stretch is to acquire words, [[dlgx_agent]] authors them at 3.2 under a `dlgx_` pointing back at it.

**The name of the mode was doing the teaching, and one worked example each is cheaper.** The role prompt now works all four in the source's own register rather than defining them.

> [!important] It licenses extraction, never invention — and what separates them is what the source reports
> *"She told him she wouldn't go"* is a **saying already on the page**: the source states that these people spoke, and this agent writes down what it says they said. A stretch where nobody is said to speak at all — they walk, they work, they sit together — reports no saying, so there is nothing here to extract and the sweep passes over it. Whether such a stretch ever acquires words is [[dlgx_agent]]'s question at wave 3.2 and not this one's, and its ordinary answer there is no. **Narration is not by itself dialogue this agent is missing. Reported speech is.** Both halves matter: read the directive too narrowly and a prose source yields an almost empty extract, read it too widely and every quiet paragraph becomes a scene somebody owes lines to — see [[Creative Freedom]].

Under STRICT the indirect entries stay indirect. Under BALANCED and CREATIVE they are what [[dlgx_agent]] reads at 3.2, and reading them is not rewriting them: **whether** any of them gets spoken words is that agent's call, made per stretch on whether the story turns on something that had to be said. Under BALANCED it writes only there, so most indirect entries stay exactly as extracted; CREATIVE is the tier that reaches further. Whatever does get written takes a `dlgx_` id, never a `dlg_` one, so the two are always distinguishable.

### The narrator is a voice, not a new channel

Narration is delivered **by a cast voice**, and that is why it lands here rather than in a lens of its own.

Where the source has an identified narrator — a character telling it, a framing narrator, an epistolary writer — that narrator **is** a `cast_` id like any other, and their narration is extracted as `dlg_` entries with `mode: narration`. Where the source has no identified narrator, the agent **selects the contextually best off-screen voice** from the cast registry: the consciousness the prose sits closest to, the character whose diction the narration shares, the one who could plausibly be telling this.

`voice_source` records which of those happened — `identified` where the source names the narrator, `selected` where this agent chose the closest cast voice, `none` where the telling is genuinely impersonal. `none` is rare and worth saying so; a source that truly speaks from nowhere is a finding, not a default.

The argument for this home is the one that already put `voice` on [[cast_agent]]: **a free-floating narration lens had nowhere to land its voice, because voice attaches to a person.** Route narration through a `cast_` id and the wiki, authored dialogue under CREATIVE, and comic captions all inherit a voice that already carries `pitch`, `timbre`, `tone` and `delivery`. One voice model, two uses — the lines a person says and the sentences between them.

> [!warning] The failure: selecting the protagonist by default
> The closest voice is very often **not** the main character. It may be the observer, the one who survives, the one being addressed. The story is about Ren; the telling may sound like Sett.

Directive: *choose the voice the prose actually sounds like, not the one the story is about. Test it on a paragraph with no character present — a room before anyone enters it, a stretch of water. What the prose does there is the voice you are selecting.*

### The minimum of POV, and no more

Taking the voice half settled nothing about where the telling *stands*, and losing that half entirely would cost more than it saves. So a narration entry carries three more fields beside `voice_source` — and exactly three.

`access` is the one that earns its place, because it is **structural rather than stylistic**. A piece whose narration enters Ren freely and never once enters Sett is *doing something*: it is the mechanism by which a reader is kept outside a character. Record the negative half explicitly — *"never enters `cast_sett`, including the two scenes where he is the only person present"* is a stronger claim than the positive list, and it is what lets [[viewer_agent]] trace dramatic irony properly. Asymmetry between the audience and the cast is unreadable if nobody wrote down that the audience was locked out.

`distance` and `tense` are cheap facts. They cost a phrase each, they are settled by any paragraph of the source, and every downstream renderer wants them.

Everything else the old POV lens proposed — diction, rhythm, humour, signature moves — is **already carried by the chosen cast voice**. [[cast_agent]] declares `pitch`, `timbre`, `tone` and `delivery` on the person doing the telling, and the narration inherits them by pointing at that `cast_` id. That redundancy is exactly why the merge works: three fields survive because nothing else holds them, and the rest were duplicates waiting to disagree with their originals.

A source with several narrating positions gets **several narration runs** — a framing narrator, a quoted ledger, a first-person interlude — each with its own `voice_source` and its own `access`. Shifts between them are visible as a change of speaker in the extract rather than as a field somebody has to remember to update, and that change doubles as scene-boundary evidence for [[scene_agent]], arrived at from a different direction than [[chrono_agent]]'s event gaps.

### One `dlg_` is one uninterrupted delivery

Not one sentence, and not one conversation. A three-paragraph speech with no interruption is one `dlg_`. Two sentences split by another character cutting in are two `dlg_`s on either side of a third.

Getting this wrong in either direction is costly, and it is more costly now that four agents point at these ids: merged deliveries cannot be placed separately in a cut, and split ones make every downstream count wrong.

Two people talking at once are still **two entries with the same extent**, each with its own speaker — that half was never in doubt. What settles it is the encoding. The overlap goes in `overlaps[]`, naming the `dlg_` ids the line is spoken over, and the field is simply absent on the overwhelming majority of lines that overlap nothing. Parking it in `delivery` was the tempting answer and the wrong one: `delivery` holds volume, pace and interruption, it is prose, and a structural fact written into prose is a fact nothing downstream can find. [[frame_agent]] handed two entries at one extent has to decide whether to stack the balloons or sequence them; [[cuts_agent]] has to decide whether both lines fit one shot. Each of them is answering *is this line spoken over another*, and neither should be reading adjectives to do it.

### Attribution is loose, and loose is what gets recorded

Back-and-forth exchanges routinely drop tags, and plenty of sources never tag at all. The old enum — `tagged` · `alternation` · `context` — covered the cases where the source *can* be made to settle it, and had nothing to say about the cases where it cannot. Two values close that:

- `inferred` — the source does not settle it and the agent has named the most likely person. The reading is the agent's and the label says so
- `unnamed` — the source withholds the speaker on purpose. *Someone asked her to bring back rain.* No person is chosen; the expression goes in `speaker_gap`

The argument for adding them rather than tightening the three: **a line with an uncertain speaker is worth far more than no line.** The line is a fact about the source and is recoverable by nobody else; the uncertainty is a fact about this reading and is cheap to record. An extract with sixty `inferred` entries is strictly better than one with sixty lines missing, and only one of those two states is visible from the outside.

> [!note] This is a label, never a filter
> `attribution: inferred` does not mark the line as doubtful and never causes it to be dropped or deprioritised. It records how the attribution was reached so a later reading agent can revisit it, and so a reader can see at a glance which readings were the agent's. See [[Context Assembly v1.5]].

### A speaker the registry does not hold

The v1.5 rule was *if the person speaking is not in the cast registry, they do not exist — record the gap in the entry and move on*. In practice that read as *drop the line*, and the run bears it out: no gap was recorded anywhere, because an extractor reading only speaker tags never meets a speaker the tag-derived roster lacks.

The rule now separates two things that were collapsed. **Existence is still [[cast_agent]]'s and this agent still mints nobody.** What changes is that the line survives:

```json
"speaker_gap": {"expression": "an old shopkeeper", "first_seen": "r0359"}
```

`speaker` is simply absent, and `speaker_gap` carries the source's own expression with the coordinate of its first use. That is deliberately the same shape [[cast_agent]] writes a `place` in and declares an alias in — a claim that can be **joined**, exactly, against a roster on a re-run, rather than a sentence somebody has to read.

What it buys is the thing the run had no way to surface. **An extra who speaks is a person the graph needs**, and the `xtr_` tier is the expected home for a body that acts or speaks without being a principal. On the live run that tier was empty, and six people the source gives narrated speech to — the singer, the organiser, the shopkeeper, the carpenter, the seamstress, the baker — had no node anywhere. A `speaker_gap` list is the only place in the system where that becomes a set of expressions with row numbers attached instead of nothing at all.

The gate hunt moved with it. `_mis_tiered` read every `xtr_` with a line as a fault; an extra speaking in passing is now the expected shape and is not reported. What survives is the case with no reading available: a `crd_` named as the speaker of a line that carries words. A mass may speak an `implied` line — the source says the terrace answered and never says what it said — and it can never be handed a quotation, because there is no mouth to draw one coming out of.

### One call — and this agent owns its own completeness

There are no multi-pass agents in v1.5. Every agent is a single shot, in wave order, and it owns its completeness inside one call. This agent is the hardest case in the system, and it is also the one that produced the evidence for the change: it was one of only two that ever ran `FANOUT_CONTINUATIONS`, and continuations did not make it complete. They made it stop.

The `interknotted-ep1` run extracted dialogue over **seven passes**:

| pass | output tokens | rows reached |
|---|---|---|
| 1 | 2,426 | r0022–r0100 |
| 2 | 23,050 | r0028–r0620 |
| 3 | 1,747 | r0210–r0235 |
| 4 | 1,593 | r0210–r0235 |
| 5 | 1,755 | r0210–r0235 |
| 6 | 8,645 | r0677–r0857 |
| 7 | 1,703 | r1439–r1500 |

40,919 output tokens across seven calls, against a **131,072** ceiling. The largest single pass fits inside even the *old* 32,768 ceiling. **Every pass returned `finish_reason: stop`** — nothing was truncated, at any point, on any call.

Two details in that table are the whole argument:

- **Passes 3, 4 and 5 each covered r0210–r0235**, and each minted a fresh block of twelve ids over them — `dlg_0201`–`dlg_0212`, then `dlg_0213`–`dlg_0224`, then `dlg_0225`–`dlg_0236`. Thirty-six ids over twenty-six rows, three times over the same exchange. The continuation ask handed back a list of *closed ids*, which says how many entries exist and nothing at all about where the reader is in the source. **An id is not a position. An extent is.**
- **Pass 6 ended at r0857 and pass 7 began at r1439.** The 581 rows between them were never touched by any pass, and pass 7 closed the file with `has_more: false`. That is roughly **40% of the source's speech never reached**, by the mechanism whose entire purpose was completeness — and 311 entries for a 1,503-row source, delivered clean and well-formed to six lenses that read it as the whole of what is said in the piece.

> [!warning] The mechanism did not compensate for size. It licensed stopping.
> The ask read *cover as much as one answer holds, then set `has_more` if your job is not finished — you will be asked again*. Handed to an agent with no cursor, no measure of how much source remained, and a flag that invited it to stop early and promise more, it produced exactly that: a small first pass, the real work in pass 2, then a trickle. The pass shape is the tell. Nothing was ever too big to write; something was too easy to defer.

So the loop is gone and the agent drives. One call over the whole 1,503-row source, and the role prompt says plainly that no second chance exists and nothing will ask it again.

#### What the role prompt hands it in place of the loop

Removing the loop without replacing it would only move the failure, so the prompt supplies the three things the loop was pretending to provide:

- **A procedure.** The source is fixed-width and every row is addressable, which makes this **a sweep with a known start and a known end, not a search**. Work it front to back, by row. A search terminates when the interesting material runs out; a sweep terminates at the last row. This also carries the indirect-speech instruction above — speech in prose is invisible to a scan and visible only to a reader who is on the row, reading the sentence on it.
- **A position.** Every entry already carries its `extent`, so the agent's own output is the record of where it has reached, and the last extent it wrote is where it continues from. The cursor was never missing. It was never named as one — and now it sits in the agent's hands rather than in a loop's.
- **A completeness test it can apply to itself**, in the shape of the ones that demonstrably work elsewhere in this system — see [[states_agent]]'s *would this still be true of them asleep, clean and undressed?* Here it is: **is there a row between my first extent and my last that holds speech I did not extract?** Then the half the live failure turned on: **does my last extent reach the last row of the source?** Both are answered against row numbers rather than against a sense that the file looks finished.

> [!warning] The named failure: stopping early while believing you are done
> It does not feel like failing, which is why the run never fell over. The exchanges thin out. The later rows give up fewer entries than the earlier ones did. The dialogue that made an impression was near the front and it is all written down now, so the file reads finished — it reads finished because the *reading* finished, not because the source ran out. The directive that blocks it: **the last row of the source is the end of the job, and nothing else is.** Not the last interesting exchange, not the point where it starts feeling complete.

#### The coverage it declares when it closes

The single-call rewrite fixed the abandonment: the loop-driven run stopped at r0857, the single call reached r1492. What it did not fix is the sweep that **stops and restarts**, which leaves a different and quieter mark. The live run left three holes — 47 quoted, speaker-tagged lines around r1005-r1055, r1102-r1115 and r1427-r1433 — and every row in them is as easy to read as the rows on either side. Nothing was hard there. The sweep was not running there.

The last `extent` cannot catch that, because it is the *last* one and the holes are in the middle. So the answer closes with a claim rather than a position:

```json
"coverage": {
  "last_row_examined": "r1503",
  "source_last_row": "r1503",
  "silent": ["r1140-r1176", "r1276-r1312"]
}
```

`last_row_examined` beside `source_last_row` is the abandonment check the role prompt already asked the agent to run, written down where a reader can run it too — and the pair is strictly better than the last `extent` alone, because a source whose closing pages are pure description ends with an honest gap and the two fields distinguish that from stopping.

`silent[]` is the part that reaches the middle. Every stretch of more than fifty rows that produced no entry is listed, and listing one **is a claim that those rows were read and report no saying**. That claim is checkable by anyone holding the source. An unread stretch either shows up here as a false claim somebody can catch, or it does not show up and the numbers above it do not meet. Both are visible, which is the whole difference from what happened: the three holes were invisible in a file that was clean, sequential and well-formed.

Nothing in the runner reads `coverage` — unknown keys are kept, so it lands in the agent's recorded output and is read by a person or by a later gate. That is deliberate for now. A gate check comparing the two row numbers is cheap and is the obvious next move; see Open.

#### `has_more` survives as a report, not a trigger

The field stays in the mandate and its meaning inverts. `true` no longer means *ask me again*, because nothing will. It means **I did not finish my job**, said on the record — a line on the run report and a finding for the gate. Keeping it is what stops a short extract from being silent, and silence is the failure this whole design exists to prevent: every agent that reads a truncated dialogue index sees a clean, well-formed file and has no way to know the last third of the source was never extracted.

There is still no band on this agent. It is counting what is there, and a ceiling on an index is a licence to drop.

### `tone` and `delivery` are separate, and both are **per line**

`tone` is the emotional register — bitter, tender, evasive. `delivery` is the physical fact of the saying — cut off mid-word, muttered under other noise, said while walking away. Frames need the second and pacing needs the first, and an agent asked for one field collapses them into adjectives.

Both are **departures from a baseline that lives elsewhere**. [[cast_agent]] declares `voice`: how Sett speaks in general, his habitual register, his diction. This lens records how Sett speaks in *this* line. The two are read together — a flat `tone` against a warm `voice` is the whole content of a moment.

Directive: *state tone and delivery as they differ from the speaker's declared `voice`. If every line of a character reads identically to their baseline, you have copied the cast entry instead of reading the scene.* Stated from the other side, on [[cast_agent]]: *`voice` is the constant; the line-level departure is `dlg_`'s and never yours.*

### Cost pressure — and why it survives it

This agent emits an entry per line in the source, which makes it the highest-volume call in the front half and the obvious candidate to test on **deepseek-v4** — the cheap tier, the one waves 5 and 6 run on.

It runs on **grok 4.3**, and the roster's *(test cheaper)* was a proposal that building it answered. Its position raises the stakes rather than lowering them. The indirect-speech instruction is the subtlest in the system: it asks the model to recognise speech with no quotation marks, no tag and no formatting cue, in the middle of ordinary narration. A cheaper model that half-follows it does not fail loudly — it returns a clean, plausible, well-formed dialogue file with the narrated speech missing, and now six wave-3 lenses build on that file believing it complete. That is not a decision made inside a specification, which is the property that puts an agent on DeepSeek, so volume alone was never going to move it. See [[Context Assembly v1.5#4 · Model assignment]].

It could not move alone in any case: the model is derived from the **wave** in `waves/spec.py` rather than declared per agent, so a high-volume lens cannot drift onto the cheap tier one column at a time. Wave 2.5 holds this agent and nothing else, so moving it is moving the wave — which is at least a decision somebody has to make on purpose.

Directive for the measurement, if it is ever taken: *score a cheap run on indirect entries only. Quoted-line recall will look fine on any model and tells you nothing.*

## Must not

- ❌ paraphrase, clean up, or "improve" a quoted line — on `quoted`, `line` is verbatim
- ❌ write words into `line` on an `indirect` or `implied` entry that the source did not write — copy its sentence; the speech it withheld is [[dlgx_agent]]'s at 3.2
- ❌ invent a saying the source does not report, in any mode
- ❌ decide which lines matter — every saying gets an id
- ❌ drop a line because its speaker is uncertain, unnamed, or absent from the registry — record it and report the gap
- ❌ mint a person to hold a line — [[cast_agent]] owns existence, and `speaker_gap` is how absence is said
- ❌ describe the relationship between speaker and addressee — [[relation_agent]] at wave 3, which now cites these ids
- ❌ place a line in an event or a scene — [[chrono_agent]] claims it at wave 3
- ❌ mint `dlgx_` ids — [[dlgx_agent]] authors dialogue at wave 3.2, and it does not touch your nodes any more than you touch its namespace
- ❌ stop before the last row of the source, for any reason
- ❌ treat `has_more: true` as a request for another call — there is no other call, and the flag reports that the job was not finished

## Open

- **Non-verbal replies.** A shrug that answers a question. It carries dialogue's function but has no line — probably [[movement_action_agent]]'s `micro`, but the exchange breaks if nobody records it.
- **Multi-file sources.** `dlg_` numbering across concatenated files — sequential over the whole grid, presumably, since the grid already has stable offsets.
- **Does the claim rule need enforcing?** A `dlg_` claimed by no `chr_` event is now readable as a drop. Worth a gate check at 3.5, or is reading it by eye enough?
- **Cheap-model threshold.** What indirect-recall figure would justify the switch? Nothing below parity, given what a miss costs six lenses downstream.
- **Does a complete extract fit one answer?** The truncated run wrote 311 entries in 40,919 tokens — roughly 130 tokens an entry — against a **131,072** ceiling, and it was never anywhere near it. Extrapolated, a source needing nine hundred entries lands around 120k and one needing twelve hundred does not fit. Size was demonstrably not what went wrong here, but with the loop gone the ceiling is the only backstop left, and the first run to genuinely hit it will say so with `has_more: true` and a named last row. That report is precisely why the field survives.
- **Should the gate check coverage by row?** The agent now declares `last_row_examined` and `source_last_row` and nothing reads them. A gate comparing the two would catch an abandoned sweep without re-reading the source — cheap, and it is the one drop that is otherwise invisible. A second check reading `silent[]` against the grid's non-blank rows would catch the stop-and-restart holes as well, and that one does re-read the source.
- **Does `speaker_gap` want to be a top-level report rather than a field per entry?** It is on the entry so that one fact lives in one place, and a reader aggregating it gets the list for free. The argument the other way is that [[assistant_agent]] would rather read one block than scan 900 nodes. Lean: leave it on the entry and let a gate hunt do the aggregation, which is where every other cross-reading in this system lives.
- **Does [[dlgx_agent]] now write for an `xtr_`?** Its prompt still says `speaker` is a `cast_` id and never an `xtr_`, and the author's direction is that authored lines may give extras simple lines for liveliness. That boundary is 3.2's to move, not 2.5's, but the two notes currently disagree and one of them is wrong.
- **Does `access` need per-scene resolution?** A narration that enters Ren throughout may still be locked out of her for one stretch, and a single declaration cannot say so. Lean: **once per narrating position.** A genuine change of access is a change of position, which is a second narration run with its own entries — and per-scene resolution would put this lens in the business of segmenting, which is [[scene_agent]]'s at wave 4.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[cast_agent]] · [[chrono_agent]] · [[relation_agent]] · [[narrative_agent]] · [[thematic_agent]] · [[faction_agent]] · [[scene_agent]] · [[viewer_agent]] · [[Dialogue Coverage]] · [[Creative Freedom]]
