# Implementation report: Luna review patch

Date: 2026-10-15. Candidate: v0.2, local and uncommitted. This bounded pass addresses Luna's seven review items. It does not establish live ChatGPT, OAuth, mobile or browser acceptance.

## Final verification

- Plugin npm run build: passed; independently verified all 323 reference SHA256/byte counts.
- Plugin npm test: **30 tests passed, 0 failed, 0 skipped**. Its pretest also runs the plugin build.
- Homepage npm run build: passed, including TypeScript and Vite.
- Git filtering: all 323 snapshot files match raw Git blob hashes through git hash-object --path/filters with core.autocrlf=true forced. Index bytes remain unchanged; no staging, object writes, commit or push.
- git diff --check: passed in both checkouts.
- No native browser, headless browser, Playwright-browser or browser-connector requests were made in this review pass. No UI test was retried and no browser workaround was used.

Evidence: evidence/luna-review-plugin-build.log, evidence/luna-review-plugin-tests.log, evidence/luna-review-homepage-build.log, evidence/20261015_luna-review_verify-summary.md. Earlier logs remain historical evidence and have lower test counts.

## Review corrections completed

### 1. Exact grant audience

mwcp_connections.resource is the authoritative grant audience, copied from the validated authorization request. Codes refer to that grant; the redundant code resource column was removed. Request resource exists only while authorization is pending.

The server computes one canonical issuer/resource pair, shares it with OAuth discovery/routes, and explicitly passes its canonical resource to every owner/gateway verification, including profile and workflow reads. SQL has no default resource, wildcard, or null audience acceptance. Production repository methods also have no resource fallback.

Refresh compares its resource against the stored grant before consuming the token. Tests deny a valid token at a wrong or missing resource, reject wrong-resource refresh without consuming it, and exercise a fresh server plus fresh production repository on the same local DB: right resource succeeds, another issuer/resource rejects that same valid token.

### 2. Wire descriptors, challenges and stable profile

src/tool-catalog.js owns the registered definitions and Zod schemas. Registration and wire descriptors derive from that source. Because installed SDK 1.32.1 drops top-level securitySchemes in registerTool, the documented low-level ListToolsRequestSchema handler emits the catalog after registration. No _registeredTools or other private SDK registry is used.

Actual HTTP tools/list tests assert top-level oauth2/noauth schemes and matching compatibility _meta.securitySchemes. Public service_status retains its JSON status/authenticated/capabilities/note shape. All emitted WWW-Authenticate and mcp/www_authenticate challenges include error and error_description.

Authenticated get_profile takes no arguments and returns only {id:<Supabase owner UUID>}. It publishes outputSchema and _meta["openai/profile"]=true. No display name/email is invented. Tests reject a user_id argument and verify stable identity through refresh, revocation/reconnection, and a fresh service/repository instance.

### 3. OAuth interoperability and homepage access

DCR strips unsupported metadata, including scope/client_uri/logo_uri, instead of rejecting harmless standard keys or fetching their URLs. Supported grant types, response types, token auth method and exact callback allowlist are still validated. Implicit/password/client-credentials/plain-PKCE flows remain unavailable.

Optional refresh scope must equal the granted scope set; ordering is irrelevant, duplicates, narrowing and escalation return invalid_scope without consuming the refresh token. Omitted scope retains the grant.

HOMEPAGE_ALLOWED_ORIGINS_JSON adds explicit HTTPS browser origins. .env.example includes https://morpheuswire.io and https://app.morpheuswire.io. HOMEPAGE_ORIGIN remains the single canonical authorization redirect origin; alternate allowed browser origins never change it.

Configured current beta terms apply only when granting consent. Confirmed identity is still required, but listing/revoking existing connections and denying consent do not require accepting new terms. The additive homepage route now runs before the existing terms gate for those operations; a grant-only terms link preserves the pending request hash while using the unchanged terms screen.

The new real-DB HTTP coverage exposed a PL/pgSQL alias collision in connection listing; that cause was fixed. Tests exercise both allowed origins, rejected foreign Origin, deny without terms, blocked grant without terms, grant after fixture acceptance, and revoke without new terms.

### 4. Conversation-driven presentation

Authorized document/graph/media responses include minimal project context and tool intent in _meta.view. list_media additionally returns project/session context; refresh_media_preview returns project_id. Internal _view SQL context is stripped from model-facing data. Signed capabilities remain exclusively in visual metadata.

src/view-state.js provides pure presentation helpers used by the React widget and Node tests. Incoming host media results open the correct project and Media tab, rather than a blank library. Incoming document/graph results choose the appropriate tab. Existing selected media and signed previews restore without selection writes. Preview refresh performs a read only.

Async calls carry project/navigation tickets; results issued before switching project (including switching away and back) are ignored. Session changes invalidate old results, and stale selection revisions do not replace newer selections. Explicit host preview intent remains visible while read-only hydration retrieves persisted selection.

Fullscreen state changes only when the host returns a granted display mode. Failure displays feedback and keeps the prior mode. No browser execution is claimed: these corrections have pure Node state tests, server/metadata integration tests and build verification only.

### 5. Optimistic media selection

mwcp_selections.revision is persisted. list_media returns selection_revision (0 if absent). select_media requires expected_selection_revision (0=create), checks under the project lock, increments atomically, and returns the new revision. The model tool schema requires this field; widget writes use the returned/current selection revision.

User/action/full-payload receipts remain atomic with selection changes. Tests prove stale rejection, no revision change on failure, increment, original-key replay, and replay of an old receipt without reverting the current stored selection. Unrelated document and media contracts remain intact apart from requested additive context/revision fields.

