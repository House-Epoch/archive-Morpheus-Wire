# morpheus-cloud-mcp

> **Cloud execution conversion branch:** backend-only provider dispatch and recovery substrate is under verification.
> See [cloud execution contracts](docs/contracts/cloud-execution.md) for implemented behavior and required release gates.
> `PROVIDER_DISPATCH_ENABLED` defaults to false. Pre-authorized budgets, async ingestion and end-to-end operational parity are not yet complete.
> Do not sync changes into or deploy the SDK repository from this branch.

The general Morpheus Wire MCP service. Any MCP host can connect to it with one link,
`https://morpheus-cloud-mcp-production.up.railway.app/mcp`. It mirrors the desktop app's project, Story Atom graph,
media and document actions against the shared Supabase project without depending on the desktop app.

The inline `ui://` workspace for ChatGPT and Claude is served by its sibling service, **morpheus-cloud-sdk**
(`House-Epoch/morpheuswire-cloud-sdk`). Both run the same core, which lives here in `src/core` and is copied there by
`scripts/sync-core.mjs`.

## How a request is handled

1. **OAuth 2.1.** `/.well-known/oauth-protected-resource` and `/.well-known/oauth-authorization-server` advertise the
   endpoints. Registration, authorize, token and revoke answer at `/oauth/*` and at the root (`/register`,
   `/authorize`, `/token`, `/revoke`). PKCE S256 is required. Sign-in and consent happen on the homepage
   (`HOMEPAGE_ORIGIN/#/connectors?request=…`).
2. **Early exit.** The homepage asks `/oauth/requests/:id` with the person's session. When that person already
   approved the same client for the same access, the response says `prior_approval: true` and the homepage approves
   at once, so nobody sees consent twice. Re-approval reuses the existing connection instead of adding another.
3. **Capability router** (`src/core/router.js`). Each `/mcp` request needs a bearer token. The router reads the
   `?client=` hint, the `initialize` clientInfo (remembered per connection, since transport is stateless), the OAuth
   client name and the User-Agent. It then sets four buckets:
   - `surface`: `inline_app` (only on the sdk service), `chat_exposed` or `compact_receipt`
   - `orchestrate`: `autonomous_loop` (atomic tools plus `verify_workspace`) or `server_batched` (the `run_*` macros)
   - `media_drive`: `stream_and_sync` or `reference_only`
   - `reasoning`: `read_write` or `read_only`, from the connection's scopes; the SQL gateway enforces ownership
4. **Surfaces** (`src/core/surfaces.js`).
   - `inline_app`: a one-line `content`, a `structuredContent` digest for the model (`morpheus.llm_digest/v1`: every
     id it can act on, about 1,500 tokens) and the full payload in `_meta['mw/payload']`. Hosts pass `_meta` to the app
     and not to the model. Signed preview URLs travel only in `_meta`.
   - `chat_exposed`: Markdown tables, an inline SVG graph and an `<mcp_display_directive>` in `content`, plus
     `_meta.returnDisplay`.
   - `compact_receipt`: one JSON receipt with the batched steps and a link back to the homepage.

The callable `morpheus_story_atom`, moodboard, reference-plate, Director Board, video, audio/assembly and workflow-orchestrator MCP prompts are available through `prompts/list` and `prompts/get`. Story Atom is assembled from the six canonical cloud files in `prompts/levels/1.md` through `6.md`; the agent records sequential validated level passes without a per-level approval, then obtains one approval at the story-to-media transition. Host initialization includes the skills and tool-routing instructions. Host profiles expose the workflow tools required by each skill, including server-batched clients. Media planning tools prepare provider requests; they do not claim an image or clip was generated or persisted. Provider submissions still require the exact job approval through the confirmed browser-session flow.

## Hosts

| Host    | Service | Surface         | Orchestration   |
| ------- | ------- | --------------- | --------------- |
| ChatGPT | sdk     | inline_app      | autonomous_loop |
| Claude  | sdk     | inline_app      | autonomous_loop |
| Gemini  | mcp     | chat_exposed    | autonomous_loop |
| Grok    | mcp     | chat_exposed    | server_batched  |
| Kimi    | mcp     | chat_exposed    | server_batched  |
| Grokbot | mcp     | compact_receipt | server_batched  |

`GET /connection-catalog` lists these hosts with a per-host link (`…/mcp?client=<id>`) for the homepage.

## Tools

