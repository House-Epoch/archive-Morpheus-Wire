# Morpheus Wire ChatGPT v0.2 deployment

## Deployed boundary

The standalone cloud application is deployed from `House-Epoch/morpheuswire-chat-gpt-plugin` commit `a21a3ff69a634c7fe28872bfa18e78711d752b9e` on main. Railway project `morpheuse-wire`, production environment, service `chatgpt-plugin-cloud-service`, deployment `9b4a4b2a-c64f-46c7-9c6d-33e81b9d0afd` reached SUCCESS. Public origin: https://chatgpt-plugin-cloud-service-production.up.railway.app ; MCP resource: the same origin with `/mcp`.

The separate homepage connection change is commit `8ee6a8a7148a1a5a609375f16fb025df85d22024`. It adds five files/changes, 65 insertions and zero deletions: existing sign-in, downloads, recovery, terms, and branding code were preserved. Homepage deployment verification is recorded separately below when available. The Electron repository was a read-only reference and was not edited or deployed.

## Database

Supabase project `kvxxkubbdhexasypmvil` has migration `20261015082149_mwcp_workspace_oauth` applied successfully. It created 13 `mwcp_` tables, five SECURITY INVOKER functions, and the private `mwcp-media` bucket (50 MiB maximum per object). All 13 tables have RLS enabled, anonymous SELECT is denied, and ordinary authenticated direct writes are denied. The five functions are not executable by anon/authenticated roles. The privileged gateway validates the opaque token, live grant, exact resource audience, scopes, owner, expected revisions, and idempotency key. No new grant to `auth.users` was added. No test projects, connections, or tokens were inserted into production during acceptance.

Projects are owned by the Morpheus account, not by a connection/token. Revocation does not delete projects. Logical document content is stored in SQL with immutable versions; the canonical graph document drives rebuildable node/edge indexes. Media bytes are private Storage objects with reserved/finalized records and expiring signed capabilities.

## Verification

- Final local Node suite: 33 tests, 33 passed, zero failed/skipped. Exact migration tested with PostgreSQL semantics in PGlite, plus HTTP protocol and pure view-state tests.
- Both application builds passed. Railway's Linux build also verified all 323 reference-file SHA256 hashes.
- Live cloud HTTP acceptance: 23 of 23 checks passed at 2026-10-15T08:24:31.523Z, including database readiness, OAuth metadata, MCP initialize, all 18 tool descriptors, profile output schema, UI resource delivery, private-call rejection, invalid-token rejection, rejected unregistered callback, both allowed homepage CORS origins, homepage health/HTML, and unchanged branding asset hashes.
- Existing private plugin `plugins_6ac7f9e5a22c8191b02fcfd006a1f086` was upgraded in place to 0.2.0, release `pluginrel_6ad08deb7db8819191b7abd377a1eb24`. Its identity, author, icon, default prompts, USER scope and PRIVATE audience were retained. Its retired MCP endpoint was replaced with the deployed endpoint. Configuration and retained icon were read back after the update.

## What v0.2 implements

Authenticated create/open/list projects; canonical manifest projection; bounded reads and versioned writes of logical story documents; cid graph storage/query; private media reservation/finalization/gallery/preview/selection; exact authenticated reference-instruction retrieval; bundled MCP Apps React interface; PKCE code flow, explicit homepage consent, expiring tokens, refresh rotation/replay rejection and connection revocation. There are 17 private tools and one public status tool.

## What is not established

This is not full native Electron or Story Atom runtime parity. Native wave dispatch/acceptance, local CLI execution, provider generation, production jobs, imports/sync with local projects, and comprehensive editing/paging UI are not delivered in this release. Stored graph content is not proof of native Store acceptance or wave execution.

Live ChatGPT OAuth consent and inline/fullscreen rendering have not been exercised with a real user account. Production Storage upload/playback has not been tested with real private media. No user impersonation or production account tokens were created. New browser automation was stopped after the recorded permission denial; no browser workaround was used. Responsive source/build/state tests do not prove native iOS/Android ChatGPT acceptance.

The homepage install entry must not claim public installation while no published listing exists. `CHATGPT_INSTALL_URL` is intentionally unset; the connection page offers the honest developer setup path and publication-pending state. The existing updated private plugin is available to its owner. Public sharing/distribution requires a separate supported release flow.

## Existing account security advisories

The Supabase advisor reported no new ERROR-level finding. The new clients, requests, codes, and token tables intentionally have RLS enabled without user policies because they are gateway-only. Existing account-wide OTP expiry and leaked-password-protection WARN findings were left unchanged, rather than changing the homepage's identity settings without scope review. Remediation references:
- https://supabase.com/docs/guides/platform/going-into-prod#security
- https://supabase.com/docs/guides/auth/password-security#password-strength-and-leaked-password-protection

## Recovery

Do not delete project tables or the media bucket to roll back code. Railway retains prior deployments. The original bootstrap can be restored independently of the homepage. Revoke a connection to remove future MCP access without deleting durable user projects. Do not reapply the initial migration over an existing schema; use a new reviewed additive migration for future changes.

## Final homepage and combined production acceptance

Homepage deployment `1b9443aa-5ec4-4a9a-89f2-ce56b3080303` reached SUCCESS from commit `8ee6a8a7148a1a5a609375f16fb025df85d22024`. Combined live HTTP acceptance at `2026-10-15T08:27:27.986Z` passed **25 of 25 checks**, including the added ChatGPT connection configuration on both `morpheuswire.io` and `app.morpheuswire.io`. Both health endpoints report installer availability. The three branding asset hashes still match the pre-change baseline. See `evidence/production-acceptance.json` for every check and explicit limitations.

The original reference checkout still has HEAD `cb9dec548d3a5b1b8a0c42ae9e2eae26a03913e6` and a clean working tree. No Electron changes were made. The private plugin's configuration and retained icon were verified by readback after upgrading to 0.2.0.

The deployed service/UI-resource/API verification is complete for this bounded release. The actual user's ChatGPT OAuth consent, host visual rendering, production media playback, native mobile support, and full native Story Atom runtime conversion remain outside the verified result. The next acceptance step is opening the updated private plugin, completing real Morpheus sign-in/consent, and creating a first project. Package update and HTTP readiness are not substitutes for that user-authorized test.