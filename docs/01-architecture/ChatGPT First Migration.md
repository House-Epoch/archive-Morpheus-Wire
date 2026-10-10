# ChatGPT-first migration: evidence and slice plan

Status: owner-scoped recall and hosted OAuth service deployed; private plugin saved; real ChatGPT account linking pending, 2026-10-08. Local identity/surface isolation is committed; project metadata commands are implemented with staged deployment pending. The current desktop milestone is local-first: Electron opens the local studio without website authentication, with a SQLite root catalog and Story Atom's per-project SQLite source; the website gate stays unchanged. No cloud sync is in scope. This milestone precedes hosted linkage and shared writes. This does not authorize a destructive migration. Earlier receipts below remain historical evidence; the latest receipt at the end records the newer state.

## Verified starting point

Existing checkout on main: `e1985bdaa48888261c27d1bdfb4c44a6b592d3c0`. Story Atom: `89f52811dff37d560bad94a7051afd33f0e401b0`. At the earlier audit entry, the sole untracked source was `Cloud and Local Record Contract.md`; the later direct-takeover checkpoint contained 25 uncommitted files. Work uses this checkout only.

Recovery evidence is in `.artifacts/chatgpt-provenance-20261008T161454Z/manifest.json`: 37 registrations, eight unavailable paths, dirty-file SHA-256 hashes, verified recovery copies, staged/unstaged binary patches, and initialized submodule inventories. The older `Documents/Codex/mw-probe` capture encountered a Windows path error. Ignored files are not enumerated; secret files are not copied; capture is not atomic across active writers. No original checkout was modified or pruned. Do not treat this as complete recovery of the unavailable/probe paths.

## Integration inventory and disposition

| Work | Observed state relative to main | Disposition |
| --- | --- | --- |
| Sequential Director, `1eb0bc8a` | 25 unique commits, 245 behind; 73 dirty entries and two submodule entries | Preserve. Review individual source/test units before any integration. Not a bulk-merge candidate. |
| Remote operator, `487fbfe7` | One unique commit; source reviewed | Reuse its explicit resource audience, client binding and stable-call concepts. Do not expose its hand-written protocol or bring its migrations/vendor pin into a read-only slice. |
| Story authoring repair, `201f57ee` | One unique commit changing vendor pins only | Defer until upstream source and compatibility tests establish the correct pin. |
| Outline reload, `d3effe3c` | Committed head already ancestral to main, 11 dirty entries remain | No commit merge needed; preserve and separately review remaining dirty changes. |
| Registered sidecar authority, `32679e5a` | Committed head ancestral to main | Already represented in main; do not duplicate. |
| Reference purchase journal, `4adc990f` | Five unique commits, 41 behind | Preserve; review against current accepted-purchase identities before execution slice. |
| Higgsfield provider, `b41b856c` | One unique commit, 20 changed files | Preserve; separate provider handoff review and tests. No generation without a bounded budget. |
| Local egress backup, `4cf47546` | 43 files including large unrelated investigation output | Extract only reviewed source/test pieces later. Never cherry-pick the entire backup for provider reuse. |

## Current producer/consumer/authority map

- Project directory: `user_projects`; owner checks in `web/gateway_app.py:fetch_user_project_row`. `morpheuswire_projects` is a separate runtime/admin projection, not an interchangeable row schema.
- Story: Story Atom owns `story_atom/<sandbox>/store.db`; `story_atom/<sandbox>/graph/project_graph.json` is a published projection. Existing `persistence/assets/core.py` publishes both. `persistence/graph_snapshots.py` is retired and must not supply current story recall.
- Assets: `morpheuswire_project_assets` maps existing row IDs/logical paths to Storage bucket, object path, byte size and `checksum_sha256`. The logical-path row can change while the content-addressed generated object remains preserved. Never describe all asset rows or all object keys as immutable.
- Reads/storage signing: the existing Assets HTTP transport/JSON decoder and `Assets.create_signed_url` (malformed non-list records are rejected instead of inheriting `select_rows` empty-list fallback), and the configured asset/export buckets. No `ensure_project`, hydration, sidecar launch, write reconciliation, dispatch or provider invocation belongs in recall.
- Authentication: website GoTrue sessions and local development bypasses are not the MCP OAuth boundary. Hosted MCP requires issuer/resource-bound credentials, registered client binding and current project ownership on each tool call. The dedicated issuer uses opaque credentials; separately configured external mode verifies strict signed JWTs. The service credential is only the backend's storage credential after authorization, never an alternate way to authenticate a caller.
- Operations: existing checkpoint commands/publications, source revisions, pipeline jobs, attempt identities and purchase records remain in their present authorities. Future adapters must call those services, not recreate their lifecycle in MCP or sync envelopes.

