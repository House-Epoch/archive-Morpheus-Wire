# Morpheus Wire: authenticated ChatGPT project access

This service uses the official Python MCP SDK 2.3.0 and stateless Streamable HTTP.
Its entrypoint is `python -m morpheus_chatgpt`.
It runs independently of Electron and the legacy local `mcp/` implementation.
The shared read service is `core.project_recall.ProjectRecallService`;
the cloud adapter reuses the existing Assets storage codec and owner records.

## Current capability

Six tools expose the connected account ID, owned projects, existing asset
records, hash-verified Story Atom projection excerpts, and five-minute media
links. Each call authenticates its account and checks project ownership.
Reads do not hydrate a workspace, advance a pipeline, or invoke a provider.

Story Atom Store remains authored source; graph JSON remains its projection.
An asset timestamp or project listing status does not establish current source,
approval or successful execution. Missing revision facts stay unavailable.

`MORPHEUSWIRE_MCP_METADATA_WRITES_ENABLED` defaults to `false`; only explicit
`true` or `false` values are accepted. When enabled, two additional tools use
`core.project_commands.ProjectCommandService`: `morpheus_rename_project`
changes an owned project's display name using an observed `metadata_revision`
and a caller-generated command UUID; `morpheus_get_project_command` recalls its
durable receipt after current-owner authorization. Their repository uses the
shared transaction RPC and its database guard checks. No filesystem, provider,
job, purchase, story source, or checkpoint writer is imported for these tools.

Keep the command UUID, project ID, proposed name and observed revision unchanged
after an unknown write outcome. Inspect its receipt or retry the same command.
A missing receipt is absence at the time of that read, not proof an in-flight
request cannot commit. A revision conflict requires recall and reconciliation
before a new command. Display-name metadata revision is separate from Story
Atom source, approval and execution revisions.

## Tool descriptors

Version 0.2.0 declares native structured result schemas through the official SDK.
A narrow public SDK middleware copies each explicit `_meta.securitySchemes`
declaration into the top-level `securitySchemes` required by ChatGPT. It preserves
the SDK's full serialized envelope and fails closed on missing or conflicting
policy. Token, scope and project checks remain in their existing boundaries.
The middleware API is provisional in SDK 2.x; keep the exact 2.3.0 pin and test
the actual supported wire responses before upgrading.

## OAuth modes

`MORPHEUSWIRE_MCP_OAUTH_MODE=hosted` enables the dedicated Morpheus issuer.
It uses existing Supabase account authentication, explicit browser consent,
DCR with exact ChatGPT callbacks, S256 PKCE, resource-bound opaque tokens,
durable code consumption, refresh rotation and grant revocation.

`external` retains the separately configured strict RS256/ES256 JWT verifier.
External mode requires its explicit issuer, JWKS URL, resource and client-ID
allowlist. It never accepts a website session or privileged key as an MCP user.

Hosted settings:

- `MORPHEUSWIRE_MCP_RESOURCE`: the exact HTTPS endpoint ending in /mcp.
- `MORPHEUSWIRE_MCP_REDIRECT_URIS`: comma-separated exact approved ChatGPT callbacks.
- `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_ANON_KEY`: existing account/storage configuration.
- `SUPABASE_PROJECT_ASSET_BUCKET` and `SUPABASE_PROJECT_EXPORT_BUCKET`: existing bucket names where configured.
- `MORPHEUSWIRE_MCP_BIND_HOST` and `PORT`: listener configuration.
- `MORPHEUSWIRE_MCP_METADATA_WRITES_ENABLED`: staged metadata-tool exposure;
  defaults to `false`, with invalid values rejected at startup.

Read tools and command-receipt inspection require `morpheus:read`; renaming also
requires `morpheus:write`. This grant covers project display metadata only; future
story writes and operation/spend permissions require separate reviewed consent. The transport continues to require only the read scope,
so existing connections can list tools and recall projects. Enabled discovery
advertises both supported scopes. Tool security metadata and an insufficient-scope
result's `mcp/www_authenticate` challenge describe the additional permission.

In hosted mode, write consent must be requested explicitly by a client registered
for both scopes. When this feature is enabled, newly registered clients that omit
their registration scope receive both capabilities; disabled registrations
default to read capability. A write-capable registration alone grants nothing. An omitted
authorization scope still defaults to read-only consent, and refreshing a token
cannot add a scope. Existing read-only registrations and grants are not silently
upgraded; existing read-only client registrations may require a fresh supported
registration/relink and a new explicit consent. ChatGPT's handling of this transition must be
verified as a separate real connection outcome before advertising write access.
External-issuer mode requires its separately administered explicit write consent
and resource-bound tokens; merely enabling this service flag cannot establish it.

Disabling the feature removes both metadata tools and stops new write
registration/consent. Existing grants keep exactly their recorded scopes for read
access, refresh and revocation. Re-enabling does not upgrade any grant. Current
account and project authorization remain required on every call.

