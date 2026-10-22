# Local MCP contracts v1

Status: v1 schemas plus minimal executable enforcement in `contracts/local_mcp_runtime.py`; these files do not imply that a local MCP server or app integration exists.

This package defines local request contracts for graph import, user approval, asynchronous media jobs and PREGRAPH run manifests. JSON Schema Draft 2020-12 is used. R0 owns the initial contract; implementation owners and release policy remain to be assigned. Incompatible field or meaning changes require a new contract major version. Additive optional fields may ship within v1 only when old readers safely ignore them.

The contracts reflect source behavior observed in the frozen Story Atom and Morpheus MCP repositories and the local Electron file-first project convention. They intentionally require local project identity, revision checks, idempotency and provenance. They do not define Supabase/RPC behavior or a cloud service.

## Executed R0 decisions

- Canonical project graph state is `graph/project_graph.json`, atomically replaced after fsync. The graph index in SQLite is derived and rebuilt from that file at store open; this handles a crash after the file commit but before index refresh. Writer-lease claims are a separate SQLite authority acquired under an immediate transaction, serializing stores/processes. Approval-use IDs are committed to SQLite under a unique key before a paid provider call could be considered.
- Transport policy is loopback-only (`127.0.0.1`, `::1`, `localhost`) plus a per-session bearer-equivalent token check. `authorize_local` uses constant-time token comparison; an ephemeral real HTTP test server binds `127.0.0.1`, uses a generated random test token, and exercises success plus missing/wrong token and invalid Host rejection. There is not yet a production listener or Electron integration.
- Project relative paths resolve under the selected root. Traversal and symlink escapes are rejected by resolved-path containment.
- This contract package makes no outbound calls. Offline graph/approval operations remain local. Higgsfield is the only intended external media exception; this R0 runtime does not dispatch it. A SQLite `MediaJobLedger` persists queued jobs and transitions and exposes remote-ID reconciliation candidates across restart; tests exercise offline dispatch rejection and a labelled fixture receipt. A media success requires remote job identity and a downloaded artifact record with SHA-256; terminal states cannot be reopened. No automatic expired-lease recovery or remote Higgsfield lifecycle is implemented.
- Fixture values in `tests/test_local_mcp_contract_runtime.py` are tests only and are not provider or app workflow evidence.

## Files

- `schemas/graph-import.json`: revision-checked single-writer graph batch request.
- `schemas/approval.json`: immutable, user-issued approval bound to one operation and exact input digest.
- `schemas/media-job.json`: durable local record for a remote Higgsfield job and reconciliation state.
- `schemas/pregraph-run.json`: run and per-timepoint attempt/result manifest.

## Common rules

- Project identifiers and relative paths are local to the selected project root.
- Hashes use lowercase SHA-256 hex. Timestamps use RFC 3339 UTC.
- The runtime harness validates each contract against its Draft 2020-12 schema before semantic checks. It enforces revision/idempotency, coordinator lease/source/project binding, durable one-time approval, media transitions and actual artifact bytes, PREGRAPH cross references plus a store-verified coordinator import receipt, root containment, loopback/auth checks and file-first recovery. A successful graph import releases its writer lease; owner-checked explicit release is also exercised. Expired-lease reclamation remains open. This is not a deployed local MCP service: production HTTP framing, bearer-token lifecycle and Electron integration remain open.
- A PREGRAPH run may be `satisfied` only when every declared timepoint is `succeeded` with an output hash, each successful attempt has a result hash and finish time, and the coordinator import committed the resulting graph revision. Runtime must verify each successful attempt belongs to its timepoint; JSON Schema cannot compare those cross-array references.
- Provider/model identifiers are explicit. `PLAN.md` last-selected/random-connected Stage 2 policy is retained. Catalog/status evidence is recorded per provider, with unknown access/capabilities explicit; catalog presence alone does not establish authenticated model availability or dispatch eligibility.
- No credential value belongs in a request, receipt, project file, log or schema.
- R0 acceptance and source references are in `../../../docs/local-rebuild/r0/`.
