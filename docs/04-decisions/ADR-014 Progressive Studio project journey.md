---
aliases: [ADR-014, progressive studio journey, project world journey]
tags: [type/decision, project/morpheus-wire, status/ratified]
status: ratified
date: 2026-09-10
---
# ADR-014 Progressive Studio project journey

## Decision

The project workspace gets one bounded, owner-directed exception to
[[ADR-005 Studio design is frozen]]. Its client-facing creative navigation is
simplified to the work people are actually trying to make:

- **Project** — one living story/script document keyed by the canonical `chr_`
  spine.
- **World** — Characters, Locations and Props grouped behind one top-level
  destination while retaining their existing internal tab ids and tooling.
- **Frames → Video** for film-style scopes.
- **Pages** for comic-only scopes. Comic progress must not be presented as a
  hidden Frames or Video step.

The exception includes the matching desktop/mobile navigation, content-first
progressive reveal, standard disclosure treatment for secondary details, and
entity previews that route back to World.

This is a presentation decision only. Existing workflow gates, project status
contracts, durable state, spend authorization, Director execution, media
acceptance and retry semantics remain authoritative.

For the current Morpheus sequential frame/video runtime, durable Director
decisions and generated-media facts are the progression authority described in
[[MS Frame Director Runtime]]. The older acceptance/retry phrasing here applies
only to paths that still implement those states; it does not add an acceptance
gate to selected-moment generation. Progressive previews identify the generated
media fact UUID, while the authored scene/clip target remains event metadata.

## Runtime boundary

The shell may translate internal state into client language, but it does not
invent a second pipeline:

- `DetailPanel` remains the owner of established entity, reference, frame/page
  and video tooling.
- Existing `TabType` values remain internal routing contracts.
- `Navigation` / Progress Approve remains the authority for advancing gates and
  starting sequential Director production.
- The workspace may reveal already-authored Story Atom content before a human
  gate opens; visibility is not authorization to advance or spend.
- No BudgetPlan, scene-allocation, retry-reserve or production-confirmation UI
  is reintroduced. [[ADR-013 Sequential Director production without creative budget plans]]
  remains controlling.

## Comic alignment

[[ADR-012 Comic panel and page direction]] is controlling for comic semantics.
The current backend may still expose legacy project statuses such as
`generating_frames`, `timeline_review`, `generating_video` or `video_review`
while the live comic path catches up to Panel Director / Page Director
operations. The Studio maps those legacy status names onto **Pages** for a
comic-only project rather than exposing film terminology that is not part of
the comic journey.

Mixed-scope projects retain whichever Frames, Pages and Video destinations are
actually present for their scopes; the comic-only aliasing must not steal film
progress from a mixed project.

## Why this exception exists

ADR-005 froze a Studio the owner wanted preserved while the redesign repaired
backend reliability. This later owner request deliberately changes a narrow
part of that premise: the mechanical authoring tabs made pipeline structure
visible as product structure and split one story across stale Outline and
Script surfaces.

At the same time, the runtime moved further away from user-authored production
mechanics. ADR-013 makes production sequential and starts it from Progress
Approve, while ADR-012 gives comics their own panel/page vocabulary. A simpler
creative journey now matches the architecture better than exposing the old
mechanical tabs.

## Consequences

- ADR-005 remains the default rule everywhere outside this bounded project
  journey exception.
- New Studio redesigns still require a separate decision; this ADR is not a
  blanket reopening of frontend design.
- Future pipeline work should bind new behavior underneath Project / World /
  Frames / Video / Pages rather than adding new top-level mechanical tabs.
- A project status may drive a working/review cue, but authored content remains
  browsable when it exists.

Related: [[ADR-005 Studio design is frozen]] · [[ADR-012 Comic panel and page direction]] · [[ADR-013 Sequential Director production without creative budget plans]] · [[Studio Frontend]]
