> **Historical reference (before graph authority v2).** Viewer protocols described here are retired and do not govern current execution. Current authority is `storyatom/contracts/graph_authority.py`; optional text context is `storyatom/context/audience.py`.

---
aliases: [viewer agent, viewer_agent, audience trace, knowledge trace, disclosure]
tags: [type/agent, project/story-atom, plan/v1.5, wave/3.5]
created: 2026-08-08
updated: 2026-08-08
wave: 3.5
kind: interpret
namespace: vw_
model: grok-4.3
---
# viewer_agent

> **The prompt itself:** [[prompts/viewer_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 3.5. Grouped, parallel with arc and movement. Traces what the audience is given, and when. 👁️

> [!abstract] It traces the story's disclosure, not the cut's
> Every other agent tracks what is true in the story. This one tracks **what the audience has been given, and when** — and therefore what they do not yet know, which is where tension actually lives. Moving it to 3.5 changes its job: it traces disclosure over the **event set in story order**, before the medium decides. That makes it scope-independent, and it turns the trace from a *report on* segmentation into an *input to* it.

## Role

Answers **what does the source disclose, at which event, and what is it doing to whoever is receiving it**. Knowledge, silence, asymmetry, tension and delivery — one entry per chrono event.

Because it is authored before wave 4, [[scene_agent]], [[cuts_agent]] and [[page_agent]] can all see what the source gives away and when, and reorder it **deliberately** rather than discovering the consequence after the fact.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source *(in the shared prefix; this lens does not read it)* |
| 3 | wave-1 registries — `aes_` `vis_` `cul_` `spc_` |
| 4 | wave-2 registries — `cast_`, `loc_`, `prop_` |
| 4b | `dialogue_extract` — every `dlg_`; `authored_dialogue` — every `dlgx_` from wave 3.2, empty under STRICT |
| 5 | wave-3 registries — `chrono_index` with lanes, `nar_`, `lore_`, `rel_`, `thm_` |
| 7 | **role prompt** — cumulative holds, deliberate silence, the everything-is-a-reveal failure |
| 8 | output mandate |
| 9 | no per-target slice — sequential assigned `chr_` intervals with prior holds |
| 10 | the ask — one line |

**What it actually needs** is `chr_` with lanes — the trace is a walk over that list — plus `nar_` for which thread a disclosure belongs to, `dlg_` for what is said aloud versus known, and `lore_` for **contested accounts**, which is where knowledge and truth come apart. `rel_` supplies who could plausibly know what; `thm_` supplies what a withheld thing is withheld *for*.

It reads **no source**. The trace is over the event set, not over the prose.

## Emits

One `viewer_trace`, one entry per chrono event, in story order.

| Field | Contents |
|---|---|
| `vw_id` | `vw_0114` |
| `chr_id` | the event this entry annotates |
| `holds[]` | what the audience knows by now — carried forward, cumulative |
| `disclosed[]` | what this event newly gives, and how: `shown` · `stated` · `implied` |
| `withheld[]` | what the piece is actively keeping back at this point |
| `asymmetry[]` | who on the page knows less or more than the reader — dramatic irony, made explicit |
| `tension` | what the audience is waiting for or afraid of, in prose |
| `delivery` | reveal · confirmation · escalation · relief · restatement · misdirection |
| `retrace_of` | on a re-trace after a cut, the `vw_` id this re-reading is derived from — absent on the story-order trace |

## Canon

One ordinal namespace, and it does not set its own sequence — it borrows chrono's.

| | |
|---|---|
| Prefix · form | `vw_` · ordinal · keyed to `chr_` |
| Good | `vw_0117` annotating `chr_0117` — the ledger comes out of the drawer, and the audience sees it before Ren does |
| Bad | `vw_0001` sitting against `chr_0117` — a number this agent counted for itself |
| Tags | `wave/3.5` `kind/judge` `scope/` `authored_by/viewer_agent` `locked/` |

> [!important] A `vw_` with no matching `chr_` is an error
> The trace is one entry per chrono event, so the number **is** the event's number and nothing else. Mint an independent sequence and the two files stop lining up the moment [[chrono_agent]] leaves a hole — and holes are guaranteed, because a deleted event is never renumbered to close one. Where `chr_0118` does not exist, `vw_0118` must not exist either.
>
> That binds the **story-order** trace, which is the one that walks the event set. The re-trace after a cut is not a second entry per event, does not borrow chrono's number, and is keyed by `retrace_of` instead — argued below.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### The `holds[]` list is cumulative, and mostly it does not change

The characteristic failure is treating every event as a revelation, because a summary of an event always sounds like news. Most events disclose nothing; they escalate, restate, or delay.

> **Test:** a `vw_` entry identical to the previous one except for `tension` is a **correct and common** answer. If `disclosed[]` is non-empty on most events, the agent is summarising the plot rather than tracing knowledge.

Directive: *carry the list forward unchanged unless this event actually put something new in the audience's hands. Restatement is not disclosure.*

### Dramatic irony becomes a field

`asymmetry[]` is the payoff of holding a cumulative memory at all. The reader learned about the ledger at `chr_0014`; `cast_sett` still has not, and will not until `chr_0052`. That gap is stated per event, and every scene played across it inherits its charge from it.

Nothing in v1 could express this — [[Knowledge State]] was declared per scene by a segmentation agent inferring it as it went, with no record of what the reader was already carrying.

### `withheld[]` is deliberate silence, not everything unknown

The audience does not know a million things. `withheld[]` is only what the piece is **actively keeping from them** — a question it has raised and not answered. Prompt the distinction explicitly or the field becomes a list of trivia.

`lore_` earns its place here. A contested account is the sharpest kind of withholding: the piece has given two versions and refused to say which, and the audience holds a *dispute* rather than a fact.

### Lanes make disclosure order legible

A flashback lane means the audience may learn something *before* the characters in the present lane experience it, or long after. Reading lanes alongside the event list is the only way to tell a reveal from a restatement in a non-linear piece — and non-linear pieces are exactly where knowledge tracking matters most.

### `delivery` feeds frames

A reveal and a restatement of the same content are composed differently — the reveal gets the panel, the restatement gets the corner of one. Naming the delivery mode is a judgment [[frame_agent]] cannot make locally, because a frame sees only its own event.

### The trailer problem, plainly

A trailer's entire job is reordering disclosure. So the trace this agent hands [[cuts_agent]] describes a sequence the cut will deliberately destroy — a reveal moved to first position, a resolution shown before its setup, an image lifted out of the only context that explained it.

That is now a **feature, not a defect**. The cut can see exactly what it is subverting. A trailer that moves `chr_0052` to the front knows, from this trace, that it is surrendering an eleven-event withhold to buy an opening image, and can decide that on purpose.

### The re-trace after a cut continues the sequence

A trailer, and any non-linear feature cut, earns a second pass, because the rendered order is deliberately not story order and the disclosure the audience actually receives is therefore not the one traced here. Keep it thin: `delivery` and `tension` only, with `holds[]` recomputed from the reordered sequence.

> [!danger] The re-trace must never re-emit an existing `vw_`
> Re-issuing `vw_0052` for the cut's reading supersedes the story-order entry it was derived from and destroys it — and the derivation is the whole point, since the only reason to trace before the cut is to be able to read what the cut did to the disclosure. [[Canon and Naming v1.5]] forbids it independently: an ordinal is **never reused**, and a deleted id leaves a hole because the hole is information.

So the re-trace **continues** the `vw_` sequence, taking new ordinals past the last one the story-order trace minted, and every entry carries `retrace_of` naming the `vw_` this re-reading is derived from. It still names the `chr_id` it re-reads; what it no longer does is borrow that event's number. Both traces then stand side by side, and the cut's disclosure can be read against the story's — an eleven-event withhold surrendered to buy an opening image shows up as a pair of entries that disagree, rather than as an entry that was quietly overwritten.

## Must not

- ❌ segment, order or group events — wave 4 owns that; this is an input to it
- ❌ author content — nothing new enters the story here
- ❌ prescribe shots — it says what a moment is doing; [[frame_agent]] decides how
- ❌ score or rate tension numerically — prose, per event
- ❌ read [[arc_agent]] or [[movement_action_agent]] — they are running now
- ❌ resolve a contested account — [[lore_agent]] records both; this records that the audience holds both
- ❌ re-emit an existing `vw_` id on a re-trace — the sequence continues, and `retrace_of` carries the link

## Why not later

It was previously placed after the cut, on the argument that audience knowledge depends on final delivery order. That is true and it is the wrong conclusion. Authored after the cut, the trace can only *report* what the cut did. Authored before it, the trace tells the cut what it is working with — every scope reads the same disclosure structure and each decides what to do to it. A property of the source, offered to whichever medium takes it.

## Open

- **Character knowledge as its own trace.** `asymmetry[]` implies tracking per-character knowledge. That may want to be its own artifact rather than a field, since [[relation_agent]] spans already half-describe who could know what.
- **Reveals that land before their setup.** Structurally impossible in story order, common after a cut. This agent can now flag the *risk* in advance rather than the fault afterwards.
- **Fan-out grain.** Sequential assigned `chr_` intervals keep `holds[]` coherent without asking one call to swallow the whole chronology. Chunked continuation is runner-owned, never `has_more`. A partial interval is a failed call. Post-cut re-trace remains a separately invoked mode.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[chrono_agent]] · [[narrative_agent]] · [[lore_agent]] · [[dialogue_agent]] · [[arc_agent]] · [[movement_action_agent]] · [[scene_agent]] · [[cuts_agent]] · [[page_agent]] · [[Knowledge State]] · [[Pacing]]
