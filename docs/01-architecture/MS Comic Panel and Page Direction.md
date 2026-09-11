---
aliases: [comic panel director, page director, page composer, PanelIntent, PagePlan]
tags: [type/concept, area/media, area/comic, project/morpheus-wire]
updated: 2026-09-10
source: docs/04-decisions/ADR-012 Comic panel and page direction.md
---
# MS Comic Panel and Page Direction

Comics have two visual authorship layers. Film needs Frame Director then Clip
Director. Comics need **Panel Director** then **Page Director**, then a
deterministic composer.

> [!todo]
> This note is the ratified design ([[ADR-012 Comic panel and page direction]]).
> Code still treats comic layout as a `frame` handler `pages` render and still
> overloads `frame_generation`. Do not ship a second `page_batch` story graph.
> Implement `panel_generation` first (Frame Director in comic-panel mode), then
> PagePlan + composer, then special-page generation.

## Production unit

The production unit is the **panel**, not the page and not the film frame.

Default mapping: `1 panel = 1 chr_`. Story Atom may author exceptions (`chr_`
range, splash collapse, spread, silent expansion). Morpheus never silently
changes that coverage.

## Panel Director

Inputs: Story Atom graph, target `PanelIntent`, `chr_` or `chr_` range,
dialogue for the panel, continuity references, comic visual style.

Outputs: prompt, reference bindings, generate/edit/reuse, then an image.

Rules that differ from film frames: readability at comic scale, silhouette,
balloon/caption negative space, staging, less motion blur, focal hierarchy,
reading-flow composition.

Dialogue informs who is visible and where air lives. Final balloons are
**lettering**, not pixels from the image model, except when a special-page
path is explicitly chosen and still reviewed.

Accepted panel images are continuity truth for later panels and for the page
pass, the same way accepted frames are for film ([[MS Frame Acceptance]]).

## Page Director vs Page Composer

| Role | Kind | Output |
|---|---|---|
| Page Director | LLM / Director | `PagePlan`: slots, sizes, splash/spread, eye path, balloon/caption strategy |
| Page Composer | Deterministic | placed panel images, gutters, balloon boxes, tails, captions, SFX, page PNG |
| Lettering | Composer sub-step (or `page_lettering`) | exact Story Atom wording, editable |

Standard pages assemble accepted panels. Splash / double-page / collage pages
may take a page-level generation or refinement step bound to those identities.

Page Director may recommend merge/split/splash that changes density. Coverage
changes go through [[ADR-010 Morpheus edits Story Atom through the store]].
Presentation-only changes stay in `PagePlan`.

## Operations

`panel_generation` · `page_direction` · `page_composition` · `page_lettering` ·
`comic_export`

Film `frame_generation` / video directors do not run on comic scope.

## Export

PDF, CBZ, ZIP, and page PNGs from composed pages. Wallet settlement follows
[[MS Paid Media and Output]] for paid panel/special-page renders; composer
lettering without an image-model call is not a second image charge.

See [[ADR-012 Comic panel and page direction]] · [[Media Layer]] · [[Product]]
