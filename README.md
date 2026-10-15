# Morpheus Wire Cloud MCP

**Release 0.3.0: authenticated cloud workspace and host-assisted workflow planning. This is NOT the completed media orchestration engine.**

The service is built in `House-Epoch/morpheus-cloud-mcp`. `House-Epoch/morpheuswire-local-electron` is an immutable reference for this work and was not edited. The homepage integration lives separately in `House-Epoch/morpheuswire-homepage`.

## Available

- Streamable HTTP MCP at `/mcp`, OAuth discovery, PKCE S256, dynamic client registration, exact registered redirects, resource-bound opaque grants, rotating refresh tokens and revocation.
- A shared, tenant-isolated Supabase project workspace: projects, source documents with immutable history, graph storage, media reservations, verified finalization, signed previews and selections. Existing `mwcp_*` tables and the private `mwcp-media` bucket remain the canonical owners. There is no duplicate cloud project database.
- A portable MCP Apps workspace for compatible hosts, with ordinary text and structured tool results for other MCP hosts.
- 323 reference snapshots pinned to Electron commit `49b5ca9d144d03674e7d73a6c379886c85d8e656`. Builds verify original byte hashes. UTF-8 and BOM-declared UTF-16 are decoded explicitly; decoded text has its own hash. No silent replacement characters are accepted.
- `get_workflow_contract`: the reference production order, ownership rules and explicit implementation limitations.
- `get_stage_doctrine`: complete original instruction files, paginated by file rather than truncating their text. It includes role, emit and thinking material available in the pinned reference snapshot.
- `create_workflow_plan` and `read_workflow_plan`: a durable, revision-checked planning document at `story/cloud_workflow.json`. A plan is not an execution receipt or an approval ledger. Authorized project writers can edit it with the ordinary document tools.
- `get_media_delivery`: a two-minute signed URL for an already finalized, owned asset, visible to reasoning hosts without embedded UI.
- Public `/connection-catalog`, health `/healthz` and database readiness `/readyz`.

## Not implemented or not verified

| Requirement | Current state |
| --- | --- |
| Downstream Higgsfield / Runway OAuth | Not implemented. Catalog entries are always disabled. |
| Arbitrary custom MCP connections | Not implemented. No arbitrary network proxy is exposed. |
| Provider tools discovery and dispatch | Not implemented. |
| Durable paid-operation approval, leases, idempotency and reconciliation | Proposed only. No dispatcher exists. |
| Provider result import into private Storage | Not implemented. Existing uploaded/stored media is supported. |
| Native Story Atom execution | Not ported. Its instructions are reference material, not evidence of execution. |
| Native moodboard, reference, Director Board, video and assembly pipeline parity | Not established. |
| Output quality matching Electron | Not tested or claimed. |
| Actual ChatGPT / Claude personal OAuth installation | Protocol and local database tests pass; real user approval has not been performed. |
| Public app-directory one-click installation | No published install URL is configured. Buttons open supported setup surfaces instead. |
| Gemini consumer website / local CLI OAuth | Not verified; this release only accepts HTTPS callbacks, so native localhost callbacks are not supported. |

Remote write attempts for the new provider credential layer were blocked during implementation. Those modules were not written or deployed. The service deliberately reports `provider_dispatch: false` and `native_engine_execution: false` instead of simulating these capabilities.

## Reference workflow

Conversation and source graph -> story authoring -> style moodboard -> references -> selected cut -> six-cell Director Boards -> video -> optional voiceover and assembly.

The source graph owns narrative facts. Plans and images must not replace it. Paid stages require explicit creator approval in a future executing implementation. Model output, a UI click, a plan document or the presence of an image must never be treated as an authorization or a provider completion receipt.

A connected reasoning host supplies reasoning during tool calls. This integration does not grant autonomous access to that host's inference API or full chat history. Local CLI commands inside the pinned instructions are reference-only and must not be reported as having executed on this service.

