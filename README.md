# morpheus-cloud-sdk

The Morpheus Wire app SDK service for **ChatGPT and Claude**. It serves the inline workspace, `ui://morpheus-wire/workspace.html`, inside the chat:
the story graph with each node's image in its frame, the world (cast, places, props), media with uploads, and documents. The workspace looks
like the desktop app: same dark theme, accent colours, typefaces and graph categories.

Railway service `morpheus-cloud-sdk` (project `morpheuse-wire`, production) deploys `main` of `House-Epoch/morpheuswire-cloud-sdk` at
`https://morpheus-cloud-sdk-production.up.railway.app/mcp`.

General MCP hosts (Gemini, Grok, Kimi, Grokbot, CLIs) use **morpheus-cloud-mcp**. Both services run the same core (`src/core`), copied here from
`House-Epoch/morpheus-cloud-mcp` by its `scripts/sync-core.mjs`; `src/core/SYNC.json` records the source commit and
`tests/core-sync.test.js` fails if the copy is edited here. Change the core there, then run `npm run sync-core`.

## What is specific to this service

- `src/service.js`: role `sdk`, ChatGPT/Claude-only OAuth callbacks, and the built workspace (`dist/widget.html`).
- `src/ui`: the workspace (React, bundled by `scripts/build.mjs`).
  - **Dual standard.** The same `ui://` resource is returned as `text/html+skybridge` with `openai/*` metadata to ChatGPT and as
    `text/html;profile=mcp-app` with `ui.csp` to Claude. Tools carry both `_meta["openai/outputTemplate"]` and `_meta.ui.resourceUri`.
  - **Bridge** (`src/ui/bridge.js`). On ChatGPT it uses `window.openai` (`callTool`, `sendFollowUpMessage`, `requestDisplayMode`). On MCP Apps
    hosts it uses the `App` JSON-RPC bridge (`callServerTool`, `sendMessage`, `updateModelContext`, `requestDisplayMode`). Clicking a node,
    linking an image, uploading or opening a document calls the MCP tools from inside the chat.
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
`scripts/preview.mjs` serves the workspace as ChatGPT hosts it, with a seeded sample project.
`npm run sync-core` pulls the shared core from ../morpheus-cloud-mcp.

Configuration: `.env.example`. Set `PUBLIC_ORIGIN` to this service, `MCP_ORIGIN` to the general service, `HOMEPAGE_ORIGIN` to `https://app.morpheuswire.io`.
