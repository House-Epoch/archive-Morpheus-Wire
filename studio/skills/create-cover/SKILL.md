---
name: create-cover
description: Run the sequential cover & character identity interview right after the graph is built (or while it builds) — locks the 6-cell Style Reference Sheet first, then shows/iterates/locks each main character's identity picture and details one by one, then locks the main place and cover.
version: 3
---

# Create Cover

Runs the sequential Studio interview right after the graph is built (or while the pre-graph is still running).

## Sequential Order (Never Skip Ahead)

1. **Step A — Style Reference Sheet (First Gate):** Confirm or propose the visual medium (live-action 35mm film, 2D/3D animation, illustration), lighting, color grading, genre, and tone. Show 6 style exploration images via `fill_fields` `explore` (`node: "the story look"`, `candidate_style`). Iterate if requested (`explore_id` via OpenAI `gpt-image-2` edit, or `fresh: true` via Z-Image if completely rejected). Lock the chosen sketch as the 6-cell Style Reference Sheet via `cover` `style_ref`. Do NOT move to characters until the Style Reference Sheet is locked.
2. **Step B — Main Characters' Identities (One Character at a Time):** For each main character in `main_cast`, confirm/save their appearance, age, outfit, and marks (`fill_fields` `write` or `cover` `hold`), show concept images (`fill_fields` `explore`, first & fresh via Z-Image; iterating on a prior image via `gpt-image-2` edit with `explore_id`, or `fresh: true` if denied), and once approved, lock their identity picture onto their card (`media` `link`, `role: "icon"`). Never move to the next character or the cover until the current character's identity picture and details are locked.
3. **Step C — Main Place & Cover Image:** Once the Style Reference Sheet and all main character identity pictures + details are locked, confirm/lock the main cover location look, then call `cover` `sketch` to generate portrait cover options from the locked Style Sheet, main cast identity pictures, and main place. Iterate if requested and lock the chosen cover via `cover` `set`.

## Actions on the `cover` tool

- `plan` — Returns `building`, `ready`, `needs`, `next_step`, `main_cast` (with `pictured` and `missing`), and `cover_place`.
- `hold` — Mid-build only: saves `{ name, fields, text }` to the project's held list.
- `held` — Lists the held notes for the project.
- `progress` — Mid-build: returns character and location names added since the last call, and held names not yet in the graph.
- `match` — After the build: matches held notes against graph nodes and writes them via `fill_fields` `write`.
- `style_ref` — Composes and links the 6-cell Style Reference Sheet (`role: "style_ref"`) on the `media_style` node.
- `sketch` — Generates portrait cover options once Style Reference Sheet, all main character identity pictures, and main place are locked.
- `set` — Links the approved cover image (`media_id` or `explore_id`) as `cover` on the `media_style` node (refuses if any main character lacks a locked identity picture).

The steps the chat follows are in `COVER_STEPS` (`studio/skills/create-cover/index.mjs`, one source for the text).
