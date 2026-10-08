# ChatGPT OAuth and hosted recall contract

Status: implemented authenticated recall boundary with a gated metadata extension,
2026-10-08. Actual deployment and account-linking evidence is recorded in
`ChatGPT First Migration.md`.
Scope: account linking, project/story/media recall and separately consented
project display-name commands. This does not approve story persistence
replacement, operation execution or spending.

## Goal and surfaces

A user connects an existing Morpheus account in ChatGPT, explicitly grants
`morpheus:read`, recalls their owned projects and Story Atom projections, and
receives an authorized existing media link. The hosted service runs independently
of Electron, a sidecar, and the user's computer. The existing website and worker
keep their current entrypoints.

## Authority

- Supabase Auth remains the existing account authenticator and account-status
  authority. A website session is accepted only at the consent boundary after
  verification against that authority. It is never an MCP bearer credential.
- A separate Morpheus authorization service, using the official Python MCP SDK
  handlers, owns OAuth client registrations, authorization requests, explicit
  consent grants, one-use codes, access tokens, refresh rotation and revocation.
- The MCP resource server accepts only a verified token bound to its exact
  issuer, client, account, resource and scope. Each domain call checks current
  project ownership; asset access also checks its project and hash.
- OAuth records are account/security records in a private `morpheus_oauth`
  schema. They are excluded from project download, offline outboxes and mirrors.
- Existing project, story, asset, job, purchase and financial owners are unchanged.

## Why this issuance adapter

Supabase's documented OAuth scopes are OIDC profile scopes and do not establish
Morpheus operation permissions. A project-wide custom access-token hook runs
for all issuance. The dedicated boundary preserves `morpheus:read` and exact
resource binding without changing token behavior for existing users or clients.

The existing external-JWT verifier remains strict and separately configured.
Hosted issuer mode uses cryptographically random opaque tokens: only SHA-256
digests are stored, and the active durable grant is checked on each request.
Opaque tokens are not interpreted as Supabase sessions or forwarded to providers.

## Separately consented metadata capability

The metadata extension defaults off. When enabled, protected-resource discovery
can advertise `morpheus:write`, and renaming requires both read and explicit write
consent. That permission covers project display metadata only. Source authoring
uses a distinct future `morpheus:story:write` permission; operation execution and
spending also require separately reviewed consent and authority.

An omitted authorization scope still requests read only. New client registration
capabilities are not user consent. Existing registered clients and grants are not
upgraded, refresh cannot add scope, and disabling tools preserves existing grants
for read/refresh/revocation. Real ChatGPT handling of previously registered
read-only clients remains a separate connection proof.

Each SDK tool descriptor publishes its explicit top-level security schemes and
native structured result schema. The compatibility mirror remains in `_meta`.
Scope failures preserve `mcp/www_authenticate` in the tool error for the host's
supported consent flow. See `Project Metadata Commands.md` for transaction and
writer-cutover authority.

## Canonical security records

Each auth record has `schema_version=1`, one stable key, a payload, and a
monotonically increasing storage revision. Record kinds are client, request,
grant, code, access and refresh. Secret-derived record keys are SHA-256 digests.

- Client: SDK-generated ID, exact registered redirect URIs, allowed grant types,
  authentication method, and a hash of any confidential-client secret.
- Request: random request identity, exact issuer/resource/client/scopes, PKCE
  S256 challenge, exact redirect URI, caller state, expiry and browser binding.
- Grant: immutable account/client/resource/scopes binding, creation/absolute
  expiry, and revocation state. Consent is required for each new grant.
- Code: random one-use secret digest, its grant, PKCE/redirect binding, short
  expiry, and consumed state.
- Access: random secret digest, grant reference and short expiry.
- Refresh: random secret digest, grant reference, absolute expiry and consumed
  state. A used refresh token revokes the associated grant.

The storage adapter performs atomic compare-and-swap over all participating
records. Code redemption and refresh rotation have one winner across processes.
New tokens and consumption of the prior credential commit in one transaction.
A lost token response may require relinking; raw issued secrets are not retained
for replay. This is separate from paid-operation replay, which must recover the
original durable provider/purchase identity.

## Account, client and browser boundaries

- Registration is limited to explicitly configured exact ChatGPT redirect URIs.
  No arbitrary callback host, callback wildcard or client-metadata URL is fetched.
- The SDK handles standard OAuth parsing, redirect registration, PKCE and token
  flow; the adapter validates a single exact `resource` on authorize and token,
  including refresh, before delegation.
- Metadata advertises only implemented authentication methods. Every successful
  and error authorization redirect includes the exact issuer (RFC 9207).
- Consent binds a short-lived request to an HttpOnly, Secure, SameSite browser
  cookie. POST requires the exact origin, browser binding and explicit decision.
- The sign-in page sends account credentials directly to Supabase Auth. Morpheus
  receives only the resulting session bearer for verification and consent; it
  does not store that bearer or the account password.
- Anonymous, deleted, banned and unverified account identities cannot grant
  access. Current account status is checked for bearer use and token refresh.
- A stable authenticated profile tool returns the existing account UUID. It
  never creates a new identity from an email or token.

## Persistence and access

Private auth records use RLS and have no anonymous/authenticated grants.
Narrow public SECURITY INVOKER RPC wrappers are executable only by service_role;
they implement fixed record reads and bounded atomic revision changes. No new
schema is exposed to the public Data API. Tokens, client secrets, account
passwords and signed media links are excluded from logs and repository files.

