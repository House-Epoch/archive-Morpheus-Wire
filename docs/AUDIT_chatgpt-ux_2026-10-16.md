# Morpheus Wire in ChatGPT: UI/UX audit (2026-10-16)

Build `ed9ba35`, live in ChatGPT (developer-mode app "SDK view") and in the local preview. Paths tested live: sidebar
page (library → open project → back), a new conversation with an @mention (library card → open project → ask about
the project), Refresh tools. Accessibility was checked in the preview, because ChatGPT renders the app in a
cross-origin frame that is not in the page's accessibility tree.

## What works

- **Library first, no auto-load.** The sidebar page and a new conversation open the library; nothing jumps into the
  last project.
- **Way out of a project.** "‹ Projects" in the header returns to the library, in the chat card and on the page.
- **Conversation is bound to the project.** Opening a project puts an "@ Context" chip in ChatGPT's composer, and
  asking "Which project are we working on in this conversation?" answered *Orchids Gambit* with the right project ID.
- **Graph diff after a change** (preview): "Graph r20 → r21 · 1 changed", the changed node ringed amber, Undo and Keep.
- **Labels.** Every button and slider in the app has an accessible name; nodes read as "Character: Ren", CHR events
  as "CHR 03: Ren cuts through the noodle stalls."

## Findings, highest impact first

| # | Area | Finding | Fix |
|---|------|---------|-----|
| 1 | Routing | The app is named **"SDK view"**. Asked to "show my Morpheus projects", ChatGPT reached for *OpenAI Platform* instead; in the @ list "SDK view" sits among similar rows and is easy to miss. | Rename the ChatGPT app to **Morpheus Wire** with a one-line description ("Your story projects: graph, media and video"). Plugin settings › App name / App description. |
| 2 | Identity | The app's icon is a **broken image** in the @mention chip and message pill. | Core change in `docs/HANDOFF_core-icons.md` (advertise the PNG tile). |
| 3 | Layout | On the sidebar page ChatGPT's composer (taller once "@ Context" shows) **covers the library's tile names** and the bottom of rows. | Pad the library's bottom by the composer height (~140 px) in addition to the reported safe area. |
| 4 | Routing | **Two Morpheus apps** are installed: the old v0.2 "Morpheus Wire" plugin (other endpoint, old icon) and "SDK view". The model can pick the wrong one. | Retire or repoint the v0.2 plugin. |
| 5 | Context | Back in the library, the conversation is **still bound to the last project** (the chip stays) but the library does not say so. | A "Working on: Orchids Gambit" pill on the library hero, with "Switch" (open another project) and "Clear". |
| 6 | Wayfinding | The in-chat library card has **no title**, only the mark. | Header "Your projects" with the count. |
| 7 | Keyboard | Tab order goes through **every graph node before the filters and the zoom/scope bars**; at a 30-event scope that is dozens of stops. | Put filters and bars before the stage in the DOM (visual order unchanged), and make the graph a single tab stop with arrow keys between nodes. |
| 8 | Touch | The **zoom bar and scope bar are 22 px** thick, below the 24 px minimum target and far from 44 px on phones. | 44 px hit areas around the same visual bars. |
| 9 | Semantics | Tabs have `role="tab"` but **no arrow-key movement or `aria-controls`**; there is no `main` landmark. | Arrow keys between tabs, `aria-controls` → tabpanel, wrap the views in `main`. |
| 10 | Model | Asked to open a named project, ChatGPT **can only see the project count**, so it opens the library instead. | Core: keep `[{ id, name }]` in the compact summary (core `compact()`), as already handed off. |
| 11 | Sign-in | Approving the connection opens **app.morpheuswire.io**, which does not share the morpheuswire.io sign-in. | One homepage origin (`HOMEPAGE_ORIGIN`) or a shared session. |
| 12 | Builds | Each deploy changes the workspace address; the developer-mode app shows the **previous build until "Refresh tools"**. | Fine for development; a published app re-reads it. Keep "Refresh tools" in the deploy checklist. |

## Opportunities

- ChatGPT's floating chat on the sidebar page has **"Resize chat width"** handles. Worth testing whether it can be
  widened into a near-split; if so, the library and graph should leave that side clear.
- The diff and Undo were exercised in the preview only. Undo uses ChatGPT's "send message" bridge; confirm live on
  the first real graph change.
- Covers: tiles already show `cover_url` when the core provides it (`docs/HANDOFF_project-covers.md`).

## Tool surface (what a person can reach, and how)

| Need | How it is reached today |
|------|-------------------------|
| Pick or create a project | Library: sidebar page, @mention, or "‹ Projects" |
| See the story | Project tab: graph, scope bar, zoom bar; details card on tap |
| See media | Media tab: filters, upload |
| Watch the cut, cite a moment | Video tab: cut bar scrub, tap timestamp to pin |
| Tell the chat what you mean | Tap a node, event, asset or timestamp: pinned as context (chip at top) |
| Change the story | Ask in the chat; the card shows the graph with the diff |
| Undo a change | Undo on the diff bar (asks the chat to restore the previous revision) |
| Covers, categories | "Make my cover image" (needs core); + Category (this browser only) |
