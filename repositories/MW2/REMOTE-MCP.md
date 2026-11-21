# Remote MCP implementation and evidence

Implemented protocol baseline: MCP 2025-11-25, stateless Streamable HTTP with JSON responses. The single endpoint is `/mcp`; authenticated GET returns 405 because this implementation does not offer an unsolicited SSE stream. Tokens are checked on every request. There is no token passthrough from Supabase or a provider.

Set `PUBLIC_APP_URL` to the exact canonical HTTPS origin, without a path. Loopback HTTP origins are accepted for local development only. Missing/invalid configuration disables issuance and access. Request Host and forwarding headers never choose the OAuth issuer or token audience.

The server exposes protected-resource metadata, authorization-server metadata, public-client dynamic registration, authorization-code exchange with mandatory S256 PKCE, and token revocation. Codes and tokens are random opaque secrets; only SHA-256 digests are stored. Codes expire after five minutes and can be redeemed once. Successful code replay revokes its grant. Tokens and grants expire one hour after explicit approval; no refresh-token flow or silent authorization is implemented.

An external client opens the authorization screen at `/#/connections/authorize/<request-id>`. The signed-in owner selects operation scopes and specific active projects. Future projects are never added implicitly. Client-supplied names are identified as such. The UI lists grants, scope, project coverage, access events and revocation. Approval codes never enter generic operation snapshots, stored results or audit text. Native/server clients are supported; cross-origin browser clients are restricted by the same-origin Origin policy.

Available tools read account/profile, explicitly selected projects, Bible, sources or wallet; bounded writes append source text or create a production record. Writes invoke the same `createSourceCommand` / `createProductionCommand` and transactional mutation service as the internal API. They require project revision and idempotency key. The transaction rechecks grant validity before both execution and reuse of a prior result. No tool can dispatch paid work, grant or spend credits, delete content, change account settings, access administration or expand its own grant.

Migration: `supabase/migrations/20260919193409_scoped_remote_mcp_oauth.sql` follows the account governance migration. It is additive and seeds no application data or grants. OAuth tables are private with no Data API access; owner-readable grant/access tables use account RLS.

Evidence: `apps/api/src/mcp.test.ts` has 11 passing tests using embedded PostgreSQL and a marked test identity adapter. Cases cover discovery, bad Origin/token rejection, exact redirects, S256, resource binding, tool discovery, scoped project denial, shared mutations/revisions/idempotency/audit, revocation, code replay, token-table permissions, suspension, and authorization before idempotent results. API and web TypeScript checks pass. These are isolated integration tests, **not** Supabase login, native-browser authorization or actual external-client interoperability evidence. No live grant or token was created during those tests.

Before production acceptance: exercise an actual target client's registration/discovery/approval/token/tool/revoke flow through the deployed HTTPS origin; verify operational rate limits/proxy behavior and secure client token storage; run the security review and retain request/grant identifiers. Do not report a specific consumer client as supported until that client passes.

Primary specifications reviewed on 2026-09-19:

- [MCP authorization](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization)
- [MCP HTTP transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
- [MCP tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)
