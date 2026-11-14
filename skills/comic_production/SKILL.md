---
name: morpheus_comic_production
description: Produce sequential comic pages (1..6 panels per page at 2:3), letter
  dialogue and sound effects from the Story Atom graph, and export PDF/ZIP comic bundles.
permalink: luna-portal/repos/morpheus-media/skills/comic-production/skill
---

# Comic Book Production (`morpheus_comic_production`)

Activate this skill whenever the creator requests a comic book, graphic novel issue, webcomic strip, or sequential illustrated pages (`output: "comic"` or a custom print/digital comic workspace). The Story Atom graph remains the single source of truth for story beats, characters, wardrobe states, props, locations, and verbatim dialogue; each comic issue or chapter is a Story Atom workspace projection over that shared graph and media pool.

## 1. Sequential Time Points as Comic Panels (Zero Duration Lock)
- In Story Atom, `time_point_0001 ... time_point_NNNN` are pure sequential narrative beats with no fixed duration in seconds.
- In a `comic` workspace, each `time_point` maps to a sequential panel beat, and a page groups `1..6` sequential `time_points` in the workspace `arrangement`.
- Create or configure the workspace in Story Atom (`story_atom_workspace` with `output: "comic"`, `aspect_ratio: "2:3"` for standard comic pages, or `"4:5"` / `"1:1"` for vertical/square webcomics).
- Group beats into pages in the workspace `arrangement` (`picks: [{ id: "page_01", role: "page", time_points: ["time_point_0001", "time_point_0002", "time_point_0003", "time_point_0004"] }, ...]`). Choose panel density per page based on dramatic weight:
  - **1–2 panels (`splash` / `double-beat`)**: High-impact reveals, establishing vistas, or climactic turns.
  - **3–4 panels (`standard page`)**: Balanced dialogue exchange and physical action progression.
  - **5–6 panels (`dense beat sequence`)**: Fast-paced exchanges, montages, or intricate mechanical steps.

## 2. Style Reference, Cover & Canonical References
- **Style Reference (`style_ref`)**: Generate or import ONE visual style reference picture (`generate_style_reference` or `import_style_reference`), confirm it with the creator, and link it via `link_node_media` (`role: "style_ref"`, `node: workspace_id`). Every subsequent character sheet, location plate, and comic page borrows its line weight, inking, shading, and color palette from this reference.
- **Cover**: After locking the style reference and main cast/location identities, create the `2:3` cover image and set it via `story_atom_projects` (`action: "cover"`).
- **Cast, Location & Prop Sheets**: Confirm active character states (`story_atom_states`), then run `request_wave_approval` (`wave: "references"`) or `generate_all` so every recurring character, outfit state (`cast_state`, `wardrobe`, `person_age`, `condition`), and location has an approved reference sheet in the shared media pool.

## 3. Panel Layout Sheets & Page Generation (`comic_page` Route)
- For each page in the workspace arrangement, call `compose_board_sheets` with `layout: "panels"` and the page's `1..6` `time_points`.
- `compose_board_sheets` assembles the numbered panel layout guide (`panels_layout_sheet.png` as Image 1) alongside the tagged location reference sheet (Image 2), cast turnaround sheet (Image 3), prop sheet (Image 4), and workspace `style_ref` (Image 5).
- Request and run the `output` wave (`request_wave_approval` with `wave: "output"`, or `prepare_wave_item` on route `comic_page`). Each item renders a full `2:3` comic page on Nano Banana 2.1 (`gpt_image_2_5` flare fallback) with:
  - Distinct panel borders and gutters matching the `1..6` panel layout sheet.
  - Verbatim speech balloons attributed to the speaking character (`dialogue` on each `time_point`), caption boxes for narrator/voiceover lines, and integrated sound-effect lettering (`SFX`) derived from physical action beats.
- Comic workspaces never slice pages into 16:9 video frames and never require Seedance video clips.

## 4. Visual Review, Targeted Edits & PDF/ZIP Bundle Export
- Inspect every generated comic page with `review_results` against the Story Atom `time_point` text, checking panel reading order (left-to-right, top-to-bottom), speech balloon placement, exact quote fidelity, and character/wardrobe continuity across panels.
- Record `keep` or `redo` decisions via `submit_review`, or apply surgical fixes to a specific panel or balloon using `request_image_edit`.
- Once the pages of the workspace are approved and linked, call `export_comic_bundle` (`project_id`, `workspace_id`, `idempotency_key`, `title`, `format: "pdf"` or `"zip"`, and `pages: [{ page: 1, media_id, caption }, ...]`).
- `export_comic_bundle` validates every page image in the project, compiles a multi-page PDF comic book (embedded JPEG pages at 2:3 comic trim size) or a numbered page ZIP archive with `manifest.json`, stores the resulting deliverable in Morpheus Wire (`role: "final"`, `slot: "comic_bundle"`), and returns the downloadable delivery link.