## Ordered slices

1. **Local desktop foundation now.** Keep website authentication unchanged. Route Electron directly to local folders, initialize Story Atom's canonical `story_atom/<project-id>/store.db`, and persist only local root/open-history facts in the separate app SQLite catalog. Verify project identity on each open and after process restart. No cloud writes or sync.
2. **Local source operations.** Add local edits only through existing Story Atom/checkpoint writers; specify revisions, atomicity and recovery before exposing each operation. The local catalog is not a narrative store or a command outbox.
3. **Hosted linkage proof.** Reuse existing hosting after environment/route review. Configure an established OAuth authorization server, the actual registered ChatGPT callback, consent, resource-audience issuance and client restrictions. Exercise real linking and media retrieval with Electron closed. A unit-test JWT or website session is not this proof.
4. **Shared revisioned writes and sync.** Finalize per-record authority and revision mapping, then admit writes through existing Story Atom/checkpoint services with canonical command IDs, request hashes and CAS. Add transactional command receipts/outbox only where existing contracts lack them. Define and prove conflict handling, lost-ack replay and interrupted recovery before synchronization.
5. **Provider execution and surface switch.** Review preserved provider work narrowly, validate supported API/CLI/subscription routes, prove bounded paid execution separately, then switch website controls in stages with preservation, reconciliation and rollback evidence.

## Read envelope and acceptance

The envelope is a view, not a new stored story or lifecycle. Existing IDs stay unchanged. `envelope_schema_version=1` describes the read envelope, not a fabricated source schema. A missing general project revision is `null`, the project response is `read_only`, and there are no write tools; `updated_at` is not a CAS revision. Story projection hashes are byte identities, not proof of source acceptance. A neighboring `store.db` is a source reference, not proof that a projection was generated from that exact checkpoint. Expose this distinction explicitly until producer linkage is verified.

All project and asset identifiers are validated; owner is derived from the verified principal, never a tool argument. Asset references come only from the authorized project's catalog; callers cannot choose a bucket, path, token or arbitrary URL. Source reads check size and SHA-256. Missing hashes, ambiguous projection selection, mismatched bytes and upstream outages return explicit errors, never mock stories or success receipts. Media delivery uses allowed MIME types, recognized non-story roles and content-addressed storage references, uses configured Storage buckets and short expiry, and is not permanent public publication.

Tests must cover missing/invalid/expired/wrong-issuer/wrong-audience tokens, missing scopes, unregistered OAuth clients, cross-owner project and asset IDs, traversal, malformed upstream rows, hash mismatch, payload limits, unavailable upstream, and the official SDK's HTTP initialization/tool calls. No test may contact production by default. Production persistence/restart, real OAuth linking, local operation and provider execution remain separate acceptance gates, not inferred from mocked tests.

## Runtime isolation

The repository already has a legacy namespace package named `mcp`, consumed by the CLI, Studio settings and tests. The official distribution also owns `mcp`. The new hosted service uses its own dependency environment and entrypoint; installing its SDK into the legacy environment is explicitly unsupported until that namespace migration is reviewed. Both run from the same checkout; an environment is not a worktree. Existing website/local startup paths and provider credentials are unchanged.

## Current external contracts checked

