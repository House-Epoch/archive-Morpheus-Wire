# morpheus-cloud-sdk

The Morpheus Wire app SDK service for **ChatGPT and Claude**. It serves the inline workspace, `ui://morpheus-wire/workspace.html`, inside the chat:
a card in the chat, and an inspection plane beside it with three views.

- **Project**: the story graph for ten CHR events at a time. The bottom timeline is a solid bar that scrolls the events through
  (drag, sideways wheel, arrows, keyboard); the graph above draws only the nodes and edges that touch those ten events, each kept in place
  while its events stay in view. Clicking a node or event opens its drawer: canonical attributes, description, the CHR events it is in, and
  its connected references and media.
- **Media**: every asset with source, status, linked nodes and time, filtered by type, source and whether it is on a node; uploads.
- **Video**: the sequence, one V1 clip per CHR event in story order, with playback.

Clicking a node, an event or an asset sends the selection to the host as model context (`morpheus.selection/v1`); it stays pinned while the
timeline slides, until it is cleared, and is never written to the server. Colours, type, cards and controls are taken by value from the
desktop app (`apps/morpheus-studio/src`: `index.css`, `showcase.css`, `projectGraph.css`).

Railway service `morpheus-cloud-sdk` (project `morpheuse-wire`, production) deploys `main` of `House-Epoch/morpheuswire-cloud-sdk` at
`https://morpheus-cloud-sdk-production.up.railway.app/mcp`.

General MCP hosts (Gemini, Grok, Kimi, Grokbot, CLIs) use **morpheus-cloud-mcp**. Both services run the same core (`src/core`), copied here from
`House-Epoch/morpheus-cloud-mcp` by its `scripts/sync-core.mjs`; `src/core/SYNC.json` records the source commit and
`tests/core-sync.test.js` fails if the copy is edited here. Change the core there, then run `npm run sync-core` from this repo.

## What is specific to this service

- `src/service.js`: role `sdk`, ChatGPT/Claude-only OAuth callbacks, and the built workspace (`dist/widget.html`).
- `src/ui`: the workspace (React, bundled by `scripts/build.mjs`).
  - **Dual standard.** The same `ui://` resource is returned as `text/html+skybridge` with `openai/*` metadata to ChatGPT and as
    `text/html;profile=mcp-app` with `ui.csp` to Claude. Tools carry both `_meta["openai/outputTemplate"]` and `_meta.ui.resourceUri`.
  - **Bridge** (`src/ui/bridge.js`). On ChatGPT it uses `window.openai` (`callTool`, `sendFollowUpMessage`, `requestDisplayMode`). On MCP Apps
    hosts it uses the `App` JSON-RPC bridge (`callServerTool`, `updateModelContext`, `requestDisplayMode`). The selection goes out through
    `updateModelContext` (MCP Apps) or `setWidgetState` (ChatGPT's older globals).
  - **Data adapter** (`src/ui/data.js`). Cuts each ten-event window, in the shape of the MCP lane's draft `get_chr_window_graph`
    (`morpheus.chr_window/v1`), from today's `open_workspace` payload. When the core ships that tool, windows come from it instead.
  - **Layout** (`src/ui/layout.js`). One project-wide story axis; nodes in category bands above it, placed by their events in the window.
  - **Context split.** The model gets one or two sentences in `content` and a compact `structuredContent` (ids, names, counts). The full
    workspace (nodes, edges, media, previews) travels in `_meta['mw/payload']`, which the hosts give to the app and not to the model.
    ChatGPT shows `structuredContent` to the model, which is why the payload is not there.

A host that cannot mount the app gets the same Markdown tables and receipts as morpheus-cloud-mcp.

## Commands

```bash
npm ci
npm test
node scripts/preview.mjs 4317
npm run sync-core
```

`npm test` builds the reference data and the workspace, then runs the tests (real SQL in PGlite).
`scripts/preview.mjs` serves the workspace as ChatGPT hosts it, with a seeded sample project of 42 CHR events: open `/?mode=inline` or
`/?mode=fullscreen`. It re-reads `dist/widget.html` on every load, so `npm run build` shows on a reload.
`npm run sync-core` pulls the shared core from ../morpheus-cloud-mcp.

Configuration: `.env.example`. Set `PUBLIC_ORIGIN` to this service, `MCP_ORIGIN` to the general service, `HOMEPAGE_ORIGIN` to `https://app.morpheuswire.io`.
