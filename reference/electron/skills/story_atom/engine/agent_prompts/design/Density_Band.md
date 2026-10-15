---
aliases: [density band, floors and ceilings, scene band, event band, shot band, frame band]
tags: [type/concept, project/story-atom, area/policy]
created: 2026-08-07
updated: 2026-08-08
source: storyatom/policy.py
---
# Density Band

A floor and a ceiling on an **authored container**, resolved from [[Scope]] × [[Creative Freedom]] × source size, stated to the agent as a binding contract. 📏

## A band is never placed on a lens

The rule this concept turns on, and the one v1 did not have.

In v1 every phase had a floor and a ceiling. A ceiling on an index is a **licence to drop** — tell an indexer "at most three hundred events" and it stops at three hundred with the last third of the source unindexed and nothing able to tell, because a truncated index is well-formed and looks exactly like a finished one. The failure is invisible afterwards, which is what makes it different in kind from an over-long list.

So bands now govern **authored containers only**: scenes, beats, events, frames, pages, panels, movements, shots. Every namespace minted by a lens — all of waves 1, 2, 2.5, 3, **3.2** and 3.5 — is barred, and asking for a band on one **raises** rather than returning a default. It is not a convention anybody has to remember; it has to be impossible to ask for.

`frame_` is on the permitted side of that line and it is worth saying why, because it arrived last. [[frame_agent]] does not read the source and report what is in it; it is handed a moment that is already settled and decides **how that moment is shown** — which is composition, and composition is authoring. Its ceiling therefore cannot drop anything: the moments were minted upstream and every one of them still gets its picture. What the ceiling refuses is a fourth angle on a moment that already has three, which is a decision about coverage, not about whether the source was read to the end.

`dlgx_` is in that list and it is the one that has to be argued rather than assumed, because [[dlgx_agent]] composes: it writes lines the source never wrote down, which is authoring by any ordinary reading of the word. But the thing it authors is not a container. A ceiling on `dlgx_` would say *at most forty authored lines in this piece*, and an agent held to it stops writing at forty with the rest of the narrated stretches unwritten — a truncated authored-dialogue file that looks exactly like a finished one, which is the index failure in different clothes. What governs how much it writes is the freedom tier's permission and the `source_state` its own roster recorded per stretch, both of which are logics rather than counts. `storyatom/policy.py` bars all twenty-seven lens prefixes, `dlgx` included.

The directive block says the same thing to the agent in its own words: *if your output is an index, an extract or a registry of what the source contains, you have no ceiling — continue until the source is covered and then say you are done.*

## The bands

| Band | Floor | Ceiling |
|---|---|---|
| `scene` | `max(scope floor, rows × per_100 / 100) × mult`, clamped to the ceiling | `scope ceiling × mult` |
| `beat` | `scope floor × mult` | `scope ceiling × mult` |
| `evt` | `scope floor × mult` | `scope ceiling × mult` |
| `panel` | `scope floor × mult` | `scope ceiling × mult` |
| `cut` | `scope floor × mult` | `scope ceiling × mult` |
| `frame` | `1` — **unscaled** | `3` film · `1` comic and trailer — **unscaled** |
| `movement` | `len(act_shape)` — **unscaled** | `len(act_shape) × 2` — **unscaled** |

`mult` is the freedom tier's `density_multiplier` — 0.8 / 1.0 / 1.3.

Freedom does **not** scale the movement band: the act shape is the form, not the density. A CREATIVE trailer is denser, not differently shaped.

Freedom does not scale the frame band either, and for a different reason. Three is not a density setting; it is where a threshold in the craft sits. Past three pictures of one moment the agent has stopped choosing which picture the moment needs and started sampling it, which is [[frame_agent]]'s named characteristic failure — so the band and the failure mode say the same thing from two directions, and a ceiling of four under CREATIVE would let them contradict each other. A CREATIVE run is licensed to make more happen; it is not licensed to sample. The rule also has to hold the 1–1 scopes exactly, and an identity is not something a multiplier should be in a position to reach.

Only `scene` carries a per-100-rows rate, and only in the film scopes. Source size **raises the floor and never the ceiling**, and the floor is then clamped to the ceiling rather than the reverse — a trailer cut from a nine-hundred-page novel is still a trailer. Every band resolves to at least one.

The v1 floor terms this note used to list — `key_event_count`, `len(summary)//120` — are gone with the phases that computed them. A floor is now the scope's own number, lifted by source size for scenes only, scaled by the tier.

