---
aliases: [page templates, comic layout, tilings, recto verso, pages.py, layout.py]
tags: [type/concept, project/story-atom, area/graph-channel, scope/comic]
created: 2026-08-07
updated: 2026-08-08
source: storyatom/policy.py · agent_prompts/roles/page_agent.md
---
# Comic Page Layout

How an authored issue becomes graph, and every check that keeps it drawable. 📐📚

`graph/pages.py` (1,003 lines) projects the [[Pages Phase]] output onto the contract everything downstream reads:

- one **beat** per page, carrying `layout` (page, side, spread, turn)
- one **event** per panel
- one **frame** per panel, synthesised from the panel itself

Nothing here calls a model.

## The ten tilings

Geometry is a **template, not free-form sizes**. A page picks one and supplies exactly that many panels.

| `layout` | panels | pages | the page |
|---|---|---|---|
| `spread` | 1 | **2** | one image across two facing pages — the apex. Opens on a verso |
| `splash` | 1 | 1 | the whole page — the reveal, the arrival |
| `two_stack` | 2 | 1 | a moment and its consequence |
| `three_tier` | 3 | 1 | establish, act, react |
| `feature_pair` | 3 | 1 | a half above two quarters |
| `four_grid` | 4 | 1 | the working rhythm |
| `feature_row` | 4 | 1 | a half above three sixths |
| `five_beat` | 5 | 1 | pressure building under one image |
| `six_grid` | 6 | 1 | rapid exchange, time passing |
| `seven_beat` | 7 | 1 | the densest page in the book |

Seven is the ceiling — past that a page reads as a contact sheet.

> [!tip] Fewer panels means more importance
> At an apex the count **drops** — six to three to one — so the page gets larger and quieter as the moment gets bigger.

Area comes from the template, so a page cannot claim room it does not have. The failure became **inexpressible** rather than discouraged, and the next run returned zero geometry remarks. See [[Pipeline shape beats prompt text]].

## Recto and verso

`graph/layout.py` holds the arithmetic. Page 1 is a recto, seen alone; after that the reader sees (verso, recto) pairs, so **odd pages are rectos and even pages are versos**.

A turn on a recto means the reveal is seen beside its own setup — nothing withheld. On a verso it is invisible until the reader commits. Page numbers are **authored**, so the call knows the side while composing. That is the difference between designing a turn and auditing one.

## Who is in frame goes flat first

The axis invisible to every geometry check. A page can vary its tiling perfectly and still be the same two faces at five different sizes.

| issue | panels | distinct framings | longest identical run | panels with nobody in frame |
|---|---|---|---|---|
| orchids6 | 62 | 13 | 4 | 5 |
| orchids7 | 62 | 11 | 6 | 5 |
| orchids9 | 53 | 10 | 5 | **0** |

The last column is the finding. `orchids9` drew fifty-three panels and **never once cut away** to an object or a detail — no hand on the rail, no open logbook, no empty chair. Those panels are not gaps where a character should have been; they are how a comic carries dread and consequence, and they are what makes the panel that *does* hold a face land.

So `"cast": []` is a **first-class answer**, not a concession. A landscape splash is not a page whose roster went missing.

`panel_framing_flat` reports **4+ consecutive panels holding exactly the same people**, read straight across pages because the reader does not see page boundaries either. Three is left alone — a two-shot, a reverse and a return is coverage, not a stuck camera. Runs of *empty* framings are never grouped, since a sequence of objects is a device. On the three issues above it fires once, once and twice: worth reading, not noise.

## A panel points at the geography

Under v1.5 a panel becomes exactly one `frame_` at wave 6, and the geometry lands there: [[frame_agent]] carries **exactly one** `view` — one of the six 60° slices, orbital outside or radial inside — and emits it as an edge as well as a field, `{"to": "<subloc_ or loc_ id>", "type": "views", "view": "rad_180"}`. A comic frame is not a weaker case of a film frame; it gets the same field, the same edge and the same one-slice rule.

Two things this section used to say are now wrong and are worth stating as wrong, because both read as reasonable. The edge is `views`, not v1's `camera_facing_direction` — the compass is gone, and with it the absolute bearings that were meaningless indoors. And **a detail panel is not exempt.** *A close-up of a hand needs no view* was the exemption, and it is exactly backwards: a hand on a rail is still in a room, and the room is where wave 7 puts the light. Naming the slice a detail sits in is not inventing geography, it is pointing at geography [[location_agent]] already wrote — the exemption would have produced precisely the empty `camera_facing_direction` measured above, on the panels a comic uses most. See [[Frame Geometry]].

## All flags

| Flag | Meaning |
|---|---|
| `page_template_unknown` / `page_panel_count_mismatch` | the page does not tile — an **error** |
| `page_sequence_replayed` | pages returned to a sequence already told; dropped, and the issue renumbered |
| `sequence_undrawn` | a sequence the scene phase authored that no page draws |
| `page_rhythm_flat` | 3+ consecutive pages on the same panel count |
| `cast_undeclared_on_page` | a panel draws somebody the page never declared — an **error** |
| `cast_state_undeclared_on_page` | a panel dresses a declared character differently, with no `state_changes` entry |
| `cast_absent_from_sequence` | the page roster names cast the sequence does not list as present |
| `cast_declared_but_unseen` | a roster name no panel draws — the checklist creeping back in |
| `cast_roster_missing` | the page declares no `cast` at all; recovered from its panels |
| `panel_framing_flat` | 4+ consecutive panels holding exactly the same people |
| `panel_view_unset` / `panel_view_unknown` | a panel placed in a space that does not say which way it looks |

## A panel's cast binds both ways

Drawn means listed with state; **not drawn means not listed**. Not "in the room", not "just outside the frame". A comic has no off-camera, so anchoring the rule to **visibility rather than presence** is what keeps the roster from becoming a checklist — everybody listed, so everybody drawn, in every panel.

## The page band is gone, and removing it was the point

`page_band()` was built around a declared page count of twenty-two — what gets printed and bound — running eighteen to thirty-three around it. Two live runs killed it, and they fail in **opposite directions**, which is what makes the diagnosis structural rather than a matter of picking better numbers.

- A **52-line pitch** was held to the eighteen-page floor. It told a complete story in thirteen and reached eighteen by **replaying five pages of its own middle**.
- A **479-line script** was held to the ceiling and **dropped 356 of its lines** to stay inside it. Reported, re-asked four times, unfixable — those lines do not go into that many pages at any believable balloon density.

Padding and dropping were the *compliant* answer in each case rather than a lapse, and that is the finding. A floor that consults source size fixes the first run and does nothing for the second; a ceiling lifted for length stops being a format. Both are one fault: **a number taken from the format deciding a question only the story can answer.**

> [!danger] An issue is as long as what it has to say
> `ScopePolicy` for the comic declares **no `page` band at all**, and `_ceiling` returns `None` for [[page_agent]] as a result — not because a page is a lens, but because this scope deliberately bands nothing there. What *is* banded is the `panel`, at 3–7, which is the density decision a page actually makes. See [[Density Band]] and [[Scope]].

The frame band is 1–1 beside it, and that is an identity rather than a budget: a panel **is** the drawn image, so there is no gap between the moment and the picture for a second frame to sit in. Where a comic wants the wide, the detail and the reaction it draws three panels — and the panel band is already the place that decision is made. The film scopes band frames 1–3 for exactly the reason this one cannot: under film an `evt_` is a unit of happening with a rendering decision still to make, and here there is none left.

## Related

[[Pages Phase]] · [[Frame Geometry]] · [[Scope]] · [[Declare before you draw]] · [[A count is not a quality signal]]
