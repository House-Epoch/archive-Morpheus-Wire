---
name: media_style_moodboard
description: Render the project's STYLE REFERENCE moodboard (nine Soul samples plus the creator's images) that every later image borrows its palette, light and texture from.
---

# Style moodboard

**When:** in the configuration phase, after the world is written and before any reference plate. Once the media
style and the look are agreed in the brief.

## Run
`request_approval` with stage `moodboard`. The creator approves the card; the studio renders it.
To make it again after feedback: `request_approval` stage `moodboard` with `"redo": "all"` (update the brief's
`look` first so the new samples follow the feedback).

## What it makes
- Nine Soul 2 (`text2image_soul_v2`, 2k, 16:9) samples in the project's media style and look: the world, a
  portrait, materials, key light and palette, action, an interior, a hero object, people in the setting, a quiet frame.
- Up to three images the creator dropped into the chat join the grid: they are the style to match.
  The local CLI first inspects and describes their styling; every Soul sample carries that description.
  Successful samples are retained across retries using input-bound receipts.
- The grid is stamped diagonally, edge to edge, **STYLE REFERENCE** in bold black with a white outline, so no model
  mistakes it for content. Every later edit and every Director Board carries it as a style-only reference.

Show it in chat and get a yes before asking for references.