- OpenAI plugin MCP server: https://developers.openai.com/plugins/build/mcp-server
- OpenAI plugin OAuth: https://developers.openai.com/plugins/build/auth
- OpenAI eligible local plan usage: https://developers.openai.com/siwc/token-sharing-open-source
- Plan route limitations: https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations
- Official SDK release: https://pypi.org/project/mcp/ (2.3.0, installed and inspected)
- Supabase OAuth token audience/client restrictions: https://supabase.com/docs/guides/auth/oauth-server/token-security

Eligible local open-source plan inference, supported local CLIs, provider APIs, ChatGPT orchestration and hosted subscription access are different routes. No hosted subscription proxy is authorized by the local plan-use documentation. Provider-specific adapters remain gated until their actual supported routes are verified.

## Direct-takeover implementation receipt

Preservation: `.artifacts/chatgpt-takeover-20261008T181451Z/manifest.json` records
25 initial uncommitted files, verified recovery copies, main HEAD, patches and
worktree/submodule registrations. Five redundant untracked draft files were
retired only after byte-for-byte preservation. No external checkout was edited,
reset, stashed, deleted or pruned. Their earlier recovery gaps remain open.

One domain service, one cloud adapter, one official-SDK server and one OAuth
verifier now share the same tool/principal contracts. The main entrypoint is
`morpheus_chatgpt`; competing `web.morpheus_mcp`, `web.mcp_auth` and the older
`morpheus_chatgpt.repository` drafts are not active implementations.

Verification: `tests-final.xml` and `.log` record **126 passing isolated
tests**. Coverage includes actual MCP HTTP calls, identity and ownership checks,
stale asset hashes, source/projection separation, real Assets-client contracts
against mocked upstreams, storage-path compatibility, bounded payloads, and
retryable issuer outages. This is not the entire legacy application's suite.

Live backend diagnostics: `live-read-first.json` and `live-read-restarted.json`
record successful recall of the same existing project/story from separate
processes. A 77,599-byte existing image was delivered with HTTP 200 and its full
SHA-256 verified. Foreign-owner access was rejected. These are operator/backend
checks, not real ChatGPT OAuth linking or new-write restart/replay proof.

The existing publisher normalizes repeated underscores and `.objects` to
`objects`. Cloud recall now explicitly reuses that codec instead of assuming
raw project IDs/literal `.objects`. No stored records or media were rewritten.

Public OAuth preflight at 2026-10-08T18:54:32Z reports the existing issuer's OAuth
server disabled (404), with asymmetric JWKS available (200). Standard Supabase
OpenID scopes/default token audience also require explicit integration with the
current read permission/resource contract. No hosted MCP has been deployed, no
ChatGPT account has been linked, and no plugin has been registered or submitted.

Next: complete a supported issuer/client/consent contract, validate the actual
callback and resource-bound token, then deploy independently of the existing
website and prove account-linked recall/media with Electron closed. After that,
implement reviewed revisioned writes and operation recovery; prove local parity
separately. Provider execution still requires a bounded budget. Website controls,
financial authorities, production records and existing provider adapters remain
unchanged by this slice.

Additional scope reference: https://supabase.com/docs/guides/auth/oauth-server/oauth-flows


## Continuation receipt, 2026-10-08

The continuation rechecked main at
`98dfa6b1d624f20fcaf58ec1d25d086d24a3502c`, which already committed the previous
read boundary. The refreshed read-only provenance capture is
`.artifacts/morpheus-provenance-continue-20261008T192619Z.json`: 37 worktree
registrations, branch/submodule observations, detailed dirty-file hashes and
capture-stability fields. It is not an atomic snapshot and does not repair
unavailable paths. No external checkout was reset, stashed, merged, deleted or
pruned. All integration continues in the requested main checkout.

Provider review found the committed Higgsfield handoff source already represented
in main, with newer settlement fences to preserve. No bulk import is needed.
The saved local-egress backup still requires narrow extraction; its process
memory ledger is not a durable financial journal.