The consent page supports existing password accounts and verified TOTP factors.
Accounts with verified MFA must present AAL2. SSO-only, passwordless-only and
phone-MFA sign-in are not implemented in this first consent UI. Credentials go
directly to Supabase Auth; session bearers are verified and never persisted by
Morpheus OAuth. Public browser keys are validated before entering HTML.

Access lasts at most ten minutes. Pending consent lasts ten minutes; an
authorization code lasts two minutes; each grant has a thirty-day absolute
expiry. Valid-PKCE code reuse or authenticated refresh reuse revokes that grant,
including tokens returned by a racing winner. An ambiguous lost token response
can require relinking. It does not permit replaying a paid operation.

## Private persistence

Apply `supabase/migrations/20261008193350_morpheus_oauth_record_boundary.sql`
before enabling hosted mode. It adds only private security records and two
service-role-only RPCs. It does not change project, source, asset or finance rows.

The record store atomically checks revisions and required expiration predicates
using database time after locks. New credentials and prior consumption commit
together. Private auth records never enter project download or offline sync.

Metadata writes require a separate staged rollout. First apply
`20261008210000_project_metadata_commands.sql`, which adds records and RPCs but
does not activate writer guards. Deploy the updated website and compatibility
writers, including revision-aware rename and preservation of existing names on
creation replay/mirror upsert. Then apply
`20261008210100_project_metadata_commands_activation.sql` to enable both guards
atomically. The rename RPC returns `PT503/project_metadata_contract_unavailable`
until both expected guards are correctly attached and enabled. Only after these
checks and the old-writer cutover are proved should the MCP flag be enabled.
No automatic schema migration or guard activation occurs at MCP startup.

Admission bounds: 16 observed/written records per transaction, 32 KiB payloads,
128 KiB transaction data, 200 new clients per hour, 40 requests per ten minutes
per client, 5,000 total clients, 50,000 total requests and 200,000 total records.
Capacity failures fail closed. Automated pruning is not enabled; preserve
consumed credentials until their grant's absolute expiry when adding retention.

## Build and deployment

Use the dedicated dependency environment in this same checkout. Never install
the official SDK into the legacy .venv, which has a competing mcp namespace.

```powershell
.\.artifacts\chatgpt-mcp-venv\Scripts\python.exe -m pytest -q services/chatgpt_mcp/tests tests/test_project_recall.py tests/test_project_commands.py tests/test_project_commands_http.py
node --test tests/postgres/morpheus-oauth.test.mjs
node --test tests/postgres/project-metadata-commands.test.mjs
.\.artifacts\chatgpt-mcp-venv\Scripts\python.exe scripts/build_chatgpt_mcp_context.py --output .artifacts/chatgpt-mcp-build-<unique-name>
```

The builder exports only committed Git blobs from this checkout. Working-file
changes cannot enter the artifact. It includes Git/blob and content-hash receipts,
selected Python packages,
dependency pins and dedicated Docker/Railway configuration. It excludes local
projects, provider credentials, environment files, submodules and the legacy MCP package.
It is a build output, not a second checkout. Deploy that artifact only to the
separate morpheus-chatgpt-mcp service in the existing Railway project.

Root website/worker startup and configuration stay separate. No automatic
migration runs at service startup. /healthz is liveness, not proof of storage,
OAuth consent or a real ChatGPT connection. Railway's documented healthcheck
host is allowed alongside the configured public host.

## Verification and release outcomes

The isolated suite blocks external HTTP. It exercises the actual SDK HTTP
handlers, synthetic consent, fresh-process token persistence, wrong-resource
and cross-owner rejection, duplicates, rotation/reuse, expiration, rollback,
media references, and profile-tool output. PGlite executes the actual migration
and its privilege checks; hosted concurrent RPC checks are reported separately.
The metadata-scope suite uses the actual SDK HTTP handlers with in-memory account
and repository collaborators to test consent, discovery, tool scope challenges,
strict revisions and bounded receipt/error delivery. It is not database or
restart proof; the separate real PostgreSQL fixture provides those results.

A deployed healthy endpoint, a saved plugin, a linked ChatGPT account, cloud
recall, local operation and actual provider execution are distinct results.
Backend diagnostics and synthetic OAuth sessions do not prove account linking.
No paid generation is part of these checks.

See `docs/01-architecture/ChatGPT OAuth Contract.md` for authority decisions
and `docs/01-architecture/ChatGPT First Migration.md` for the broader migration.

## Official references

- https://developers.openai.com/plugins/build/mcp-server
- https://developers.openai.com/plugins/build/auth
- https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization
- https://supabase.com/docs/guides/auth/oauth-server/oauth-flows
- https://supabase.com/docs/guides/getting-started/api-keys
- https://docs.railway.com/cli/up
- https://docs.railway.com/deployments/healthchecks
