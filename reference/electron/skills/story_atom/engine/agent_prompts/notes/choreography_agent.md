---
aliases: [choreography agent, choreography_agent, story-space, whereabouts, continuity walk]
tags: [type/agent, project/story-atom, plan/v1.5, wave/2.7]
created: 2026-08-15
updated: 2026-08-15
wave: 2.7
kind: extract
namespace: cho_
model: grok-4.3
---
# choreography_agent

> **The prompt itself:** [[prompts/choreography_agent|what this lens is actually sent]] — the role prompt verbatim, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 2.7. One call, the whole source. Walks the piece and records where everybody is. 🚶

> [!abstract] Where everyone is, and what physical continuity connects each position to the next
> `chr_` says what happens and when. Nothing said **where the bodies are between one happening and the next**, and the story is full of transitions the prose skips: an argument that continues into a hallway, an exit with a destination, a character who turns up at a sink nothing walked them to.

## The ordering is the fix

This work existed before. [[movement_action_agent]] carried it at wave 3.5, and carrying it there made it a **reconstruction** rather than an input.

The index was already minted. So a lens that noticed a conversation continuing down a hallway, or a storm-out that has to land somewhere, could record the finding and could not act on it — what the events *are*, and where their boundaries fall, had been decided by [[chrono_agent]] running without any of it. The reading was right and it arrived one wave after the only agent it could have helped.

> [!important] Macro continuity moves upstream. Event-local performance stays downstream.
> ```text
> CHOREOGRAPHY  where everyone is and how story-space connects
> CHRONO        what happens and where event boundaries are
> MOVEMENT      how each indexed event is physically performed
> FRAME         which instant/composition is shown
> VIDEO         how those visual anchors move through time
> ```

**No loop, and it is structural rather than promised.** `cho_` is minted at 2.7 and `chr_` at 3, and the payload rule places a registry only in waves strictly later than the one that minted it. Choreography cannot read the index because there is no index in its payload to read. [[chrono_agent]] is load-bearing on `cho_`; nothing in the other direction can exist.

## The boundary test

The ownership question has one form and it answers cleanly:

> If the fact answers **where are they and how did they physically get here?** — choreography.
>
> If it answers **how do they physically perform what this `chr_` says happens?** — [[movement_action_agent]].

*Lyra has crossed the hall and is leaning at the sink* is choreography. *Her eyes lift to the mirror before her head does; one hand loosens, she starts to turn toward the door, stops* is movement, and it is authored against a `chr_` that exists because choreography put her there.

## Infer continuity, not drama

The line this lens crosses if it crosses one. A transition the source skipped still happened and saying so is the job; a piece of business the source never implied is invention with a floor plan.

Directive: *does the story break if this did not happen?* Yes is continuity. No is drama. Where the source **does** support the business — it says she sits on the edge of the bath, it says he paces — that is supported detail and it is recorded. The rule governs what is added, never what is there.

## Attestation

Three values, and they say where a claim came from rather than how confident it is. The vocabulary already existed in `canon.TAG_VOCABULARY` for [[states_agent]] and fits this exactly.

| | |
|---|---|
| `stated` | the source describes the physical fact |
| `implied` | the source assumes the transition or state without spelling it out |
| `required` | continuity cannot work unless this happened, and the source never mentions it |

> [!danger] A `required` bridge carries no coordinate
> A crossing nobody wrote is at no row of the source, and citing one would attest a claim to text that does not say it. The extent is **omitted**; the positions either side are cited as evidence and the gap stays visible. A false citation is worse than an honest absence, and `diagnose` reports a `required` entry that carries an extent.

`required` is the most useful thing this lens produces and the easiest to abuse: it is for the hallway nobody described, not for the conversation somebody must have had on the way.

## Not blocking

Choreography establishes story-space **before any frame exists**, which is what [[blocking_agent]] needs at wave 7 in order to place bodies inside a composed picture. So it must not drift into shot size, camera position, screen direction, centimetre-level coordinates, or frame-relative placement.

Directive: *write the room; somebody else writes the shot.*

## Emits

| Field | Contents |
|---|---|
| `cho_id` | `cho_0044` |
| `actors[]` | the `cast_`, `xtr_` and `crd_` this position is about |
| `place` | the `loc_` or `subloc_` |
| `relation` | where they are inside it, in story-space |
| `from` / `to` | the places a traversal runs between |
| `path` | what connects them |
| `co_present[]` | who else is there |
| `activity` | posture or basic activity, where it establishes the next physical state |
| `in_motion` | whether speech continues through this |
| `attested` | `stated` · `implied` · `required` |
| `extent` | source rows — omitted on a `required` bridge |
| `evidence[]` | `dlg_` ids and row coordinates |

## Canon

| | |
|---|---|
| Prefix · form | `cho_` · ordinal · source — zero-padded to four |
| Good | `cho_0044` |
| Bad | `cho_lyra_bathroom` — a name, in a namespace that numbers |
| Tags | `wave/2.7` `kind/extract` `authored_by/choreography_agent` `attested/` `locked/` |

A global ordinal is safe here for the reason it is safe for [[dialogue_agent]] and [[chrono_agent]]: the fan-out is `none`, so one call mints the whole namespace and there is nothing to collide with.

## Fan-out shape

None. One call over the whole source, for the same reason dialogue and chrono get one: continuity is a single walk from the first page to the last, and a fan-out over any unit hands each call a piece of a path and asks it not to notice the joins.

## Reads

Source, `cast_`, `xtr_`, `crd_`, `loc_`, `subloc_`, `prop_`, and `dlg_`.

`dlg_` carries more weight here than its segment position suggests: whether an exchange keeps going while two people are walking is answerable from the lines and their coordinates and from very little else. A `dlg_` at the kitchen end of a conversation and another forty rows later at the bathroom end is the shape of a conversation in motion — which is exactly the case the old ordering could not represent.

## Must not

- ❌ mint or cite a `chr_` — the index does not exist yet and this lens is what it is built against
- ❌ mint an entity — cite what wave 2 declared and report what it did not
- ❌ record what happens or what it means — that is the index, and it runs next
- ❌ invent business the source does not support
- ❌ fabricate a coordinate for a `required` bridge
- ❌ carry shot size, camera position, screen direction or frame-relative placement
- ❌ drop `xtr_` and `crd_` out of the walk because they do not speak
- ❌ attest an implied or required claim as `stated`

## Open

- **Choreography and upstream semantics.** A future integration might benefit from thematic or narrative context reaching this lens. Any such change has to preserve acyclic ordering, which today is guaranteed by the wave number rather than by a rule anybody has to remember.
- **Crowds through time.** A `crd_` is one visual object and its position over a long stretch may want a coarser grain than a `cast_`'s. Recorded as-is for now.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[chrono_agent]] · [[movement_action_agent]] · [[blocking_agent]] · [[location_agent]] · [[cast_agent]] · [[presence_agent]] · [[dialogue_agent]]