### 6. Git snapshot integrity and provenance

.gitattributes disables text normalization, external filters, ident and working-tree encoding for reference/electron/**. scripts/verify-reference-git.mjs checks all 323 files against raw working bytes using Git's actual path filters with forced Windows autocrlf and asserts index bytes do not change. It never uses hash-object -w or staging commands. Build independently checks original SHA256/byte counts.

Original provenance remains cb9dec548d3a5b1b8a0c42ae9e2eae26a03913e6 in the unchanged reference/manifest.json. Equivalent current reference commit is 49b5ca9d144d03674e7d73a6c379886c85d8e656, based on Luna's supplied per-copied-path comparison showing no differences. Luna also reports the two previously named source branches are no longer remote heads. This pass did not query remote heads or inspect/edit original Electron. See docs/reference-provenance.md.

### 7. Production privilege boundary and SQL behavior

The fixture explicitly denies service_role SELECT and UPDATE on auth.users and allows SELECT on storage.objects. Assertions execute both forbidden operations, the allowed Storage read, and a successful create under service_role. HTTP domain operations now use the production repository over a local Postgres RPC adapter, executing RPCs as service_role.

No auth.users privilege is granted by the migration. The owner mutation mutex remains advisory and now uses the mwcp:mutation namespace in its hash. Derived graph edges use an incrementing local ordinal, eliminating per-edge count(*) insertion scans.

Raw SQL exception text is not exposed. Public responses use a finite allowlist of static domain error categories; arbitrary SQL detail, constraints, suffix payloads and secret-like test strings redact to a generic message. Original causes remain available internally, while logs retain safe request/category/SQLSTATE fields rather than bodies or raw errors.

## Existing implemented vertical slice

The candidate retains private project library/create/open, canonical manifest/project.json projection, logical documents with immutable history/revisions, canonical cid graphs with derived queries, private media reserve/finalize/list/selection/short-lived preview URLs, exact authenticated workflow source retrieval, stateless JSON MCP Apps transport, bundled React UI, discovery/health/readiness, DCR/PKCE/code/refresh/revocation, and additive existing-homepage sign-in/consent integration.

There are now 17 authenticated tools plus public service_status. Native Story Atom execution, local CLI/model execution, external generation and wave orchestration are not implemented or advertised. Manifest/onboarding settings remain immutable after create; UI comprehensive paging/editing remains outside this bounded correction pass.

## Migration and configuration handoff

The single file remains migrations/mwcp_workspace_oauth.sql. Luna should review/register/apply it through the authorized Supabase connector after review. It has not been applied to production. New public objects are mwcp-namespaced and RLS-enabled; function access is service-only and SECURITY INVOKER. The migration remains additive: no existing table/policy is altered, no auth.users grants, no extensions, and no beta/recovery writes. Its new bucket-scoped restrictive Storage policy leaves other buckets' predicates unchanged.

The migration is intentionally not an upgrade for an already-applied earlier candidate: it is the one reviewed initial migration requested for this un-deployed release. Preflight new-name/bucket collisions before registration.

Configure the existing Supabase Railway references and one canonical PLUGIN_ORIGIN/MCP resource, HOMEPAGE_ORIGIN, explicit HOMEPAGE_ALLOWED_ORIGINS_JSON and matching TERMS_VERSION as needed. No secret values were read or written. See .env.example and README. Keep build-data private; only dist is static.

## Homepage scope and Git state

Existing homepage files remain additive relative to the original checkout:
- server.mjs: +2/-0
- src/App.tsx: +9/-0
- src/config.ts: +1/-0

New homepage files: chatgpt-config.mjs and src/ChatGPTConnect.tsx. The existing sign-in, password, recovery, downloads, terms content, branding and unrelated code were preserved; no second password form was added. The lockfile was unchanged.

All task changes remain uncommitted/local. Initial package/reference work was preserved. No branch/worktree was removed, no stage/commit/push/deploy/cloud admin/email/global install/paid provider action occurred.

## Verification limitations retained

The previous pass recorded absent bundled Playwright Chromium and declined native Browser localhost permission. That UI gap remains explicit. There are no desktop/mobile screenshots or new browser execution results, and no browser requests after the denial in this pass.

PGlite runs the exact migration and PostgreSQL semantics locally. Test-only auth/Storage fixtures do not establish live Supabase Auth, Storage upload/playback, distributed production Postgres concurrency or deployed privileges. External identity and Storage URL signing fixtures are labeled; no fake provider success is represented as live functionality.

Actual ChatGPT OAuth/inline/fullscreen behavior, public/mobile installation, real Storage playback, deployed DB readiness and live UI acceptance remain unverified. Luna's final review, migration/configuration/deployment and separately authorized live acceptance remain required. This report makes no live ChatGPT/OAuth/mobile success claim.

## Commands and evidence

The shell helper again failed before process creation. Allowed local CLI commands ran through the existing Node tool with child_process, in the two checkouts only:
- npm run build (plugin)
- npm test (30/30, includes the Git filter/index test and reference build)
- npm run build (homepage)
- git diff --check (both)
- git diff --numstat (homepage)
- git hash-object --path=... --stdin with per-command core.autocrlf=true (all snapshot paths, no -w)
- git status/diff inspection

No browser test command was run this pass. Evidence stays in the plugin checkout under the workspace-only restriction.

## Final independent acceptance check

Luna reproduced a null-project dereference on the first incoming library result, fixed its guard, and added three regression tests. The final Node suite passes 33 tests with zero failures/skips. The homepage build passes again. Package and lockfile versions agree at 0.2.0. These checks did not run a browser or impersonate a production account. Production deployment and real account consent are separate checkpoints.
