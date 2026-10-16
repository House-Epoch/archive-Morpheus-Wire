# Cross-repository ChatGPT inline workspace incident review

Status: **investigation and review only; no runtime patch proposed for merge yet**.

## Confirmed observations

Earl's October 15 console log shows a ChatGPT-hosted widget GET returning **404** for `open_workspace`, requesting `ui://morpheus-wire/workspace-d99e6424c393.html`. A separate `runner.html` CSP error blocks inline JavaScript. A `contentScript.js` sandboxed `sessionStorage` error may originate from an extension and is not yet attributed to Morpheus Wire.

Railway SDK production logs around 21:37 Arizona time show OAuth registration 201, consent 200, token 200, initialize 200, tools/list 200, and resources/list 200. ChatGPT's `server/discover` probe with protocol version `2026-07-28` returned 400 repeatedly, but other requests continued successfully. Other sessions returned 200 for resources/read; Earl's exact hashed resource has not been independently verified.

## Three-repository authority map

1. **House-Epoch/morpheuswire-homepage**: `chatgpt-config.mjs`, `src/config.ts`, and `src/CloudConnectors.tsx` route ChatGPT/Claude to the SDK origin and other hosts to the general MCP. Check generated installation links, app/connector identity, and deployed origin variables. No homepage edit is justified yet.
2. **House-Epoch/morpheus-cloud-mcp**: authoritative shared core and MCP catalog. `src/core/tools/index.js` advertises the hashed `uiUri` via tool metadata. `src/core/app.js` calculates the content hash and serves resources/list and resources/read. The SDK documentation says core is copied using `scripts/sync-core.mjs`; any shared-core correction must originate here and then be synchronized, not forked.
3. **House-Epoch/morpheuswire-cloud-sdk**: owns inline UI build and delivery. `scripts/build.mjs` currently generates `dist/widget.html` containing a bundled IIFE inside `<script>...</script>`. This is a plausible source of the CSP violation; validate the host's supported script-loading mechanism before replacing it. `src/core/app.js` in the SDK is a copied shared-core surface.

Railway production source mapping confirms all three services deploy from their respective `main` branches; the SDK last deployed commit `f97ab082` at 21:27:54 Arizona time, shortly before Earl's test.

## Review tasks before a surgical patch

- Reproduce the widget 404 with the **same app/connector identity** and capture ChatGPT's response body. Distinguish host-side lookup/cache failures from MCP resource errors.
- Compare `open_workspace` tool metadata URI, `resources/list` URI, and `resources/read` URI and MIME on the deployed SDK for the exact hash. Confirm the HTML bytes and hash match the running build.
- Determine which script packaging is supported by ChatGPT's sandbox CSP. Do **not** assume an external remote script is allowed. If supported, change only SDK-owned build/asset delivery, with immutable assets and appropriate CSP resource declarations.
- Check whether `server/discover` is part of the supported contract; do not fabricate protocol support merely to eliminate a 400.
- Validate homepage's ChatGPT installation link targets the current SDK app registration, including fresh-account installation and stale-connector handling.
- If shared core needs changing, patch MCP authority first, synchronize SDK core through the documented workflow, and test both services.
- Run unit/contract tests plus end-to-end fresh-user ChatGPT launch. Acceptance: no widget 404, no CSP script violation, exact resource URI parity, and no OAuth or other-host regressions.

**Not in scope:** changing local Electron reference, blindly rewriting OAuth, or merging before independent agent review.
