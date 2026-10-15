# Morpheus Wire for ChatGPT — v0.2 local candidate

Private project library, versioned logical documents, canonical cid graph storage/query, private media reservations/finalization/selection/playback capabilities, exact reference workflow retrieval, and a standard MCP App React workspace. Authenticated get_profile exposes the stable opaque owner ID. Native Story Atom execution, wave orchestration and external media generation are subsequent milestones. No local Electron IPC or subprocess is used at runtime.

This candidate has local SQL and HTTP verification. **UI verification is blocked and this is not a release acceptance claim.** Playwright's bundled Chromium is absent, and native Browser access to the local fixture was denied. No browser workaround was attempted after denial. See IMPLEMENTATION_REPORT.md.

## Local commands (no secrets or cloud required)

    npm ci --ignore-scripts
    npm run build
    npm test

npm test builds first so the exact reference package is present. Build checks all 323 SHA256-manifested files before bundling the widget. PGlite tests create test-only auth/storage schemas and apply the exact production migration locally. External identity fixtures are labeled; no production rows are created.

After browser access is available, run:

    npm run test:ui

The UI script fails explicitly when a browser is missing; it does not skip. It can use a locally installed browser with MWCP_TEST_BROWSER set to its executable path. The explicit local host fixture uses the standard AppBridge and a real local PGlite-backed HTTP MCP server; external Supabase identity and host are mocked and labeled in the visible banner. Screenshots are intended at 1440x900 and 390x844. Actual Storage/ChatGPT/mobile verification remains separate. A fixture service can be started with node tests/serve-fixture.js; it prints a localhost URL.

Homepage, using its existing lockfile:

    cd ../homepage
    npm ci --ignore-scripts
    npm run build

No global tools, migrations, deployments, push, email, paid provider or cloud administration were performed.

## Review and migration path (Luna)

Review migrations/mwcp_workspace_oauth.sql, then register/apply that single additive migration through the Supabase connector to project kvxxkubbdhexasypmvil. It adds mwcp_* public objects, the private mwcp-media bucket, and a restrictive Storage policy scoped to that bucket (a true predicate leaves every other bucket unchanged). No extension; existing beta/recovery schema and auth.users remain untouched. The migration is one transaction and deliberately fails on conflicting pre-existing names/bucket rather than silently changing security. Preflight such collisions before registration.

Configure Railway references after review, never source values:
- SUPABASE_URL, SUPABASE_SECRET_KEY, SUPABASE_PUBLISHABLE_KEY (same project as homepage; publishable key is not needed by the private server adapter).
- PLUGIN_ORIGIN=https://chatgpt-plugin-cloud-service-production.up.railway.app
- HOMEPAGE_ORIGIN=<one canonical existing homepage HTTPS origin>
- HOMEPAGE_ALLOWED_ORIGINS_JSON=["https://morpheuswire.io","https://app.morpheuswire.io"] (explicit additional consent/connection browser origins)
- PORT=3000
- TERMS_VERSION=<current homepage terms version> if terms enforcement is desired.
- Optional OAUTH_REDIRECT_URIS_JSON is an array of additional exact HTTPS callbacks; default only the official stable callback.

Homepage optional variables: CHATGPT_PLUGIN_ORIGIN (canonical plugin origin by default); CHATGPT_INSTALL_URL (published official HTTPS chatgpt.com directory/plugin URL only). Unset install URL shows Publication pending, copyable MCP URL, and honest developer setup. There is no invented prefilled installer. Existing pages work with optional variables unset. The existing Supabase password UI is reused; current beta terms gate grants only, while denial and connection management remain accessible without new terms; the opaque request stays in the hash across reload and same-tab sign-in. Connection management lives on #/chatgpt.

Production build must retain build-data/ privately alongside src/, and dist/ for static widget assets. Build with dev dependencies present (esbuild); run node src/server.js after build. Only dist/ is served as /widget. reference/, build-data/, env and node_modules are never static roots. /health is liveness; /readyz must return 200 only after the new DB schema is accessible.

Rollback/recovery: stop exposing the candidate or restore the previous application build; retain new durable tables and private media. Do not drop projects/history to roll back application code. Existing homepage behavior remains compatible; OAuth connections can be revoked without deleting projects. A database rollback after accepting real user data requires a reviewed backup/restore plan.

## Practical post-migration acceptance

1. /health 200; /readyz 200 against the actual database. Verify discovery exact issuer and /mcp resource and the stable callback shown by ChatGPT management.
2. Existing homepage sign-in, recovery, beta terms, downloads, branding and feature-unset pages still work. Preserve a pending hash request through reload/sign-in. Observe explicit Allow and Deny; no automatic consent.
3. In actual ChatGPT: initialize, tool discovery, authorize with S256, create/reopen project, write/read a document using returned revisions, reject stale revision, query/save a cid graph retaining nested unknown fields. Correlate request IDs, returned UUIDs/revisions and durable DB rows.
4. Upload authorized image/video/audio samples using widget-only signed capabilities, verify Storage object metadata, finalize, select, play, refresh expired reads and reopen persisted selection. Check wrong-size/type/missing objects stay pending.
5. Revoke connection in homepage; existing capability must fail. Reconnect and confirm the same projects persist.
6. Native browser responsive review at 1440x900, 1024x768 and 390x844, console/network errors, empty/loading/error states, keyboard controls, fullscreen/fallback. Then host/mobile testing with user consent.

A build or a local host fixture cannot prove these live acceptance steps. Contracts: docs/contracts.md. Source provenance: reference/manifest.json (read-only source commit cb9dec548d3a5b1b8a0c42ae9e2eae26a03913e6).

Luna review patch: npm test now has 30 passing tests, including exact stored-resource audience checks, wire securitySchemes/profile, selection revisions, pure conversation-state behavior and non-mutating Git snapshot filtering. No browser tests were run during that patch pass; the earlier UI acceptance gap remains. See IMPLEMENTATION_REPORT.md and docs/reference-provenance.md.