The dedicated OAuth issuer uses the official SDK's authorization, registration
and token handlers, existing Supabase account verification and explicit consent.
Its additive private security migration is applied. Auth records are outside
project synchronization. The shared record contract now maps named metadata,
authoring, approval, asset and operation revisions and their separate writers.

The new Railway service and private plugin are recorded in
`ChatGPT OAuth Contract.md`. Public authorization/discovery/denial checks passed
before and after a service restart. Eight independent hosted OAuth-store CAS
attempts produced one accepted transition and one successor credential pair;
a fresh process read the same persisted revisions. No real user grant was
created by these diagnostics.

The runtime regression suite passed 173 checks after resolving the isolated
Uvicorn dependency. The targeted existing storage-adapter suite passed 28 checks
after adding modern Supabase secret-key support. PostgreSQL migration checks
passed nine cases. None of these results substitute for actual ChatGPT linking.

Next slices are concrete:

1. Preserve local project identity on opening and reject initialization of
   nonempty folders; fix the Electron/CLI path that ignores cloud manifests.
2. Add bounded project display-name commands with a named metadata revision,
   immutable request digest/receipt, transactional CAS and old-writer cutover.
3. Add exact source-package import/export and provider-free Story Atom source
   commands through a reviewed publication lane. Existing graph-only edits and
   timeline-only checkpoint helpers are insufficient.
4. Integrate operation admission/recovery and supported provider routes, then
   prove cloud/local execution independently. Paid generation remains pending a
   bounded budget. Website retirement follows replacement workflow parity.

## Hosted service and local preservation follow-up, 2026-10-08

The hosted recall/OAuth/plugin source is committed on main as
`e0b68a14cbefe764b6f749e723e6c469a40f373b`. Railway deployment
`e75eba49-b79a-47b6-ae24-80c59a4d19f6` succeeded from the bounded committed
build context. The existing website and worker services were not redeployed.

The public boundary report `.artifacts/chatgpt-public-proof-e0b68a14.json`
passed at 20:40:41 UTC. The separate Windows process observation at 20:40:37 UTC
found zero process names matching Electron or Morpheus. This proves that the
hosted health, OAuth discovery, unauthenticated denial and consent validation
paths operate independently of those local processes. It does not prove a
complete authenticated story-to-media workflow. No actual user OAuth grant,
ChatGPT account link or paid provider execution was created by the diagnostic.

Local opening now inspects the existing identity before workspace assembly.
Cloud manifests retain their canonical ID and legacy alias; local project.json
IDs remain authoritative even when the directory name differs. Missing,
malformed or contradictory identity files remain intact for reconciliation.
Initialization rejects nonempty destinations. Listing is bounded and omits raw
source contents; opening verifies the assembled workspace ID before registering
media aliases. Alias collisions and files escaping the selected directory,
including Windows junction targets, are rejected.

Electron access decision (2026-10-09, reaffirmed): the complete local app must
start and operate without sign-in through narrative work and media output for
every supported media type. Only after that full local app is built and verified
will canonical data shapes and contracts be finalized, database migrations be
created for parity and synchronization, and authentication/user ownership be
added. No cloud migrations, sync, or authentication work is in scope before
those gates pass. This is not permission to create a cloud identity or weaken
hosted authorization or database RLS. The website retains its existing gate.
The current desktop milestone remains the local Electron lifecycle and Store/UI
acceptance described below.

Windows launch note (2026-10-09): Electron 44.5.1 with its default renderer
sandbox did not expose the configured preload in the trusted `file://` main
frame. The same result held for a one-line, dependency-free CommonJS preload
from a no-space temporary path; Electron emitted no `preload-error` event. With
`sandbox: false`, the fixed `electronAPI` wrappers load and the local workspace
opens without website authentication. The renderer retains `contextIsolation`
and `nodeIntegration: false`; main-process IPC still validates the exact
trusted renderer frame. This is a documented local-launch tradeoff, not a
change to website authentication or hosted authorization. Revisit sandboxing
when the Windows packaged launch path can prove the preload works under the
default sandbox.

