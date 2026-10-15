---
aliases: [panel agent, panel_agent, panels, comic panels, gutter]
tags: [type/agent, project/story-atom, plan/v1.5, wave/5]
created: 2026-08-08
updated: 2026-08-08
wave: 5
kind: compose
namespace: panel_
model: deepseek-v4
---
# panel_agent

> **The prompt itself:** [[prompts/panel_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 5. Fan-out — one call per page, in parallel. **Comic scope only.** Breaks a page into the panels it is made of. ▦

> [!abstract] The page is composed as a whole
> This is a per-**page** call, not a per-panel one, and that is the whole design. Panel size is a share of a fixed area: give one panel the top half and every other panel on that page is now smaller. Authored panel by panel, the layout is a sequence of local decisions that add up to a grid. Authored in one call, it is a single decision. v1 gave its pages phase the **largest completion budget in the system — 100,000 tokens** — for exactly this reason, and it fits because a panel is authored at *concept* level rather than previz.

## Role

Answers **which panels this page is made of, how big each one is, and what the reader has to supply between them**. It takes one page from [[page_agent]] and elaborates it. Each panel becomes exactly one `frame_` at wave 6.

> [!info] That 1–1 is a fact about comics, not a rule the pipeline imposes
> Under the film scopes an `evt_` is the unit of *happening* and a `frame_` is the unit of *rendering*, and they are not the same: [[frame_agent]] may cover one moment in more than one picture, and how many is stated in that run's own payload rather than here. A panel has no such headroom, because **a panel already is a single drawn image**. The coverage decision was made here, when this agent decided the panel existed at that size; there is nothing left downstream to decide. See [[Scope]].

### It is handed no cap, and on this medium the budget buys nothing at all

Where a job carried a `frame_budget`, the comic payload used to address this agent by name — *about four `panel_` per `chr_`*, and a total across the issue — and the role prompt said nothing about it. That is the same hazard [[beat_agent]] has a whole section for: a number in a payload reads as a limit unless it is told plainly that it is not one, and an agent that reads an expectation as a ceiling stops short of finishing a page to stay under it, with nothing reporting that it did.

Both halves of that have now changed. The budget's arithmetic buys **beats at wave 5**, and this scope's wave-5 unit is not a beat — a `panel_` *is* the drawn image, banded 1–1, so three quarters of a frame budget expressed in panels would contradict the identity that band states. `RunPolicy.allows_beat_budget()` is false for comic, so the payload no longer prints a decomposition figure here at all: it says *this budget caps nothing on this scope*. The prompt says the one cap in the system is [[beat_agent]]'s, at wave 5 of a film scope, per scene — and that neither the agent nor the medium is this one.

The one exact number here is unchanged and is a different instrument: `panel_budget` is a **tiling**, filled exactly, whatever any total elsewhere in the payload comes to. Those two must not be read as one, and the prompt keeps them apart in as many words.

### The one-drawing test came down a wave, and this is where it belongs

> [!abstract] *one, not none and not three*
> The test used to sit on the comic overlay to [[chrono_agent]], as *a bullet has to resolve to one drawing*. It was one wave too high: it made the drawn image the definition of an **indexed bullet**, at the wave whose unit is the motion of the story and which has never seen a page. Under the settled arrangement wave 3 indexes movement and the wave-5 unit is what cuts a movement down — and on this medium the wave-5 unit *is* the drawing. So the test is this agent's, and it is the one agent that can answer it, because it holds the whole page and it is authoring the pictures themselves.

The two directions are kept apart deliberately, because they are not the same failure.

**Not none** survives unchanged in substance — *cast_lyra decides not to argue* is a moment with nothing in it, and it gets drawn as a person standing still. What is added is the alternative: where a movement has no visible half at all, the answer is the gutter and a `gutter_jump`, not a panel of an interior. That instrument already exists here and the live run filled it on 34 of 47 panels.

**Not three** inverted when it moved. At wave 3 it was an instruction to *split the bullet*: *cast_sett leaves loc_office, crosses the yard and knocks* was three bullets. At wave 5 it is an instruction to **expand** — the bullet arrives whole and correct, and breaking a movement into the pictures it takes is the entire job of this wave. The same sentence at the two waves means opposite operations, which is the clearest evidence available that it was in the wrong place.

What is left at wave 3 is the resolution and the visibility, and the comic overlay's `sweep_close` figure changed to match: it counts **bullets naming no visible participant** rather than bullets that do not resolve to exactly one drawing. The old figure asked an indexer to count drawings it was not authoring.

## Which branch this is

| Scope | Wave 4 | Wave 5 |
|---|---|---|
| film scopes | [[scene_agent]] | [[beat_agent]] |
| trailer | [[cuts_agent]] | *skipped* |
| comic | [[page_agent]] | **`panel_agent`** |

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source |
| 3 | wave-1 registries |
| 4 | wave-2 registries — `cast_` with `age_` and `state_`, `loc_` with its wrap, `prop_` with modes |
| 5 | wave-3 registries — `chrono_index`, `dialogue_extract` **with the `dlgx_` lines authored at 3.2**, `narrative_registry` |
| 6 | the cut so far — the full page set from wave 4, plus the `mov_` registry from 3.5 |
| 7 | **role prompt** — layout as one decision, the gutter, the storyboarding failure |
| 8 | output mandate |
| 9 | **the page slice** — this page, its budgets and its turn hook, then **the working set** |
| 10 | the ask — one line |

**What it actually needs.** Its page · `chr_` · `dlg_` · `dlgx_` · `mov_` · `state_`. The page supplies the boundary, the budgets and the turn hook the last panel has to deliver; the events supply the material; the dialogue extract supplies the lines and the lettering styles — `dlg_` where the source quoted, `dlgx_` where [[dlgx_agent]] wrote it at 3.2; the movement registry supplies the motion each panel is an instant of.

> [!info] The working set at segment 9
> Row 9 used to name the page's `chr_`, `dlg_` and `dlgx_` **ids** and stop there, leaving the objects behind them a hundred thousand characters up the payload. Segment 9 now appends a working set: those same objects, resolved — the events, their lines, the `mov_` authored against them and the `state_` entries of the cast the page carries. It is a join on ids the slice already carries and never a selection — nothing ranked, shortened or scored — and it is bounded by this agent's load-bearing column in the roster, which is what makes that column operative rather than advisory. It duplicates the registries above deliberately, because the prefix has to stay byte-identical for the cache to hold and segment 9 is per-call by construction.

### Fan-out shape

One call per page, launched in parallel — pages are independent once composed. Segments 1–8 are byte-identical across the fan-out; only the page slice and the ask vary. Prime the cache with one call before opening the parallelism.

## Emits

One panel set per page, in reading order.

| Field | Contents |
|---|---|
| `panel_id` | `panel_page_0021_0001` |
| `page_id` | the page it belongs to |
| `order` | reading order within the page |
| `size` | the share of the page it takes — **the rhythm decision** |
| `shape` | wide · tall · inset · bleed · borderless |
| `description` | what is happening **at this instant** |
| `cast_age_state[]` | the composite pointer — `cast_` **at** `age_` **in** `state_` |
| `prop_state[]` | `prop_` **in** `mode_` |
| `location` | `loc_` / `subloc_` |
| `dialogue[]` | a **structured reference** per line — `{"id": <a `dlg_` or `dlgx_` id>, "lettering": <its lettering style>}`. The key is `id`, never `cid`: a line is [[dialogue_agent]]'s node and this points at it |
| `sfx_lettering[]` | sound rendered *as drawing* — it occupies picture area |
| `motion_phase` | which phase of which `mov_` |
| `gutter_jump` | what happens in the gap **before** this panel — the reader completes it |

## Canon

One namespace, **owned by the page**, delivery-ordered inside it — reading order down the page.

| | |
|---|---|
| Prefix · form | `panel_` · owned by the `page_` · delivery |
| Good | `panel_page_0021_0001` — the first panel of `page_0021` |
| Bad | `panel_0092` — a bare ordinal, which every page's call counts to on its own |
| Tags | `wave/5` `kind/compose` `scope/comic` `authored_by/panel_agent` `locked/` |

The rule that used to bite was that **numbering is global across the issue and the call is per page**, and that is exactly the pair that cannot both hold: every page is broken down by a call that cannot see the others, so a global count is a count all of them arrive at alone and the last write of each number is the only one left. The page is now part of the id, which is what makes a call's numbering its own.

It also does the work the global count was there for. A panel keeps its id when a page is re-laid out: move Sett refusing the ledger from the foot of `page_0021` to the head of `page_0022` and it is still `panel_page_0021_0001`, still carrying its `dlg_` ids and still answered by the same `frame_`. What changed is *where it is read*, and where it is read is `delivery_order` — a field, rewritable without breaking a pointer wave 6 holds. The mistake that remains is leaving the page off and writing a bare `panel_0092`.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### The gutter is where comics do their work

What is *between* panels is not drawn and not skipped — it is **inferred by the reader**, and that inference is the medium's central device. Two panels, a raised hand and a man on the floor, and the reader supplies the blow. Draw the blow and you have three panels and less impact.

`gutter_jump` is therefore a field on the *following* panel: it names what the reader has to cross to arrive here. `none` is a legitimate value — a continuous beat — but a page where every gutter is `none` has spent its panels on continuity.

Directive: *decide what the gutter carries. A jump the reader can make is worth more than a panel that spares them making it.*

### `size` is the argument, not the layout

The agent does not draw a grid. It states a share and a shape — *this panel takes the top third, wide*; *this one is a full-page bleed* — and [[Comic Page Layout]] resolves that into geometry downstream. Shares on a page sum to the page.

The last panel is special: it carries the page's `turn_hook`. On a recto that panel is the question the reader turns for, and it usually wants weight.

### The composite pointers carry over unchanged

`cast_age_state` is a character **at an age in a state** — all three parts or the reference is ambiguous, exactly as in [[beat_agent]]. A panel handed a bare `cast_` id is composed from a guess, and nothing records that a guess occurred. `prop_state` likewise: the ledger shut, open and burnt are three drawings.

Directive: *emit all three parts, always. A `state_id` belongs to one character.*

### Lettering is drawn, not overlaid

Balloons and `sfx_lettering` occupy picture area. The page arrived with a `balloon_budget` for this reason. A panel carrying four lines is a panel of faces, whatever its `description` claims to show. A `dlgx_` letters exactly like a `dlg_` and rents exactly the same area, so the budget counts both — [[page_agent]] weighted it over the two namespaces alike at wave 4, and a panel that spends it as though only the extracted lines cost anything will overrun a page that was budgeted correctly.

Directive: *spend the page's balloon budget deliberately. A silent panel is a decision available to you at no cost.*

### The panel budget is exact, not a ceiling

Settled, and it settles the old *panel floors* question in the only direction the tiling allows. [[page_agent]] picks one of ten fixed tilings and the tiling supplies exactly that many cells, so `panel_budget` is a count to meet rather than a limit to stay under: return that many panels, no more and no fewer. The earlier leaning — *ceiling only, a two-panel page is a valid answer to a budget of six* — was wrong because it forgot the tiling is fixed geometry. Four cells would be left with nothing drawn in them, and the page does not tile.

*Fewer panels means more importance* survives intact; what changes is who acts on it. That is [[page_agent]]'s decision, made by choosing a smaller tiling — six to three to one, so the page grows larger and quieter as the moment grows bigger — never this lens's, made by under-filling a large one.

### Failure: storyboarding

The characteristic failure and it looks thorough. The agent produces an even sequence of moments — six panels, evenly spaced in time, as if sampling film at intervals — instead of choosing the few images the page actually needs. It reads as coverage. It is a contact sheet.

Directive: *you are choosing images, not sampling a continuous action. Ask what the page needs to show and let the gutters carry everything else.*

The tell: every panel the same size, every `gutter_jump` a small step forward, nothing on the page that could not be dropped.

## Must not

- ❌ author events the page never listed — [[chrono_agent]] owns what happened
- ❌ regroup or rebound its page, or move an event to another page — [[page_agent]]
- ❌ change the page's turn hook — deliver it
- ❌ write or reword a spoken line — `dlgx_` belongs to [[dlgx_agent]] at wave 3.2; place both namespaces, mint neither
- ❌ author motion — [[movement_action_agent]] at 3.5; cite `mov_` and phase
- ❌ resolve panel geometry into a grid — that is [[Comic Page Layout]]
- ❌ set colour, light or weather — [[atmosphere_agent]] at wave 7

## Open

- **Does a panel need `evt_` at all?** It occupies the same slot in the cascade as [[beat_agent]]'s events but is minted in its own namespace. Cleaner for ownership, one more join for [[frame_agent]].
- **Who owns `sfx_lettering`?** [[sfx_agent]] runs at wave 7 and owns sound. Lettering is sound *as picture*, so it is authored here and may be revised there. Leaning: authored here, since it competes with art for space.
- **Inset and overlapping panels.** `shape: inset` implies a containment relation the flat `order` list cannot express.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[page_agent]] · [[beat_agent]] · [[cuts_agent]] · [[chrono_agent]] · [[dialogue_agent]] · [[movement_action_agent]] · [[frame_agent]] · [[sfx_agent]] · [[Comic Page Layout]] · [[Density Band]] · [[Pacing]] · [[Scope Adherence]]
