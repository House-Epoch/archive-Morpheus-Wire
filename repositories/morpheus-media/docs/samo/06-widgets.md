---
permalink: luna-portal/repos/morpheus-media/docs/samo/06-widgets
title: 06-widgets
type: note
---

# 06 · WIDGETS (served by Story Atom SDK, one HTML set for every host)

## Design direction (Nik)
- Reuse and resize the existing Morpheus Wire App designs (Storyhouse design file rKShgd7vcQAauRcOoJb0r9); responsiveness is the main work. Layout = left bar + right bar + viewport: "that by itself is really the app".
- Picture-in-picture first on desktop; fullscreen on mobile. Background matches host chat or is transparent so graphics float over chat.
- Graph navigator: physics-contained nodes, scroll and explore, click a node → detail modal. Left nav + bottom nav.
- Track panel right side: solo + visibility toggles, dropdowns as plain text + icon, thin guide line tracing hierarchy, left-oriented.
- Prototype file cH58lwgQNXG5Vyw1zpH3Ko exists (unreviewed); agree mockups in Figma before building.

## Widgets
| Widget | Mode | Behaviour |
|---|---|---|
| PROJECT NAVIGATOR / graph navigator | PiP (desktop) / fullscreen (mobile) | shown after every graph change; states + flags visible; confirm states here |
| PROJECT SELECT + COVER | inline | optional project pick; delivered 2:3 cover |
| APPROVE | inline | items, deterministic cost estimate; NOT YET · APPROVE; only path to paid jobs (callTool from button) |
| FRAME REVIEW | inline carousel → fullscreen | 6 WebP frames arriving one by one; ↻ regenerate / ✎ edit / keep; CONFIRM DECISIONS writes frame_flag; regenerate fires immediately |
| FLAG FORM | inline | one row per open flag, YES/NO; returns {"flags":[{id, resolve}]} |
| REBASE FORM | inline | per changed node: old → new, what it touches, about X / at most Y; REBASE · EDIT ONLY · KEEP OLD; other workspaces DO IT NOW · LATER; returns {"rebase":[{node, choice}]} |
| KEEP / REDO | inline | per clip / page / edit |
| DOWNLOAD | inline | full-res originals via signed link |
| WAVE PROGRESS | inline status | tool returns fast; widget polls read_wave |
| CLIP PREVIEW | PiP | WebP/short CDN preview |