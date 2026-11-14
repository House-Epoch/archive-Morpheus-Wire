---
permalink: luna-portal/repos/morpheus-media/docs/contracts/readme
title: README
type: note
---

# Morpheus Wire Cloud contracts

Status: **v1 (approved for PR A)** (MCP lane). Shared data contracts land here first; the SDK lane and any other client build against
these files, never against the SQL or the code behind them.

| Contract | File | Consumers |
| :--- | :--- | :--- |
| Scoped node identity, versions, revision rejection | [node-identity.md](node-identity.md) | host agent, SDK, worker |
| Vault skeleton (kinds, atom class, level passes) | [vault-skeleton.md](vault-skeleton.md) | host agent, SDK, worker |
| Media assets and node associations | [media-associations.md](media-associations.md) | host agent, SDK (Media, Project thumbnails, Video) |
| Stage envelope and dependency errors | [stage-envelope.md](stage-envelope.md) | host agent, SDK (stage chip) |
| `get_chr_window_graph` | [chr-window.md](chr-window.md) | SDK Project tab, host agent |
| Selection context (SDK → host) | [selection-context.md](selection-context.md) | SDK, host agent |
| Job receipt, budgets, job ledger (PR B) | [job-receipt.md](job-receipt.md) | host agent, SDK (Media status badges), worker |
| What the host model reads (`structuredContent`) | [llm-digest.md](llm-digest.md) | host agent |

## Conventions

- **Kinds.** Every top-level payload carries `kind` (`morpheus.<name>/v<major>`). A field may be added within a major
  version; removing or retyping one needs a new major.
- **Where payloads travel.** On inline-app hosts the full payload goes in `_meta['mw/payload']` (the inspector) and the
  model reads a compact digest in `structuredContent` (llm-digest.md). Signed URLs never go in `structuredContent`;
  they travel only in `_meta['mw/previews']` (5-minute capabilities), so the model never sees them.
- **Headless durability.** Every field in these contracts is reconstructible from Supabase alone; none depends on the SDK
  being open.
- **Identifiers.** `project_id`, `asset_id`, `job_id`, `node_id`, `revision_id`, `association_id` are UUIDs. `cid` matches
  `^[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}$`. `scope` is defined in node-identity.md.
- **Idempotency.** Every mutation takes `idempotency_key` (8–100 chars). The same key with the same arguments returns the
  first result; the same key with different arguments fails with `IDEMPOTENCY_CONFLICT`.

## Error envelope

Domain errors are returned as a tool result with `isError: true` and this `structuredContent` (every surface; the
chat surfaces also put `code: message` in the text). Codes are stable
UPPER_SNAKE strings; `message` is for people and may change.

```json
{
  "kind": "morpheus.error/v1",
  "code": "REVISION_CONFLICT",
  "message": "chr_0007 (shared) is at version 4; you sent expected_version 3. Re-read it and retry.",
  "retryable": true,
  "details": { }
}
```

| Code | Meaning | `details` | Defined in |
| :--- | :--- | :--- | :--- |
| `REVISION_CONFLICT` | `expected_version` is behind the stored version | `cid`, `scope`, `expected_version`, `current_version`, `current_revision_id` | node-identity.md |
| `TYPE_IMMUTABLE` | A write tried to change `type` on an existing identity | `cid`, `scope`, `stored_type`, `requested_type` | node-identity.md |
| `FIELD_LOCKED` | A write would change a field a person locked | `cid`, `scope`, `fields` | node-identity.md |
| `NODE_NOT_FOUND` | No node at `(project_id, cid, scope)` | `cid`, `scope` | node-identity.md |
| `AMBIGUOUS_SCOPE` | `scope: "*"` matched the cid in more than one scope | `cid`, `scopes` | node-identity.md |
| `STAGE_DEPENDENCY_MISSING` | A downstream tool ran before its upstream stage completed | stage envelope fields | stage-envelope.md |
| `BUDGET_EXCEEDED_CONFIRMATION_REQUIRED` | The job would exceed the pre-authorized budget | budget fields | job-receipt.md |
| `COST_CONFIRMATION_REQUIRED` | No estimate exists and auto-approve cannot cover it | budget fields | job-receipt.md |
| `PROVIDER_NOT_CONNECTED` | The account has no live connection to the provider | `provider`, `connect_at` | job-receipt.md |
| `PROVIDER_BALANCE_INSUFFICIENT` | The provider plan balance is below the estimate | `provider`, `estimate`, `balance` | job-receipt.md |
| `IDEMPOTENCY_CONFLICT` | Key reused with different arguments | `idempotency_key` | this file |