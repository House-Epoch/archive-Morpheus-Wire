# Connection contract v1

The executable contract is service/sdk/contract.mjs. Story Atom owns every user,
project, source and graph. Morpheus Wire owns media execution. The SDK endpoint
is a thin transport; it never runs a second ingest worker or graph database.

The existing Test Touch 1 endpoint and its OAuth issuer remain stable. The SDK
forwards MCP requests to /internal/sdk/mcp with SERVICE_TOKEN and the person's
unchanged bearer in X-StoryAtom-Authorization. Story Atom verifies both.
Existing SDK OAuth tokens must match SDK_RESOURCE exactly and map to an existing
Story Atom user. Native Story Atom tokens use the shared-token verifier.
No caller-supplied user ID authorizes a call.

The tool catalog contains canonical story_atom_* tools and explicit read
compatibility aliases. Retired graph/document/agent writes fail closed; they
never fall through to mwcp_gateway. Refresh cached tool discovery to access
the canonical forms. Preserve OAuth routes during migration so existing clients
can continue refreshing their tokens.

get_connection_status (also verify_workspace for cached clients) checks actual
authentication, project ownership, database access and Morpheus internal health.
It persists a receipt in sa_connection_checks with its contract version,
deployed Git SHA, timestamp and per-check results. The same tool reads receipts
by verification_id after checking both user and project ownership.
No credentials, prompts or source text are saved in a receipt.

Connected does not mean production workflow complete. Graph workflow, media
generation, delivery and widget display remain untested until explicitly
exercised. A health response must never turn those into passing checks.

The served ui:// resource is a content-hashed bundle of the existing Graph
Navigator. Graph data travels in widget-only _meta. The host supplies project
data; no shared project default or global selection exists.
