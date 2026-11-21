# Project metadata commands and staged writer cutover

Status: implemented in the shared service, cloud repository, website adapter,
browser recovery client, and gated hosted MCP adapter. Deployment and activation
are separate steps. The rollout receipt in `ChatGPT First Migration.md` records
which steps have actually completed. No startup path applies these migrations.

## Authority and schema

This slice changes only a project's display name. `user_projects.id` and its
current `owner_user_id` remain the canonical project and ownership identities.
`user_projects.name` is canonical display metadata;
`morpheuswire_projects.name` is a compatibility projection. The original name in
creation requests, manifests, onboarding and Story Atom source remains source
input. Renaming a directory card does not rewrite that source or move storage.

`user_projects.metadata_revision` is a nonnegative, JSON-safe bigint. Zero is
the migration or creation baseline. Each accepted rename increments it once,
including a deliberately submitted same-name command. Progress, assets,
approvals, execution, and financial bookkeeping do not advance it. It is not a
general project revision or a Story Atom authoring revision.

The additive schema stores accepted receipts in
`morpheuswire_project_metadata_commands`. Its schema version is 1, its primary
key is `(owner_user_id, command_id)`, and `(project_id, applied_metadata_revision)`
is unique. It deliberately has no cascading project foreign key. Runtime roles
cannot update, delete, truncate, or directly insert receipts; service role has
SELECT and the bounded transaction RPC. The owning database role retains its
administrative authority. No account or financial record is mirrored here.

The canonical row must agree with its latest retained metadata receipt before
another command or replay is accepted. A deleted and recreated row cannot reset
an existing receipt history to revision zero. An absent or wrong-owner mirror
requires reconciliation. Historical canonical/mirror name differences do not
justify a bulk rewrite; preserve the preflight evidence and reconcile through
reviewed commands.

## Command and immutable receipt

`core.project_commands.ProjectCommandService` is the shared domain entry point.
Surface adapters supply a verified principal; caller arguments cannot select an
owner, credential, SQL expression, local file, or provider route.

The request is `project_id`, `command_id`, `expected_metadata_revision`, and
`name`. `command_id` is a canonical UUID generated once for the exact proposal.
The client must supply an observed metadata revision; booleans, floats, strings,
negative values and unsafe integers are rejected. A writable base must be less
than 9,007,199,254,740,991. Names contain 1–256 Unicode code points after trimming
only ASCII spaces, with ASCII controls, DEL and invalid Unicode rejected.
Unicode normalization is not performed.

The digest is SHA-256 over six UTF-8 fields joined by U+001F:

1. `morpheus.project.rename/v1`
2. Canonical authenticated owner UUID
3. Command UUID
4. Existing project ID
5. Decimal expected metadata revision
6. Normalized proposed name

Every field excludes the separator. Python and PostgreSQL use the same bytes.
The immutable receipt contains its schema version, command/project identities,
command type, digest, expected and applied metadata revisions, accepted name,
and server commit timestamp. The database also retains the previous canonical
name. A result returns this original receipt separately from the current
metadata row and states whether that row still matches the receipt. An old
receipt must never be installed over a later accepted name.

The RPC authorizes the current project owner inside the write transaction.
Identical replay returns the original receipt; changed inputs under the same
owner/UUID fail as an identity conflict. A stale base under a new UUID returns
a revision conflict. The service verifies returned fields, identities, digest,
revisions and timestamps before exposing success.

## Transaction, writer guards and interrupted requests

The transaction locks the owner/command identity, then the canonical project,
then its compatibility row. Project locks use `FOR NO KEY UPDATE`, allowing
ordinary foreign-key key-share holders to proceed. Receipt insertion, canonical
name/revision change and compatibility name change commit together. A failure
at any point rolls them all back.

The canonical trigger requires the command's definer role, transaction marker,
one revision increment and a visible matching receipt. A caller-set marker
alone does not grant authority. The mirror trigger preserves its locked old
name during ordinary stale updates/upserts and never takes a reverse canonical
row lock. Other columns retain their existing update semantics. New compatible
mirror rows receive the canonical name when a canonical project exists.

The RPC refuses mutations and replays with
`project_metadata_contract_unavailable` until both exact triggers are attached,
enabled and configured for unconditional INSERT/UPDATE row checks. Merely
creating similarly named or partially active triggers is insufficient.

`persistence.project_commands` uses fixed RPC/read endpoints, explicit backend
credentials, isolated request authentication, no redirects, bounded identity
encoded responses and strict JSON decoding. It does not retry a POST or fall
back to direct PATCH. A lost acknowledgement, timeout or unverifiable success
preserves the valid command ID and an unknown-outcome indication. Receipt
inspection authorizes current ownership before and after the read. An error is
never interpreted as an absent receipt. A confirmed absence is a point-in-time
observation; another in-flight request may still commit, so retries keep the
same UUID and exact inputs.

## Website and browser recovery

`PATCH /bridge/projects/{id}` is a native authenticated website adapter over the
same command service. It requires `{command_id, expected_metadata_revision,
name}` in a bounded JSON body. An old name-only request receives HTTP 428 and
must refresh/review. There is no local-development authentication bypass or
filesystem/runtime fallback for this command.

