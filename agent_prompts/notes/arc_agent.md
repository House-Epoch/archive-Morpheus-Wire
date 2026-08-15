---
aliases: [arc agent, arc_agent, change lens, arcs]
tags: [type/agent, project/story-atom, plan/v1.5, wave/3.5]
created: 2026-08-08
updated: 2026-08-09
wave: 3.5
kind: interpret
namespace: arc_
model: grok-4.3
---
# arc_agent

> **The prompt itself:** [[prompts/arc_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 3.5. Fan-out — one call per `cast_`. Traces what changes in a person. 🌱

> [!abstract] An arc is relations that moved
> Change is not an adjective you attach to a character at the end. It is a set of `rel_` spans that opened or closed, at named `chr_` ids, with something given up for each. That is why this can be a lens rather than an assertion — [[relation_agent]] already recorded the movements as facts, and this agent states what they add up to.

> [!important] And it is who the person is between the turns, which is the half nothing else in the graph holds
> The turns are a skeleton. `chr_` says what happens and when; `mov_` says how a happening is physically performed; `state_` says what somebody is wearing. **Nothing says who the person doing it is** — settled or coming apart, pressing or holding back, taking up room or taking up less than they did — and between two turns there are thirty events composed by agents that have a `from`, a `to`, and no way to know which is currently true.
>
> `progression[]` closes that. Prose bullets in order, each bounded to the run of `chr_` it covers, carrying emotional position, default behaviour, response to pressure, wants and avoidance, relationship posture, decision style, broad bearing, and whether any of it is shifting or holding. One bullet is **one coherent phase**, which may be one event or forty.
>
> It is a span laid **over** the index and never a finer grain for it. Arc does not subdivide, re-cut or renumber `chr_` — a progression bullet per event is the chronology rewritten as a diary, at the same grain, with the one thing only this lens can supply displaced by a second copy of what everybody already has.
>
> And it is character, not performance. Broad bearing across a phase is this lens's; a gesture at an instant belongs to [[movement_action_agent]], the picture to [[frame_agent]], the moving image to the video layer. The test is whether the sentence could be true across the whole phase.

> [!info] Walkable from both ends, and one of the two has to be computed
> `graph/derive.py` carries `arc_.progression` as an `applies_over` pointer with `bounds=("from_chr", "to_chr")` — the first row in the table whose relation is a **range** rather than an enumeration. Materialising it writes the two endpoints and not the events between them: expanding a range into an edge per event would put hundreds of rows per arc in the store saying what two already say, and the range would stop being recoverable from them.
>
> So `arc_` → `chr_` is an ordinary edge walk, and `chr_` → *the arcs live here* is a containment test — `navigate.active_progression`, over `canon.in_ordinal_span`. The zero-padding §6 requires is what makes that a text comparison.
>
> The same distinction reaches the payload: `context/working_set.py` reads whole pointers rather than field names, because a phase read as an enumeration joins the chunks at either end of itself and silently misses every chunk in the middle.

## Role

Answers **what is different about this person by the end, and exactly where it turned**.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source *(in the shared prefix; this lens does not read it)* |
| 3 | wave-1 registries — `aes_` `vis_` `cul_` `spc_` |
| 4 | wave-2 registries — `cast_`, `loc_`, `prop_` |
| 4b | `dialogue_extract` — every `dlg_`; `authored_dialogue` — every `dlgx_` from wave 3.2, empty under STRICT |
| 5 | wave-3 registries — `rel_`, `chrono_index` with lanes, `thm_`, `fac_`, `nar_` |
| 7 | **role prompt** — turns, cost, the manufactured-arc failure |
| 8 | output mandate |
| 9 | **the slice** — one `cast_` id |
| 10 | the ask — one line |

**What it actually needs** is `rel_` — this is the key input. Every relation with this character as an endpoint, with its `span`, plus the `chr_` ids those spans resolve against. `cast_` supplies the personality the change is measured from, `dlg_` supplies what they say about themselves, `thm_` supplies what the piece is arguing, and `fac_` supplies standing that can move independently of any person.

It reads **no source**. Everything it needs was read once, at wave 3, by six lenses that had the text in front of them. See [[Context Assembly v1.5]].

### Fan-out shape

One call per `cast_`. This is the fan-out v1 spent on entity enrichment, spent on the story layer instead — one character, full attention, everything about them in view at once.

## An arc is for featured cast, and for nobody else

[[cast_agent]] sorts every body into three tiers and only one gets an arc. **Featured cast** is the phrase both prompts now use for `cast_`, so the two describe the same tier in the same words.

| Tier | Prefix | Arc |
|---|---|---|
| **featured cast** | `cast_` | **yes** — one arc, one call |
| **extra** | `xtr_` | no |
| **crowd** | `crd_` | no |

The reason is structural rather than a judgement of importance. **An arc is a change measured across the whole piece, and an extra is present for one scene** — there is no interval to measure over, so an arc for an extra is a claim the story never makes. A crowd is one visual object, and a mass whose mood turns is a scene fact the frames carry.

> [!warning] The live run wrote eleven arcs and six of them were empty
> [[cast_agent]] declared eleven `cast_`, no `xtr_` at all, and two `crd_`. Six of the eleven were bit parts — `cast_bridge_worker_1`, `cast_bridge_worker_2`, `cast_fish_cook`, `cast_hunters_companion`, `cast_older_hunter`, `cast_elderly_dancer` — and every one came back with `turns: []`, `relations_moved: []`, `standing_moved: []`, `cost: "None."`, `shape: flat` and a `to` copied word for word from the `from`. Those nodes are in the graph looking like readings.

So the prompt now opens the call with a question rather than a task: does the piece make a claim about this person changing at all? No `rel_` movement, no `chr_` turn and one declared appearance means it never followed them — **emit no node**, and say the `cast_` reads as an `xtr_` mis-tiered at wave 2. Relations that move and standing that changes, ending where they began, is a real `shape: flat` and gets written.

The distinction that had to be stated is that those two look identical on the page and are opposite findings. `flat` says *this person was pressed and did not move*, which is one of the most useful things this lens reports. Silence says *nothing pressed on them*, and its honest form is no arc. Without that line `flat` becomes the drawer everything unanswerable gets filed in, which is what it was.

Nothing in the code demands a node per call — `graph/derive.py` accepts `arc_` → `_CAST`, which includes `xtr_` and `crd_`, and no `diagnose` check counts arcs against cast — so the tier rule is prompt-level in both directions, and the emptiness of a declined call is the record.

## Emits

| Field | Contents |
|---|---|
| `arc_id` | `arc_ren` |
| `cast_id` | whose |
| `progression[]` | who this person is across the story, in order — `from_chr` / `to_chr` bounding one coherent phase, `text` carrying the character truth for it |
| `from` / `to` | the position they hold at the start and at the end — belief, allegiance, self-account, capacity |
| `turns[]` | the `chr_` ids where it moved, each with what moved and why |
| `relations_moved[]` | `rel_` ids whose `span` ended or began at a turn |
| `standing_moved[]` | membership and allegiance `rel_` ids that opened, ended or inverted, each with the `fac_` id this lens resolved it to |
| `states_crossed[]` | `state_` ids that make the change **visible** |
| `cost` | what the change took from them |
| `shape` | rise · fall · flat · circular · fractured · corrupted |
| `visible` | does the piece *show* this change, or only imply it |

## Canon

One named namespace, one arc per `cast_`, and the slug is the cast slug.

| | |
|---|---|
| Prefix · form | `arc_` · named |
| Good | `arc_ren` for `cast_ren`; `arc_ren_smith` for `cast_ren_smith` |
| Bad | `arc_the_harbourmaster` — a fresh reading of the name instead of the slug cast already froze |
| Tags | `wave/3.5` `kind/interpret` `authored_by/arc_agent` `locked/` |

The rule that bites here is that **the slug is copied, not derived.** One arc per person makes this namespace owner-scoped in everything but shape, without repeating the prefix — so take the cast slug verbatim, disambiguation included, and never re-slug from the name. A second arc for a later phase of the same person is not a second id; it is turns on the one arc.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### An arc is relations that moved

`rel_` entries carry `span`s, so a relationship that ended at `chr_0041` is already recorded as a fact with coordinates behind it. The arc is the story-level statement of what those movements amount to — and it is anchored, because every turn names the relation that moved and the event where it moved.

Directive: *before you describe a change, find the `rel_` ids and the `chr_` ids where it happened. An arc that cannot name where it turned is a character summary wearing an arc's clothes.*

### Faction standing changes too, and it is often the most legible turn

A `rel_` of family **membership** or **allegiance** running from a `cast_` to a `fac_` is an arc turn when it ends. Sett stops being of the harbour guild at `chr_0052` — that is not a mood, it is a standing, and it has consequences every other lens can see: who speaks to him, where he can go, what he is owed. Interior turns are argued for; a standing that ends is simply true.

Directive: *check every `fac_` edge before you look at anything interior. A membership that lapses is the cleanest turn in the piece.*

### `states_crossed[]` is the bridge to what is drawn

[[states_agent]] authored appearance states with causes at wave 3. An arc that crosses states is a change the piece can **show** — she comes in out of the rain, she is no longer in uniform, the coat is gone. An arc with no states crossed is an interior change with nothing visible attached to it, which is a real thing and worth flagging as such via `visible`.

A `state_` is **a difference in physical appearance and nothing else**, and this lens has to hold that reading or `states_crossed[]` stops meaning anything. The temptation here is the opposite of [[states_agent]]'s: not to write a mood as a state, but to cite a state as though it were the scene it appears in — *in the rain after the squall* is a wet coat, and citing it because the turn happened in that scene is citing the wardrobe as evidence. The `chr_` id is the evidence; the state is what the change looks like.

Same relationship v1 had between arcs and [[Appearance States]], now running in the correct direction: states exist first, and the arc points at them.

### `flat` is a real answer

Most characters do not change, and the failure here is manufacturing an arc for everyone because the field exists. A `shape: flat` arc that records *what stayed fixed under pressure* is more useful than an invented rise — a character who does not move is often the thing other characters move against.

Directive: *a person who ends where they started has a flat arc. Record what held. Do not find a change to fill the field.*

### `cost` prevents the free transformation

A change that cost nothing did not happen. The field forces the agent to name what was given up — a relationship, a belief, a capability, a place they can no longer go. Where it genuinely cost nothing, that is itself a statement about the piece and should be said.

### Per-character calls will disagree with each other

Two arcs built independently can describe the same moment incompatibly. That is expected and **not corrected here**; nothing merges two arcs mechanically. Nor does a wave cross-read them — `contradiction_agent` was retired as a wave, and the cross-reading survives as [[assistant_agent]]'s **gate report**, produced on demand rather than on a schedule. The disagreement is held in the graph until somebody opens a gate and asks for it.

## It runs blind beside two siblings

[[movement_action_agent]] and [[viewer_agent]] are in wave 3.5 with it and it reads neither. The trade is deliberate: movement describes physical change, arcs describe interior change, and they are joined afterwards by the `chr_` ids they both cite. Viewer knows what the audience holds; arcs know what the character became. Three independent readings of one wave-3 substrate compose better than a chain in which each inherits the last one's conclusions.

## Must not

- ❌ author events not in `chrono_index`
- ❌ author or amend states — [[states_agent]] owns `state_`; this agent points at them
- ❌ mint or move a `rel_` — [[relation_agent]] owns edges and their spans
- ❌ describe the thread the arc runs through — [[thematic_agent]], at 2.7
- ❌ read [[movement_action_agent]] or [[viewer_agent]] — they are running now
- ❌ manufacture a change to fill a field
- ❌ subdivide, re-cut or renumber `chr_` — a phase is a span over the index, not a grain for it
- ❌ write a progression bullet with no range, or a range with no prose
- ❌ restate the events in a progression bullet — the index is already in every downstream payload
- ❌ write choreography, staging, an expression at an instant, a shot or a duration into a progression
- ❌ emit a node for a `cast_` nothing pressed on because `progression[]` gives it something to say
- ❌ mint an arc for an `xtr_`, a `crd_`, or a `cast_` the piece shows once and never moves
- ❌ use `shape: flat` for a person nothing pressed on — `flat` is a finding about resisted pressure, not a place to file silence

## Open

- **Arcs for extras and crowds — settled: no.** The tier means no change is tracked. A crowd whose mood turns is a scene fact, not an arc. Settled up into its own section above, with the mis-tiered `cast_` case added, because the lean was never stated in the role prompt in the words [[cast_agent]] uses for the tiers.
- **Relationship arcs.** A change *between* two people rather than inside one — a `rel_` with spans already holds it. Does it also want an `arc_`? Leaning no; the edge is the record, and two per-character arcs will both point at it.
- **Faction arcs.** A `fac_` that itself changes — splits, is absorbed, loses its charter. Not a `cast_`, so it gets no call. Possibly [[faction_agent]] should carry spans of its own.
- **Off-page change.** Someone who returns different after an unshown interval. The turn is a gap in [[chrono_agent]] — worth pointing at explicitly rather than attaching to the event on either side.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[relation_agent]] · [[cast_agent]] · [[states_agent]] · [[faction_agent]] · [[chrono_agent]] · [[viewer_agent]] · [[movement_action_agent]] · [[assistant_agent]] · [[thematic_agent]] · [[Appearance States]]