No production story, project, asset, wallet, credit or purchase row is migrated.
The additive auth migration is tested before deployment. Local SQLite test
storage exercises the same CAS contract and process-restart behavior; hosted
runtime uses the cloud adapter and cannot silently fall back to local storage.

## Acceptance and evidence

Required checks include invalid/wrong-resource credentials; cross-user project
and asset access; registration/callback limits; missing/wrong PKCE; code replay;
concurrent code redemption; refresh rotation/reuse; request/browser/origin
mismatch; denied consent; scope escalation; revoked/banned/deleted account;
token-storage outage; restart persistence; private-table/RPC permissions; actual
SDK HTTP calls; and short-lived media retrieval with verified bytes.

Implementation/test evidence, deployed endpoint health, actual ChatGPT OAuth
linking, accessible media delivery, local operation and paid-provider execution
remain separate outcomes. A synthetic consent session or backend service key is
never recorded as a real ChatGPT connection.

## Sources

- https://developers.openai.com/plugins/build/auth
- https://developers.openai.com/plugins/build/mcp-server
- https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization
- https://supabase.com/docs/guides/auth/oauth-server/oauth-flows
- https://supabase.com/docs/guides/auth/oauth-server/token-security
- Installed official `mcp==2.3.0` auth provider, handlers, metadata and middleware
  inspected in the dedicated runtime before implementation.

## Implemented limits and verification, 2026-10-08

The implemented client methods are client_secret_post and public none.
Unsupported Basic registration is rejected, matching the published metadata.
Every callback response includes the exact issuer; malformed requests without
a safe callback return a local error.

Code and refresh reuse after valid client/PKCE checks revoke the grant.
Atomic consumption also checks stored expiration against database time after
record and capacity locks. Revocation can still update expired records.
Consumed credential tombstones are retained through absolute grant expiry.

The browser sign-in UI currently supports password plus TOTP. Verified factors
require AAL2 after the account server has validated the exact bearer.
SSO-only/passwordless-only/phone-MFA account linking needs its own supported UI
route; it is not claimed by this release.

Capacity is bounded at 200 clients/hour, 40 requests/client/10 minutes, 5,000
clients, 50,000 requests and 200,000 total records. New-record admission shares
one capacity lock after sorted record locks. There is no automated pruning.
Future retention must preserve refresh/code replay evidence through grant expiry.

The SQLite adapter shares input validation, revision checks, expiration and
capacity gates. PostgreSQL-specific RLS, privileges, JSONB validation and locking
have independent checks. Evidence:

- 173 Python contract tests passed, including actual SDK HTTP flows and a fresh
  process reading the same synthetic token/grant state.
- 9 isolated PostgreSQL checks passed using the exact migration.
- The live Supabase store received eight concurrent synthetic consumption
  requests: exactly one committed and exactly one successor pair exists.
  A fresh OS process read the same durable revisions.
- Live anon RPC use returned 401. Role checks show no schema/table/RPC access
  for anon/authenticated; service_role has the intended access.
- Synthetic store rows are retained as diagnostic evidence. They have no
  account/client binding and cannot authorize an MCP tool or provider operation.

The additive migration was applied at 2026-10-08T19:56Z. Its generated hosted
history version was reconciled to the already-created local migration identity
20261008193350 without rerunning DDL or changing the recorded SQL.
Only this migration-history row was reconciled; existing project/financial
records and all prior migrations were preserved.


## Hosted deployment and private plugin receipt, 2026-10-08

The separate Railway service `morpheus-chatgpt-mcp` now serves
https://morpheus-chatgpt-mcp-production.up.railway.app/mcp .
The existing web and worker services were not redeployed. The successful
deployment is `549ce2b8-9765-4615-935a-c9f24ea0d372`; the first attempted build
failed on the inherited Uvicorn pin. The isolated lock now uses Uvicorn 0.54.0
and its input explicitly lists MCP runtime dependencies. Both installed
dependency checks and a clean dependency resolution passed.

The public diagnostic verified liveness, protected-resource and issuer metadata,
unauthenticated MCP 401, allowed DCR, bad callback/resource rejection, protected
consent, missing-session/cross-origin rejection, state/issuer on denial and
invalid-code rejection. It passed again after restarting the service and
reusing the stored public client. These probes created no user grants.
Evidence: `.artifacts/chatgpt-public-proof-first.json`,
`.artifacts/chatgpt-public-proof-restarted.json` and the Railway restart receipt.

The private plugin source is `plugins/morpheus-wire`. Its five-file archive was
validated against the Agent Plugins 1.0 manifest/MCP schemas and its contents and
image were checked. Archive SHA-256:
`7522dbc048faa5ca82f7873699190b1f10c817973424c347661e7a53486a00aa`.

- Plugin ID: `plugins_6ac7f9e5a22c8191b02fcfd006a1f086`
- Release ID: `pluginrel_6ac7f9e696408191b56e1733b35ac0ad`
- Version: `0.1.0`, private user scope
- Link: https://chatgpt.com/plugins/plugins_6ac7f9e5a22c8191b02fcfd006a1f086

Saving the plugin does not prove installation, account consent or an
authenticated ChatGPT call. That real connection remains pending. No real
provider was invoked and no paid budget was authorized. The newly added modern
Supabase-key compatibility fix has focused storage-request tests; it requires
the next service artifact to reach the deployed runtime.