`GET /bridge/projects/{id}/commands/{command_id}` returns the authorized immutable
receipt or confirmed absence. A single-project metadata lookup requests fresh
canonical rows. Directory and workspace display-name merges keep the greatest
verified metadata revision for the same project and operating location; a
cached source manifest cannot undo it.

The browser saves an immutable proposal before its first HTTP request and keeps
pending delivery state separately. Records are partitioned by account, project
and UUID; separate tabs cannot overwrite another UUID's evidence. Enter/blur
coalesce an in-flight submission. Account and local-surface guards run before
and after awaited calls. Browser account IDs partition local recovery data and
are not sent as authentication evidence.

Check resolves the same receipt. Retry resends the saved request unchanged.
Review of a confirmed refusal obtains current metadata and preserves the old
proposal before removing it from the pending queue. A subsequent explicit
submission gets a new UUID and retains `supersedes_command_id` in browser intent
evidence. That linkage is synchronization evidence, not a new server lifecycle
or a mutation of the original request. Confirmed proposals also remain in the
browser's immutable intent records after queue cleanup. No automatic pruning is
performed. Damaged immutable evidence or unavailable storage blocks replacement
or submission. Clearing browser site data can still remove browser-only
rejected proposals; a portable local outbox/export remains separate work.

This is cloud-operation recovery in the website and Electron's cloud mode.
Downloaded local project cards still refuse cloud rename controls. It does not
claim that the local SQLite outbox or offline acceptance has been implemented.

## ChatGPT permission and exposure

`MORPHEUSWIRE_MCP_METADATA_WRITES_ENABLED` defaults to `false`. Only explicit
`true` or `false` is accepted. When enabled, the official SDK registers
`morpheus_rename_project` and `morpheus_get_project_command`; both use the shared
service. The former requires `morpheus:read` plus explicit `morpheus:write`
consent; receipt inspection requires read. Transport discovery continues to
require read so existing read connections remain usable. Insufficient write
scope produces tool security metadata and `mcp/www_authenticate` guidance.

For this release, write consent covers project display-name commands only.
Story authoring, approval, operation execution and spending require separately
reviewed permissions and consent; they must not inherit this existing grant
merely because a later tool is added. The consent page states the actual current
capability. Account and project authorization still run on each call.

New dynamic client registrations without a requested scope receive the currently
enabled client capabilities. This is not a user grant: authorization requests
without scope remain read-only. Explicit write authorization is required, and
refresh cannot widen a grant. Existing client registrations and grants are not
rewritten on activation. Disabling writes hides the tools and rejects new write
consent while preserving existing grants for read, refresh and revocation.
Actual ChatGPT handling of a previously read-only registered client must be
proved separately; it may require a supported fresh registration/relink.

## Staged rollout and rollback

1. Capture canonical/mirror identities, row hashes, name mismatches, financial
   preservation hashes and current guard/policy definitions. Retain them locally.
2. Apply only `20261008210000_project_metadata_commands.sql`. This is additive
   schema and functions; no writer guard is activated and the rename RPC fails
   closed. Preserve migration-history identity so later tooling cannot reapply it.
3. Deploy compatible website, browser and worker writers from the reviewed
   checkout. Creation replay returns the confirmed existing project before new
   balance/scaffold/storage actions, and generic writers cannot rename from old
   manifests. The website command route returns bounded unavailability during
   this deliberate transition. Refresh loaded browser clients; old name-only
   requests receive 428 rather than bypassing the contract.
4. Verify deployed versions, authorization and absence of old incompatible
   writers, then apply only `20261008210100_project_metadata_commands_activation.sql`.
   Both guards become visible in one commit. Recheck actual bindings and roles,
   existing record hashes and unrelated approval/financial behavior.
5. Enable the MCP capability and update the existing private plugin release.
   Verify discovery, read compatibility, explicit write consent and actual linked
   ChatGPT calls. Deployment and an operator-authenticated probe are not this proof.

Rollback before acceptance can keep the additive records and disable exposure.
After any command is accepted, retain the receipts, revisions and guards. Deploy
a compatible read-only service or disable the MCP flag; do not restore unfenced
legacy name writers, reset revisions, drop the journal, or rewrite history.

## Verification boundaries

The Python domain/repository and website suites exercise real shared services
with bounded mock upstreams. Actual SDK HTTP tests cover scopes, explicit
consent, refresh, revocation, tool discovery, strict inputs and error delivery.
They do not claim a production database or real ChatGPT account link.

The PostgreSQL migration suite exercises real roles, RLS, malformed guard
bindings, rollback, canonical/mirror writes, Unicode hashes and disk reopen.
The independent-session PostgreSQL fixture proves actual lock contention,
one-winner CAS, duplicate replay, stale mirror upserts, rollback/retry and
foreign-key lock compatibility. Its restart proof compares every fixture row
and six receipts before and after stopping/starting PostgreSQL, then replays a
saved command without changing current rows. The owned server is stopped and
its database/evidence retained.

The focused approval coexistence suite loads the real existing guards, including
captured production function bodies, and the actual checkpoint command function.
It proves metadata preservation alongside approve/revoke and direct-write
rejection. Its supporting publications/jobs/assets are synthetic; it is not the
full producer, terminal, typed-publication, financial or execution chain. No
provider generation or purchase is part of any metadata test.