- **reasoning:** projects, documents and the graph:
  - project and document tools: `list_projects`, `create_project`, `open_project`, `open_workspace`,
    `list_documents`, `read_document`, `write_document`
  - graph tools: `read_graph`, `query_graph`, `save_graph`
  - Story Atom mirrors of the desktop actions: `get_project_context`, `graph_node`, `update_story_node`,
    `generate_story_bible`, `questionnaire`
  - scoped story reads: `get_story_node`, `get_chr_window_graph` (the 10-CHR window)
  - guided stages: `get_project_state` (resume), `complete_stage`, `reopen_stage`, `set_cut`
  - `verify_workspace`
  - pinned desktop doctrine and plans: `get_workflow_contract`, `get_stage_doctrine`, `list_workflow_instructions`,
    `read_workflow_instruction`, `create_workflow_plan`, `read_workflow_plan`
- **media_drive:** `list_media`, `get_media_delivery`, `link_node_media` (links an asset to nodes with a role),
  `list_node_media`, `unlink_node_media`. The inline app also gets `reserve_media_upload`, `finalize_media_upload`,
  `select_media` and `refresh_media_preview`; every other surface is refused them.
- **macros:** `run_graph_batch` (one transaction, every host), and for `server_batched` hosts `run_workspace_snapshot`,
  `run_link_media` and `run_story_bible`.

The data contracts are in [docs/contracts/](docs/contracts/README.md). Story nodes are identified by
`(project_id, cid, scope)` and carry `version`, `revision_id`, `is_stale` and `locked`; writes take `expected_version`
and fail with `REVISION_CONFLICT` when it is behind. Media meets nodes only through associations with a role. The
graph document (`graph/project_graph.json`, `storyatom.graph/v1.5`) is now an export of the tables; its
`fields.media_id` is read-only, derived from the node's primary thumbnail.

The cloud service does not run the Story Atom wave engine, local models or paid media generation. Hosts author the
graph with the tools above, using the pinned doctrine.

## Media providers (Higgsfield, Runway)

Morpheus Wire connects to each provider's MCP server as an OAuth client (`src/core/providers.js`): standard discovery
(protected-resource metadata → first authorization server), dynamic client registration, PKCE S256 and the `resource`
parameter. The homepage drives it with the person's session:

- `POST /providers/:id/start` → the provider's authorize URL
- `GET /providers/:id/callback` (the provider redirects here) → `#/connectors?tab=media&provider=…&status=…`
- `GET /providers/:id/check` → signs in to the provider's MCP server with the stored token and lists its tools
- `GET /providers/connections`, `POST /providers/:id/disconnect`

Tokens and PKCE verifiers are sealed with AES-256-GCM (`PROVIDER_TOKEN_KEY`, 32 bytes base64, the same on both
services) before they reach Supabase (`mwcp_provider_*`, service role only), and refresh a minute before expiry.
Agents see connections through `list_media_providers`. The execution branch adds schema-checked provider calls behind a default-off gate and an exact-request approval fallback.
The agreed pre-authorized budgets and durable async ingestion remain release blockers; see the execution contract.

## Data

Supabase project `morpheus-wire` (`kvxxkubbdhexasypmvil`). The migrations in `migrations/` carry the version numbers
they were applied with. Every project, graph and media call goes through `mwcp_gateway`, which checks the token hash,
scope and resource and scopes rows by `owner_user_id`. Row-level security is on for every table.

Since v0.6 the story lives in `mwcp_story_nodes` (with immutable history in `mwcp_story_node_versions`) and
`mwcp_story_edges` (authored and derived); media links in `mwcp_node_media`; stage state in `mwcp_stage_state`.
`mwcp_graph_nodes` and `mwcp_graph_edges` were read once by the v0.6 backfill and are no longer written.

Media lives in the private `mwcp-media` bucket and is reachable only through five-minute signed URLs.

## Configuration

See `.env.example`.

- `PUBLIC_ORIGIN`: this service's origin. `PLUGIN_ORIGIN` is still read.
- `SDK_ORIGIN`: the sdk service, used for catalog links.
- `HOMEPAGE_ORIGIN` and `HOMEPAGE_ALLOWED_ORIGINS_JSON`: where consent happens and which browsers may call the
  consent API.
- `SUPABASE_URL` and `SUPABASE_SECRET_KEY`
- `TERMS_VERSION`: consent requires the current beta terms.
- `OAUTH_REDIRECT_URIS_JSON`: extra callbacks.
- `OPENAI_APPS_CHALLENGE`: OpenAI's domain-verification token for a ChatGPT plugin submission, served as plain text at
  `/.well-known/openai-apps-challenge` (404 when unset).

## Commands

```bash
npm ci
npm test
npm start
node scripts/sync-core.mjs ../morpheuswire-cloud-sdk
```

`npm test` builds `build-data/` from the hash-checked `reference/` first. Tests run the real SQL in PGlite.
`sync-core` needs the shared files committed first.

Railway service `morpheus-cloud-mcp` (project `morpheuse-wire`, production) deploys `main`.
