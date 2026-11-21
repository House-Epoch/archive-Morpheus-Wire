---
name: media_style_moodboard
description: Render the project's STYLE REFERENCE moodboard (six Soul 2 samples of different scenes plus the creator's images) that every later image borrows its palette, light and texture from.
---

# Style moodboard

**When:** in the configuration phase, after the world is written and before any reference plate. Once the media
style and the look are agreed in the brief.

## Run
`request_approval` with stage `moodboard`. The creator approves the card; the studio renders it.
To make it again after feedback: `request_approval` stage `moodboard` with `"redo": "all"` (update the brief's
`look` first so the new samples follow the feedback).

## What it makes
- Six independent Soul 2 (`text2image_soul_v2`, 2k, 16:9; Z Image if it fails) samples, text only, each a
  different scene in the project's one media style and look: a wide exterior, an interior, people, nature, night
  light, a close detail. The scenes are not the story's; they give a broad reference for how the style renders.
- Up to three images the creator dropped into the chat join the grid: they are the style to match.
  The local CLI first inspects and describes their styling; every Soul sample carries that description.
  Successful samples are retained across retries using input-bound receipts.
- The grid is stamped diagonally, edge to edge, **STYLE REFERENCE** in bold black with a white outline, so no model
  mistakes it for content. Every later edit and every Director Board carries it as a style-only reference.

Show it in chat and get a yes before asking for references.