## Connections and homepage

Canonical service: `https://morpheus-cloud-mcp-production.up.railway.app`

MCP endpoint: `https://morpheus-cloud-mcp-production.up.railway.app/mcp`

Homepage route: `https://morpheuswire.io/#/connectors`

The new homepage surface uses the existing Supabase sign-in and terms flow. Cloud host consent returns to `#/connectors?request=...`. The earlier plugin's `#/chatgpt` route is retained. Authorization listings use the existing shared account API and can include grants belonging to the earlier plugin; they are not live-session indicators.

Default registered HTTPS callback destinations include ChatGPT's connector callback and Claude's `claude.ai` / `claude.com` callbacks. Additional exact HTTPS callbacks may be configured with `OAUTH_REDIRECT_URIS_JSON`. Providers or clients with other callbacks need explicit configuration or additional implementation.

`CHATGPT_INSTALL_URL` and `CLAUDE_INSTALL_URL` are optional, validated official-host URLs. They are not fabricated from JSON or assumed to exist. Without them, the catalog clearly labels the flow as manual setup. Generic MCP configuration is a fallback, not a universally supported install payload.

## Deployment

Existing Railway project: `morpheuse-wire`, production, service `morpheus-cloud-mcp`.

Existing Supabase project: `morpheus-wire`, reference `kvxxkubbdhexasypmvil`.

Required runtime settings:

```text
NODE_ENV=production
PORT=3000
RAILPACK_NODE_VERSION=24
PLUGIN_ORIGIN=https://morpheus-cloud-mcp-production.up.railway.app
HOMEPAGE_ORIGIN=https://morpheuswire.io
HOMEPAGE_ALLOWED_ORIGINS_JSON=["https://app.morpheuswire.io","https://web-home-production-345d.up.railway.app"]
SUPABASE_URL=<Railway reference to web-home.SUPABASE_URL>
SUPABASE_SECRET_KEY=<Railway reference to web-home.SUPABASE_SECRET_KEY>
TERMS_VERSION=<Railway reference to web-home.TERMS_VERSION>
```

No secrets belong in source, client bundles, link payloads, logs or tool results. Railway reference variables reuse the existing project's configuration without printing secret values.

The SQL under `migrations/mwcp_workspace_oauth.sql` documents the already deployed shared foundation. **Do not replay it against production.** The file under `docs/proposed/` is an **unapplied design draft**, not a ready production migration, and is not consumed by startup or deployment.

```sh
npm ci
npm test
npm run build
npm start
```

## Verification

38 local automated tests passed after integration, including actual MCP/HTTP protocol handling, local Postgres/PGlite OAuth state, tenant isolation, resource binding, token replay/revocation, revision/idempotency conflicts, immutable source history, private media gates, canonical workflow-plan persistence and full decoded-doctrine hash checks.

External Supabase identity and Storage capability minting are mocked in the local HTTP fixtures. No real user OAuth consent or paid provider media operation was exercised. Production health and readiness must be checked separately after deployment; successful local tests are not a claim of end-to-end provider execution.

## Rollback and completion boundary

The cloud repository began at `6b9966fd6a3d7e6ebdf5a83b1cbcbc533a3848a2`, a README-only commit whose Railway deployment failed. Reverting there removes the runnable service. Prefer fixing or deploying a reviewed known-good application revision; do not delete shared Supabase data.

The homepage baseline is `8ee6a8a7148a1a5a609375f16fb025df85d22024`. Removing `MORPHEUS_CLOUD_ORIGIN` and redeploying hides the optional new surface while preserving the earlier plugin and download flows.

Completion of the requested orchestration requires a separately tested provider authorization and routing layer, an authoritative approval/operation state machine, recovery without duplicate spending, actual provider-to-Storage ingestion, native workflow validation ports, and real host/provider approval tests. A planning document must never be promoted into that authority.