Local recall no longer loads dotenv credentials or imports the local pipeline
runner. Provider handler modules load only when their public execution exports
are requested. Path getters do not create logs or state directories during
reads. The actual CLI reopens both retained manifest formats in fresh processes
with networking, subprocess execution and credential loading blocked. Tests
compare every fixture file and directory before and after both reads, including
saved prose and binary recovery evidence.

Verification receipts:

- `.artifacts/local-preservation-python-tests.xml`: 74 passed and two platform
  skips, including four fresh CLI processes across the two fixture formats.
- `.artifacts/local-handler-regression.log`: 11 passed, covering the public
  handler factory/registry and existing mocked prediction lifecycle behavior.
- `.artifacts/local-electron-helper-tests.log`: nine passed, including an actual
  Windows junction escape, bounded process reads and fixed renderer trust.
- `.artifacts/local-home-tests.log`: ten passed for identity-preserving folder
  opening, rejected mismatches and retained selection after read failures.

These are focused implementation checks. The CLI fixtures are synthetic existing
projects, not a demonstrated cloud download or provider run. Electron's real
renderer/IPC execution, a distributable packaged runtime, local operation
admission, the durable offline command queue and reconciliation remain separate
acceptance work. The legacy Electron media redirect still uses webSecurity=false;
fixed sender/frame/origin checks reduce exposure but are not a completed secure
custom-protocol migration. File resolution checks also do not claim a fully
race-free filesystem handle protocol.

The renderer now treats a selected folder as a distinct operating location for
the same canonical project ID. It does not bind a cloud runtime, open cloud
project sockets, send chat focus/history requests, poll cloud workers or sign
local media through the cloud. Shared transport checks run before requests and
after awaited responses, so nested controls and delayed callbacks cannot bypass
the surface guard. Account and financial endpoints retain their separate cloud
authority. These client checks supplement the server's authorization; they are
not authentication or a substitute for owner checks.

Cloud responses cannot hydrate the same ID at a different local path, and
background snapshots cannot overwrite a saved card from another location.
Local media references bypass cached cloud signed URLs and drop inherited
runtime prefixes and access/share query tokens. Local cards refuse rename,
cover, share and deletion controls until local command adapters exist. Desktop
and mobile chat show the implemented local viewing capability explicitly.

The final affected services/store/renderer run recorded 236 passing checks in
30 files (`.artifacts/local-surface-regression.log`), including 51 new transport
cases. Five additional chat-surface checks passed
(`.artifacts/local-chat-surface-tests.log`). TypeScript compilation and Electron
main-process syntax checks passed. Separate real StudioRuntime tests preserve
valid explicit cloud links while rejecting late cloud recall after a local
selection. No website or worker deployment accompanied these local changes.

During integration, Windows denied replacing one open source file. The already
applied file was verified by hash; before/after copies of the remaining reviewed
sources were preserved in `.artifacts/local-transport-materialized/`, then
ordinary authorized writes completed without changing permissions or stopping
the process holding the file. The final source hashes and verification exits
are recorded in `.artifacts/local-surface-verification.json`.


## Project metadata implementation receipt, 2026-10-08

Local surface isolation and identity preservation were committed as
`8b88c3e6f02a4cd5da2160d5faf2b40354de799f`. The next slice adds the shared
project-name command, cloud repository, native website route, browser recovery
client and explicitly gated MCP tools. The detailed authority and staged writer
contract is in `Project Metadata Commands.md`. No source, approval, execution or
financial authority is reassigned by this metadata revision.

Accepted renames have immutable owner/UUID request receipts and transactional
compare-and-swap on `metadata_revision`. Old name-only website requests receive
428. Delayed listing/source data cannot replace a newer accepted display name.
The browser preserves the original immutable proposal even after conflict review
or confirmed completion, separately from pending delivery state. Replacement
proposals require explicit submission with a new UUID and retained supersession
evidence; browser site-data deletion remains an unimplemented portable-outbox
retention boundary.

Verification is recorded separately rather than inferred from a combined total:

- `.artifacts/project-metadata-python-tests.xml`: 195 checks and 20 subtests
  passed for shared commands, bounded repositories and affected existing code.
- `.artifacts/project-metadata-web-reconciled-tests.xml`: 84 gateway checks
  passed after updating the two legacy rename expectations to the new contract.
  The actual route/authentication and upstream-uncertainty tests also passed in
  the preceding combined website run.
- `.artifacts/project-metadata-sql-tests.log`: 26 PostgreSQL cases passed, with
  one explicit multi-session placeholder left as TODO. It is covered by the
  separate real PostgreSQL fixture below rather than mislabeled as PGlite proof.
- `.artifacts/project-metadata-concurrency-normalized-host.log`: six independent
  PostgreSQL-session cases passed, including actual blocking observations,
  one-winner CAS, duplicate replay, stale mirror upserts, rollback/retry and
  foreign-key key-share compatibility.
- `.artifacts/project-metadata-postgres-restart-proof.json`: all fixture rows
  and six accepted receipts survived a real server stop/start; historical replay
  did not change rows. The owned isolated PostgreSQL server is stopped and the
  database and evidence remain preserved.
- `.artifacts/metadata-approval-coexistence-tests.log`: ten cases passed using
  actual existing checkpoint/approval functions and both captured production
  guard bodies. Supporting jobs/publications are synthetic; this is not a full
  producer, terminal-publication or financial execution proof.
- `.artifacts/mcp-descriptor-tests.xml`: 210 SDK, OAuth and recall checks passed,
  including explicit write consent, unchanged read grants, refresh, revocation,
  owner checks, stable retry identities and typed errors. Real SDK responses for
  2025-11-25 and 2026-07-28 retain top-level security schemes, native output
  schemas, command/error envelopes and SDK server metadata. The compatibility
  layer uses public middleware only; successful output validation uses native
  SDK return annotations. No handwritten protocol or private handler is added.
- `.artifacts/metadata-ui-final-tests.log`: all 243 affected renderer, service
  and store checks passed in 33 files. The cold React.lazy selection test now
  waits for module loading inside async act while its cloud lookup remains
  unresolved; application behavior and authority assertions are unchanged.
  The suite includes retained rename intent and Home recovery cases.
  `.artifacts/metadata-release-types.exit` records successful TypeScript
  compilation.

The service build exporter reads committed Git blobs and the committed Story
Atom gitlink rather than working-file contents. It checks every exported blob
and writes a content-hash receipt. The isolated MCP exporter uses the same
mechanism for its smaller package set. These are build artifacts, not additional
checkouts. The website UI and job routing use the same explicit build revision.

The private plugin 0.2.0 package is prepared with metadata-command and uncertain
outcome instructions. It preserves the existing plugin identity, account scope,
audience, prompts, connection URL and icon. The first saved release's creator
metadata was reconciled into the owning source; no new plugin is created.
Publication is still gated on the deployed metadata writer contract.

Production preflight is retained in
`.artifacts/project-metadata-production-preflight.json`,
`.artifacts/metadata-live-approval-guards.json`, and
`.artifacts/metadata-financial-preflight.json`. At capture there were 248
canonical projects, 396 compatibility rows, no missing canonical mirrors, no
foreign non-null mirror owners, and 25 display-name differences. Those differences
are preserved for reconciliation. The 148 compatibility-only rows are not deleted.
Financial counts and full-row hashes were captured without printing credentials
or account balances.

| Rollout step | Current evidence |
| --- | --- |
| Additive metadata schema/functions | Not applied to production |
| Compatible website/browser/worker deployment | Not deployed |
| Canonical/mirror guard activation | Not applied |
| Hosted MCP write flag and private plugin update | Disabled/pending |
| Actual ChatGPT read/write consent and calls | Pending a real account link |
| Paid provider execution | Not performed; bounded budget required |

The existing hosted read/OAuth service remains independently deployed. These
local test results do not imply that the new metadata columns exist in production
or that ChatGPT has granted write permission. No metadata migration is applied
by application startup. The next deployment must follow the documented order.
