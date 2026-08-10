---
aliases: [page agent, page_agent, pages, comic pages, page composition]
tags: [type/agent, project/story-atom, plan/v1.5, wave/4]
created: 2026-08-08
updated: 2026-08-08
wave: 4
kind: compose
namespace: page_
model: grok-4.3
---
# page_agent

> **The prompt itself:** [[prompts/page_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 4. Exclusive — **comic scope only**, one call. Groups an authored event set into pages, composed as wholes. 📖

> [!abstract] A page is a unit of concealment
> The reader cannot see the next page. That is the medium's one native structural device and it is free — every recto/verso boundary is a reveal you do not have to pay for. A comic laid out without page-turn discipline has thrown away the only thing it has that prose and film do not. **The last panel before a turn is a question; the first panel after it is the answer.**

## Role

Answers **which events sit on this page, and what this page refuses to show until the reader turns it**. Unlike [[cuts_agent]], it keeps chronology. Unlike [[scene_agent]], its container is a *spatial* unit with a fixed budget, so it groups events with a page-writing perspective rather than a scene-writing one.

## The three branches

| Scope | Wave 4 | Wave 5 | Wave 6 |
|---|---|---|---|
| film scopes | [[scene_agent]] | [[beat_agent]] | [[frame_agent]] |
| trailer | [[cuts_agent]] — *ends at wave 4* | *skipped* | [[frame_agent]] |
| comic | **`page_agent`** | [[panel_agent]] | [[frame_agent]] |

In v1's terms the layers were **scene = sequence, beat = page, event = panel**, with the page layer implicit inside a film-shaped cascade. Here it is explicit and it owns its own namespace.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source |
| 3 | wave-1 registries |
| 4 | wave-2 registries |
| 5 | wave-3 **and 3.5** registries — `chrono_index`, `dialogue_extract` with the `dlgx_` lines authored at 3.2, `narrative_registry`, `arc_`, `viewer_trace`, `mov_`, `state_` |
| 7 | **role prompt** — page-turn discipline, the budgets, the uniform-grid failure |
| 8 | output mandate |
| 9 | — no fan-out and no continuation; one call over the whole event index |
| 10 | the ask |

**What it actually needs.** `chr_` · `nar_` · `vw_` · `dlg_` · `dlgx_` · [[Scope]]. The event index is the material, the threads say what groups, the viewer trace says what is being withheld — which is exactly what a turn hook trades on — and the lines, extracted and authored alike, are needed *here* rather than at wave 5, because lettering is a spatial cost and the page budget cannot be set without knowing how many words land on it.

## Emits

One page file, in reading order.

| Field | Contents |
|---|---|
| `page_id` | `page_0017` |
| `number` | page number |
| `recto_verso` | `recto` (right, before a turn) · `verso` (left, after one) |
| `events[]` | `chr_` ids on this page, in reading order |
| `turn_hook` | what the final panel withholds |
| `turn_payoff` | what the next page opens on |
| `panel_budget` | how many panels this page supports |
| `balloon_budget` | how much lettering this page can carry — lines weighted by lettering style, counted over `dlg_` and `dlgx_` alike |
| `dialogue[]` | `dlg_` and `dlgx_` ids delivered here |
| `movements[]` | `mov_` ids occurring on this page |
| `disclosure` | `vw_` reference |
| `spread` | is this page half of a double-page spread |

`has_more` is not one of these. It is the run's flag, it sits once at the top level of the answer beside `nodes[]`, and a copy of it on a page is a field nothing reads.

## Canon

One ordinal namespace, assigned in **delivery** order — reading order, which here is also the physical order of the paper.

| | |
|---|---|
| Prefix · form | `page_` · ordinal · delivery |
| Good | `page_0021` — the twenty-first leaf, zero-padded to four |
| Bad | `page_0021` following `page_0019` |
| Tags | `wave/4` `kind/compose` `scope/comic` `authored_by/page_agent` `locked/` |

> [!important] This is the one ordinal in the system that must not have holes
> Everywhere else a gap is information — a missing `dlg_0042` says a line was cut, and closing it destroys that fact. A page number is the artefact's own sequence: the reader counts the paper, twenty-one follows twenty, and a hole is not a record of anything, it is a misbound book. So when a page is dropped the pages after it renumber, and the recto/verso of every one of them may flip with it. The rule the rest of the system rests on is inverted here, and it is worth saying aloud because every neighbouring agent obeys the opposite one.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### Page-turn discipline is the load-bearing idea

Recto is the page the reader can see; verso is the one they cannot. A hook placed on a verso is not a hook — the reader already saw it in peripheral vision on the same opening. Only the **recto's last panel** buys concealment, and only the following **verso's first panel** pays it off.

Directive: *every recto ends on a question and every verso opens on its answer. Where a page does not, say why in `turn_hook` — a deliberately flat turn is a decision, an accidental one is a wasted page.*

A spread is the opposite move: two pages seen at once, no concealment, maximum width. `spread: true` spends a turn to buy scale.

### Two budgets, and the second one is spatial

`panel_budget` is rhythm. `balloon_budget` is **rent**. v1's comic `dialogue_directive` adds a lettering style per line and a balloon budget per page for exactly this reason: a balloon occupies picture area, and a page that over-budgets its lettering has no room left for pictures. Twelve lines of dialogue on a six-panel page is a page of talking heads with the art squeezed into the corners.

Directive: *budget balloons before panels. Lines are a spatial cost, not a free overlay — a page that cannot hold its dialogue needs fewer events, not smaller art.*

It counts **lines, weighted by lettering style**. Area is what actually binds — a balloon is picture the page does not get back — but area cannot be measured before the panels exist, so the weighted line count is how it is estimated. The weight is the load-bearing part: a shout in display lettering occupies several times the picture area of a whisper, so a raw line count under-reads a loud page and hands the layout a budget it cannot keep. This is what v1's per-line lettering style was always for; it is the multiplier.

The count runs over `dlg_` and `dlgx_` **alike**. A balloon costs the same area whether the source wrote the line or [[dlgx_agent]] authored it at wave 3.2, and under CREATIVE the authored lines can outnumber the extracted ones — a budget counted over `dlg_` alone is short by most of the page's lettering.

### The page count is an output, not an input

v1 tried a `page_count` target and **removed it**. Given a number the agent distributes events evenly to hit it, which is the uniform-grid failure one level up. The page count follows from the material. [[Scope]] supplies a band and a shape; it does not supply a length.

### Failure: the uniform grid

The characteristic failure and it looks tidy. Every page six panels, every panel the same weight, every turn arriving wherever the sixth panel happens to fall. It reads as competent and it is inert — nothing on the page tells the reader what matters, because everything is the same size.

Directive: *a page's rhythm is a decision. One panel that owns a whole page is a statement; six equal panels is a default.*

The size decision itself is made per panel by [[panel_agent]] at wave 5. What this agent owns is the **budget** that makes the decision possible — a page carrying nine events cannot give any of them the page.

### It inherits a disclosure trace in story order

[[viewer_agent]] traced disclosure over the event set before any medium existed. Comic keeps that order far more than a trailer does, but the turn is a *second* disclosure axis laid over it: the same reveal is a different experience depending on whether it is on the recto the reader is holding or the verso they have not reached. Read the trace, then decide which reveals get a turn and which are given away in the open.

## Must not

- ❌ author events the index never listed — [[chrono_agent]]
- ❌ author panels — [[panel_agent]] at wave 5 breaks each page down
- ❌ set panel size, shape or gutter — that is the per-page layout call at wave 5
- ❌ author motion — [[movement_action_agent]] ran at 3.5; place `mov_` ids
- ❌ write or reword a spoken line — place `dlg_` and `dlgx_` ids, with lettering style; [[dlgx_agent]] authored the second set at wave 3.2
- ❌ drop a line the events on this page deliver — an authored `dlgx_` counts against the balloon budget exactly as an extracted `dlg_` does
- ❌ emit scenes or trailer movements — [[scene_agent]], [[cuts_agent]]
- ❌ accept a page count as a target — it is derived

## Open

- **Does a sequence layer sit above the page?** v1 had scene = sequence. Without it, act position is a field on the page rather than a container, and long comics may want the container back.
- **Who owns the spread decision?** Declared here so the budget is right, but the case for it is visual and [[panel_agent]] sees the pictures. Leaning: declared here, revisable there, with the revision recorded.
- **Turn hooks across a chapter break.** A hook on the last recto of a chapter has a different weight from one mid-chapter, and nothing currently models chapters.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[panel_agent]] · [[scene_agent]] · [[cuts_agent]] · [[chrono_agent]] · [[narrative_agent]] · [[viewer_agent]] · [[dialogue_agent]] · [[movement_action_agent]] · [[frame_agent]] · [[Comic Page Layout]] · [[Scope]] · [[Density Band]] · [[Dialogue Coverage]] · [[Pacing]]
