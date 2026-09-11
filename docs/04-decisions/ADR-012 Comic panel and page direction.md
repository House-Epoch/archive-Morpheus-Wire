---
aliases: [ADR-012, comic panel director, page director, panel intent]
tags: [type/decision, project/morpheus-wire, status/ratified]
status: ratified
date: 2026-09-10
---
# ADR-012 Comic panel and page direction

## Decision

Comics are not a film pipeline with pages substituted for frames.

`chr_` remains the canonical story spine. Comic presentation may compress or
expand how that spine is shown.

**Default:** one panel maps to one `chr_` point.

**Allowed exceptions, authored in Story Atom:**

- one panel covers a `chr_` range
- splash page: many `chr_` collapsed into one image moment
- double-page spread: a broader dramatic unit
- silent reaction: one `chr_` expanded across more than one panel

A fight beat, reveal, or pause may be `1 chr_ → 1 panel`, `1 chr_ → 2 panels`,
or `3 chr_ → 1 splash`. That mapping is story planning, not art direction.

## Ownership

### Story Atom owns story truth and comic planning truth

- `chr_`, dialogue, movement, states, viewer/reveal order
- `page_` grouping, `panel_` grouping, panel reading order
- which `chr_` points belong to which panel/page *candidate*

It emits segmentation such as:

```text
page_0004
  panel_0004_01 -> chr_0041
  panel_0004_02 -> chr_0042..chr_0044
  panel_0004_03 -> chr_0045
```

That is narrative segmentation. It is not final art direction, balloon
geometry, or export typography.

`PanelIntent` is the comic analogue of `FrameIntent`: each panel carries its
`chr_` or `chr_` span, dialogue ids, state, movement, and page membership.
Story Atom authors it. Morpheus does not invent coverage slots.

### Morpheus owns panel prompting and panel image generation

Same engine as Frame Director, comic-panel mode:

Story Atom graph + target panel + `chr_` / `chr_` range + dialogue for that
panel + continuity references + comic visual style → **Panel Director** →
prompt + references + generate/edit/reuse → image model.

Comic-panel prompting cares about readability at comic scale, silhouette
clarity, room for balloons and captions, strong staging, less cinematic
blur, readable focal hierarchy, and composition that supports reading flow.

Dialogue is **layout input** to the Panel Director (who must be visible, where
negative space lives, tighter vs wider, speaker dominance, whether a reaction
panel is needed). Dialogue is **not** usually baked as final balloons in the
panel art. Exact wording is a lettering layer after the art is accepted.

### Morpheus owns page architecture as a second creative pass

After panels are generated, observed, and accepted, a **Page Director** asks
how those accepted images should become the best comic page. That is not
panel prompting.

Page Director reasons in comic theory: splash, double-page spread, tier,
grid, asymmetrical grid, inset, bleed, gutter, eye path, reveal panel, beat
panel, compression / decompression, page-turn reveal, dominant / anchor panel,
establishing tier, reaction insert, silent beat, dialogue-heavy page, action
density, negative space, caption stack, balloon load.

It may recommend: panel count and sizes on a page, splash or spread, split a
crowded page, merge a low-value panel, redistribute dialogue, change breathing
room, land a page-turn. Those are presentation decisions.

If a recommendation **changes story coverage** (which `chr_` belong to which
`panel_` / `page_`), it is a Story Atom patch through [[ADR-010 Morpheus edits Story Atom through the store]]. Page Director must not mint a second
story graph of pages (the retired `page_batch` failure: invented
`page_scene_*` ids over an already-authored `page_001…` issue).

### Page Composer is deterministic

**Page Director** (LLM): page theory, rhythm, selection, layout intent,
dialogue-placement intent, spread decisions → a structured **PagePlan**.

**Page Composer** (deterministic renderer): place accepted panel images into
exact slots; balloons, captions, SFX, tails, gutters, page dimensions,
export-safe typography; PDF / CBZ / ZIP / page PNGs.

Standard pages: accepted panels + PagePlan + composer. Do not regenerate the
whole page as one image by default (identity drift, bad text, muddy layout,
poor editability).

Special pages (splash, double-page, heavily integrated collage): a page-level
generation or refinement step is allowed, still bound to accepted panel
identity and Story Atom coverage.

## Pipeline

```text
1. Story Atom authoring     chr_ · states · dialogue · movement · page_ · panel_
2. PanelIntent build        chr_ or chr_ span · dialogue · page membership
3. Panel Director            prompt · references · generate/edit/reuse
4. Panel generation          candidate panel art
5. Panel observe / accept   accepted panels are continuity truth
6. Page Director             architecture · splash/spread · balloon strategy
7. PagePlan                 structured layout plan (Morpheus, not store.db)
8. Page Composer            panels + lettering into page slots
9. Page review              edit PagePlan or lettering
10. Comic export            PDF / CBZ / ZIP / page PNGs
```

## Operations

Do not hide comics inside film names.

| Operation | Meaning |
|---|---|
| `panel_generation` | Panel Director + image for one `PanelIntent` |
| `page_direction` | Page Director → PagePlan |
| `page_composition` | deterministic Page Composer |
| `page_lettering` | balloon/caption/SFX placement (may be a composer sub-step) |
| `comic_export` | bundle pages |

Film keeps `frame_generation` / clip / video. Comics do not run clip or video
directors.

## What this replaces

- Treating comic pages as `frame` handler page-layout leaves generated as one
  image from scratch as the default path.
- Treating `1 panel = 1 chr_` as an unbreakable law.
- Overloading `frame_generation` as the comic production unit.
- A second Story Atom-style page author (`page_batch`) after the vendor already
  grouped `page_` / `panel_`.

[[WP-10 Director Agents and Callsheet]] excluded comics from the first frame
director cut because pages were "a different composition problem." That
exclusion is superseded: panel direction is the frame engine in comic mode;
page architecture is a later Morpheus pass, not a reason to skip panel
direction.

## Consequences

- Story Atom remains the only story model ([[ADR-001 Story Atom is the only story model]]).
- Panel and page artifacts, PagePlans, lettering, and acceptances are durable
  in Supabase ([[ADR-002 Supabase is the only durable state]]).
- Studio design stays frozen ([[ADR-005 Studio design is frozen]]); existing
  comic/page surfaces bind to these operations behaviourally.
- Money safety in [[Media Layer]] still applies per panel image, per special
  page render, and per export. Lettering that does not call an image model is
  not a media spend item.
- `PanelIntent` / `PagePlan` contracts belong next to `FrameIntent` /
  `ClipIntent` in the pinned Story Atom / Morpheus contract set. Until those
  contracts exist in code, this ADR is the design; the live comic path still
  lags (legacy `pages` render and `pictures_packaged` observation).

Related: [[MS Comic Panel and Page Direction]] · [[ADR-009 Director agents steer prompts on the Morpheus side]] · [[Media Layer]] · [[Story Atom Runner]]