## Ceilings are held by prompting, never by deletion

This is the load-bearing rule. **One** mechanism now, and no truncation anywhere:

1. The band is stated as a binding contract the agent counts against before closing its JSON.

There used to be a second — continuation loops stopped asking once the ceiling was reached — and it went with the loops. It was the only place in the system where a number held a list, and it held it by declining to ask again, which is the same shape as the stop-early failure it sat next to. The band is now held entirely by the sentence the agent reads.

> Count before you close the JSON. If a list is over its ceiling, merge or cut until it fits — do not hand back an over-long list expecting it to be trimmed for you. Nothing downstream deletes your work and nothing counts it for you; an over-long list ships exactly as you wrote it, with your name on it.

> [!warning] Overage is recorded, and recording is all it is
> v1's `beats_over_ceiling` and `events_over_ceiling` remarks — counted lists surfacing as *scope drift* — are gone with the adherence pass that consumed them, because scoring a list against a ceiling and calling the result drift is code judging content, which is the thing constraint 1 forbids.
>
> What exists in v1.5 is smaller and does not judge. `waves/runner._note_band_overage` counts the nodes one call wrote in its own banded container, compares that to the scope's ceiling, and where it is over writes **one note** naming the agent, the count and the ceiling. It is a note and never a problem, it is per target — `beat_agent` fans out per scene and its band is beats *in one scene* — and it happens after the write. **Nothing is trimmed, nothing is dropped, and the over-long answer ships exactly as it was written.** A trimmed container is one nobody authored and nobody can debug, and from the outside it looks exactly like a container that came back the right size.
>
> The trade is stated plainly rather than papered over: a run that overshoots is *reported*, not corrected. The correction, if anybody wants one, is a person reading the note.

The frame band inherits all of this, and adds one wrinkle worth naming. `RunPolicy.band` will resolve `frame` for any scope, but the runner never asks it to: `_container` maps only the wave-4 and wave-5 branch agents onto a banded container, so [[frame_agent]] reaches `_ceiling` as `None` and its chunk call is counted against nothing. That is deliberate — a ceiling there would drop frames the events upstream already bought, which is the licence-to-drop failure arriving through the back door. **One to three is held by the prompt alone**: the number is in the agent's policy block, and the agent counts against it.

## Why the frame unit is the expensive unit

The scope's `frame_unit` is what wave 6 fans out over — `evt_` for film, `panel_` for comic, `cut_` for trailer — and it is where cost is decided, because every one of them buys pictures. It is no longer the same thing as the count of them.

This note used to say each one becomes **exactly one rendered frame**, and the film scopes have inverted that. `evt_` is the unit of **happening**; `frame_` is the unit of **rendering**. They were one object and now they are two, and separating them is the point: how much *happens* and how many *pictures it takes* are different questions, and while one atom answered both, only one of them was ever actually being asked. A single moment can genuinely need more than one picture — the wide that establishes it, the detail that carries it, the reaction that lands it — and that is coverage of one moment rather than an extra moment, which is exactly the planning work wave 6 exists to do.

So under film the cost lever is **two bands read together**. The event band sets the floor on the frame count, because every event needs at least one picture. The frames band sets the ceiling at three times it. Neither number is the answer alone: the event band decides how much happens, and **the frames band decides how much picture each moment gets**. Ceiling three is where that stops being planning and starts being storyboarding, which is the argument the band and [[frame_agent]]'s failure mode both make.

Under comic and trailer nothing inverted, and the frames band says so at 1–1. A `panel_` is the drawn image and a `cut_` is one shot: there is no gap between the moment and the picture for a second frame to sit in, so for those two the old identity holds exactly and the count of units is still the count of pictures. Where a comic wants a wide and then a detail, it draws two panels — the panel band is already the place that decision is made. The directive block reflects the split: it tells a film agent its count is the floor on the picture count, and tells a comic or trailer agent that counting its units counts the pictures. See [[Usage and Cost]].

## The band is not the rhythm

A run can sit perfectly inside every band and still be a flat line. Density says *how much*; [[Pacing]] says *how it moves*. The directive block names uniformity as **the characteristic failure** precisely because band compliance does not detect it.

## Related

[[Run Policy]] · [[Scope]] · [[Creative Freedom]] · [[Pacing]]

`Scope Adherence` — the after-the-fact measure — is **deleted**. There is no after-the-fact measure.
