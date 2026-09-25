---
tags: [type/proposal, project/morpheus-wire, area/desktop]
status: in-progress
date: 2026-09-24
---

# Desktop Studio migration proposal

## Owner direction and execution plan

Move project authoring, Story Atom, media direction, job scheduling, checkpoints,
artifacts, and export into a downloadable Electron Studio backed by a local SQL
database and user-selected project directory. Keep the hosted site for public
pages, Supabase Auth, account settings, subscription and pricing, wallet,
transaction history, and a narrow managed-provider billing service. Supabase
must not remain a second authority for desktop project progress. The owner
approved this boundary on 2026-09-24; [[ADR-015 Desktop Studio owns project execution]]
now scopes ADR-002 and ADR-011 to legacy hosted projects during migration.
Automatic device-to-device project sync and collaborative editing are outside
this migration; either would need a separate content-sharing contract.

All project management pages move to Electron, including the project list,
creation, opening, renaming, settings, deletion, onboarding and imports. The
same is true for review, Story Atom, references, frames, video/comic pages,
recovery, diagnostics and exports. The hosted account surface has no project
management or project execution after cutover. Public home and installer
download remain web distribution pages; login, account settings, subscriptions,
wallet and transactions remain hosted account services.

The immediate live repair has reached main `2c37d69b`: the web and worker
deployed successfully and the required post-deploy probe passed. The fresh
two-frame canary stopped after its first durable frame under the old progress
calculation; it has not been retried after this pivot. No existing project
record was changed to force it through.

## Intended user journey and boundaries

1. Public site: home, pricing, sign-in/sign-up and account, subscription, wallet,
   transaction history, download, and installation help. The website does not
   execute the Studio project pipeline.
2. Desktop first launch: sign in with Supabase Auth using system-browser PKCE.
   The desktop receives its own scoped session via a loopback callback or
   verified app link, stores refresh credentials in the OS credential vault,
   and obtains an entitlement from the hosted gateway. It does not accept a
   reusable token copied from a web page or ship a service-role key.
3. Desktop project creation: choose a folder; create a portable project
   manifest, SQLite database, asset directory and backup location. Authoring,
   revision, Story Atom graph, approvals, work queue, attempts, media receipts,
   and output state live there. The app can list and reopen projects without a
   server project record.
4. Generate: a bundled local supervisor runs the pinned CPython 3.12 Story
   Atom and Morpheus pipeline, invokes providers through the managed gateway
   where Morpheus pays, and writes results to the local project atomically.
   The Electron renderer only calls a loopback API; it does not execute Python,
   SQL, shell commands, or provider secrets directly.
5. Review and export: render local frames/video in Studio; export from the
   project folder to a user-selected destination. The project can be backed
   up, copied, or restored without relying on a prior pod or developer machine.

### Authority map

| Fact | Authority | Notes |
| --- | --- | --- |
| Identity, session, account profile and entitlements | Supabase Auth plus hosted account API | Device session bound to one user; revoke/refresh centrally. |
| Subscription, price version, wallet balance, charges, refunds, transaction history | Hosted billing Postgres (currently Supabase) | Server-side append-only ledger; Stripe webhooks remain server-side. |
| Managed-provider purchase intent, idempotency digest, provider request ID, settlement | Hosted billing gateway/Postgres | Content-free financial recovery record; no story graph or project artifact. |
| Project manifest, revisions, approvals, queue, leases, attempts, media facts and export manifest | `project.sqlite` | Local workflow authority; no Supabase project mirror. |
| Authored Story Atom graph and patch history | Pinned vendor `story_atom/<sandbox>/store.db` | The graph's own SQLite authority; JSON and wiki are derived projections. A workflow checkpoint references the accepted store publication. |
| Inputs, checkpoints, provider response and output bytes | Project directory | Content-addressed immutable objects with verified hashes and atomic publication. |
| Refresh token and optional user-owned provider keys | OS-protected credential storage | Never SQLite, renderer state, logs, or export archive. The first Windows slice uses Electron `safeStorage` for an encrypted refresh-token file outside projects. |

`project.sqlite` and Story Atom's `store.db` are separate local SQLite
authorities. A workflow checkpoint in `project.sqlite` records the accepted
Story Atom store publication; a new authoring wave cannot advance past a store
write until that receipt is committed. Recovery reconciles the store's
publication with the workflow checkpoint instead of treating a derived JSON
projection as graph truth. Both databases use WAL and schema-versioned
migrations under one project writer lock. Files are staged under a temporary name,
fsynced, renamed to an immutable hash key, then referenced by a committed SQL
receipt. Recovery scans only SQL-pinned hashes, verifies bytes and resumes the
earliest incomplete operation. Orphans are quarantined after an age threshold;
missing pinned bytes are a named repair failure, never silent success. Backups
quiesce the writer, capture consistent snapshots of both SQLite authorities
and the referenced object set, then verify a manifest on restore. The first
backup implementation must refuse projects with a Story Atom store until the
two-database checkpoint and backup protocol exists; silently omitting it would
lose authored graph state. The user-selected folder is not transient scratch.

## Contracts to specify before implementation

- **Desktop project format:** manifest version, stable project and owner IDs,
  SQLite migration version, media object layout, accepted hashes, portability
  rules, source path normalization, and backup/import format. A newer app may
  migrate a project forward only after a recoverable backup; older versions
  open newer formats read-only.
- **Local command API:** versioned loopback routes for project, gate, job,
  artifact and export operations. An ephemeral per-launch secret, origin
  checks, CSRF protection and single-owner project lock prevent another local
  app or website from driving Studio. Every command has idempotency key,
  expected revision, structured result and failure category.
- **Job state:** queued, running, awaiting provider, retryable failure,
  needs input, delivered with warnings, complete and canceled. Persist the
  operation's input digest, checkpoint, attempt, provider ID, spend reference
  and next retry time before any external side effect. Restart reclaims stale
  local leases; exit code alone never establishes completion.
- **Story Atom/Director contracts:** keep one Story Atom graph and the existing
  versioned Emit schemas. The desktop adapter changes persistence and file
  hydration, not accepted agent fields or media authority. Producer, validator,
  worker and Studio projection must agree on required, optional and unknown
  fields. Include film frame and clip counts, accepted media references and
  final export completeness in the contract suite.
- **Managed spend:** the hosted gateway authorizes a price-versioned operation
  against the wallet and stores a content-free intent and exact canonical
  provider-input digest (model, parameters and content hashes, excluding
  expiring signed URLs)
  before a paid provider call. The gateway owns provider credentials and
  reconciles ambiguous creates by provider ID/history. Settlement is once per
  durable purchase identity. Desktop receipts bind the provider result and
  local artifact hash. A client retry never means a new purchase. This covers
  Story Atom and Director LLM calls as well as image and video renders;
  subscription entitlements do not themselves authorize unlimited provider
  spend. Account-wide transaction history comes from the server ledger, while
  a project's local cost view joins its receipts to those server entries.
- **Delivery gap:** if a managed paid provider succeeds while the desktop is
  disconnected, provider output can expire before it is saved locally. Exact
  paid-work durability therefore requires a temporary encrypted delivery
  escrow controlled by the gateway, retained until the desktop confirms a
  hash-verified local commit. This is transport recovery, not a cloud project
  library; it needs an explicit retention, deletion and privacy policy. If no
  cloud artifact escrow is allowed, the product must disclose a weaker
  guarantee and cannot claim the existing money-safety invariant.
- **Offline behavior:** local editing, review, backup and export of already
  local assets work offline. New managed paid generation requires a fresh
  entitlement and wallet authorization online. Token expiry, sign-out and
  insufficient credits stop new paid work but do not erase local projects.
- **Privacy and support:** diagnostics may upload redacted IDs, versions,
  timings and error categories only with user consent. Story text, images,
  video and local paths stay local unless explicitly submitted to a provider
  or support bundle. Provider requests still transmit required inputs.

The managed purchase protocol is: desktop persists an operation and exact
digest -> gateway checks owner, entitlement, tariff and wallet, then persists
the purchase intent -> gateway dispatches once or reconciles the same provider
request -> gateway saves the accepted provider identity and financial outcome
-> desktop downloads output, verifies bytes and commits its local receipt ->
gateway receives an idempotent delivery acknowledgement and clears temporary
escrow. A timeout at any arrow resumes by purchase ID. The desktop cannot
invent a provider outcome or settle its own wallet. A quote change before
dispatch requires a new explicit authorization; one after dispatch cannot
reinterpret the existing purchase.

### Verification matrix

| Boundary | Evidence required |
| --- | --- |
| Local contracts | Versioned SQL migrations, API schemas, valid and invalid Story Atom/Director outputs, frame and clip count agreement. |
| Disk and restart | Real project folder, killed process at each commit boundary, discarded scratch, hash-verified resume and backup restore. |
| Financial | Real test wallet and provider requests, one purchase/settlement per intent across duplicate clicks, lost responses and restart; server ledger agrees with local receipt. |
| Desktop UI | Installed app sign-in, new project, gate controls, loading/error states, frame/video preview, export and reopen through native UI. |
| Hosted UI | Live account, pricing, wallet and transactions with the EMV test account; signed-in download and device revocation. |
| Release | Signed installer hash, clean-machine install/update/rollback, representative existing-project import, multiple fresh products and diagnostic correlation. |

Local contract checks and packaging tests do not substitute for real provider,
database, desktop UI and final export proof. GitHub Actions availability is
not a release gate while its quota is exhausted; equivalent local checks and
live account/billing verification must be recorded in the project logs.

## Execution sequence and completion gates

### 0. Ratify the architecture and freeze the cutover contract

Approve the authority map, managed-provider delivery escrow, supported OS
order, local backup expectations and fate of existing cloud projects. Replace
ADR-002/ADR-011 and rule 9 with a placement-independent reliability contract;
update AGENTS.md, deployment and security docs. Inventory every Supabase
project table/RPC/bucket reader and writer against the authority map. Publish
a versioned desktop project schema and local API before moving behavior.

**Gate:** no fact has two writable authorities; billing and project data have
explicitly separate ownership, migration and deletion rules.

### 1. Desktop shell and account path

Package Electron with the existing React Studio, a bundled Python 3.12 local
service, pinned Story Atom, FFmpeg and required media tools. Add signed
Windows installer and updater first; design macOS/Linux packaging after the
Windows proof unless broader launch support is chosen. Use an Electron preload
with a small typed IPC surface, context isolation, sandboxing and no Node
integration in the renderer. Build website account/download pages from the
existing Auth and economy API, including subscription, wallet and transaction
history. Add PKCE desktop sign-in, sign-out, device revocation and entitlement
refresh.

**Gate:** install on a clean machine, sign in, view server-authoritative
wallet/history, open the desktop, sign out and revoke it; renderer never sees
server/provider credentials.

### 2. Local persistence and one complete unpaid Story Atom path

Implement SQLite migrations, project locking, local object store, backup and
restore, and transactional job state behind a new persistence adapter. Reuse
domain contracts, not Supabase RPC syntax. Port create -> outline -> review ->
preproduction -> script as one vertical slice. Close the current Story Atom
wave-checkpoint gap with durable local snapshots and exact source lineage.
Make the Studio read local project state through the loopback API.

**Gate:** create two projects, kill the desktop during a Story Atom wave,
restart, and finish both from their on-disk checkpoint; discard all process
scratch and verify source/graph hashes. No project Supabase write occurs.

### 3. Local references, frames, clips and managed billing

Port local scheduler, Director and media handlers one operation at a time.
Move cloud asset references to content-addressed local receipts; keep exact
provider request and response schemas, accepted-media semantics, retry
fences, spending limits and advisory verification. Build the hosted managed
provider gateway and temporary delivery escrow before enabling paid media.
Separate local job identity from server purchase identity and correlate both
in diagnostics. Test crash at every boundary: before authorization, after
authorization, after provider create with lost response, after provider
delivery, before local commit and before settlement.

**Gate:** fresh film and comic projects generate real provider frames and
clips/pages, each billed exactly once, with no repeated paid POST after a
desktop crash or network loss. A replacement desktop process recovers by
SQLite, local objects and the narrow billing receipt API alone.

### 4. Exports, migration and customer cutover

Port output assembly, video timing and all accepted export kinds to local
paths. Build a one-way, owner-authenticated cloud-project importer that reads
the existing Supabase project records/Storage, validates hashes and writes a
complete local project; preserve the cloud copy read-only until the user
verifies import. Never directly point new desktop code at the live cloud
worker queue. Add project backup, restore, path relocation, low-disk-space and
partial-copy recovery. Publish the website download and migration guide.

**Gate:** import a representative existing film and comic project and complete
an interrupted one locally; fresh desktop film reaches frame, clip, MP4 and
Studio playback, while comic reaches panels/pages and PDF/ZIP. Verify local
SQL/media receipts, server financial ledger and user-visible totals agree.

### 5. Release and retire the cloud production path

Canary the signed installer on clean user machines and multiple projects with
real providers. Observe crash recovery, billing reconciliation, performance,
disk use and update rollback. Keep the web production path available for
existing projects during a published migration window. After import/backup
proof and rollback readiness, disable new cloud project creation, drain cloud
workers and remove project RPC/Storage dependencies and obsolete migrations
only under a separate audited data-retention operation. Preserve financial
records for the applicable retention period.

**Gate:** a fresh desktop product completes end to end after a forced restart;
money and artifact audit has no unexplained duplicates or missing outputs;
account pages and installer remain live; rollback can reopen the previous
desktop project schema or restore its pre-migration backup.

### Code change map

| Existing area | Migration work |
| --- | --- |
| `apps/morpheus-studio/src/services/api.ts` and `src/components` | Split account API from project commands; bind project commands to the authenticated local loopback service; preserve behavioral UI and its contract tests. |
| `apps/morpheus-studio/src/lib/auth.ts`, `src/lib/economyApi.ts`, `web/economy_api.py` | Keep hosted Auth/economy; add desktop PKCE session and device entitlement routes; retain server-only Stripe/provider credentials. |
| `web/routes/workers.py`, production-run and workspace routes | Extract versioned domain commands/projections for local service; leave cloud routes read-only during import window. |
| `persistence/client.py`, `pipeline_jobs.py`, project/assets modules and Supabase RPC migrations | Implement SQLite repositories, transactions, local queue and content-addressed object store behind equivalent domain interfaces; do not translate PostgREST calls mechanically. |
| `workers/supabase_pipeline_worker.py`, `pipeline/ensemble/worker_bridge.py` | Replace cloud claim/lease and Storage hydration with desktop supervisor, local transactional claims and crash restart. Keep pinned Python and Story Atom subprocess semantics. |
| `pipeline/directing/`, `pipeline/media/`, export path | Retain versioned agent/provider contracts and money invariants; replace cloud artifact references with local receipts and managed gateway purchase IDs. |
| `docs/04-decisions/`, `docs/01-architecture/`, `AGENTS.md`, deployment/runbooks | Ratify new authority, recovery and money rules before runtime cutover; retain legacy cloud runbooks for archived projects until retirement. |

Implementation should work in a new isolated branch/worktree. The existing
cloud production path remains stable while the desktop path passes its gates;
customer data must not be bulk deleted as part of the code rollout.

## Current findings and open decisions

- The existing web Studio has no Electron package. Its `api.ts` routes deeply
  into hosted project APIs, and the Python worker/Supabase queue and Storage
  are the current execution spine. This is a migration, not a packaging edit.
- Supabase currently contains Auth, Stripe commerce and wallet tables as well
  as hundreds of project migrations. Retire project data incrementally;
  retain a server financial ledger and provider purchase audit.
- The original ADR-002/ADR-011 and Reliability Contract rule 9 prohibit local
  durable authority in the hosted pipeline. ADR-015 and AGENTS.md now scope
  those rules during migration; the hosted path remains cloud-only.
- Choose whether managed-provider output may use temporary encrypted escrow.
  Without it, guaranteed preservation of paid output through client failure
  is impossible. The proposed route keeps the current guarantee.
- Choose launch OS order and whether cloud projects must import fully or may
  remain in a read-only web archive. The sequence above assumes Windows first
  and full one-way import for existing customers.
- Grok 4.7 High and Claude 5.1 CLI reviews were requested. Both installed
  CLIs are currently unauthenticated; model consensus is pending and is not
  represented as completed evidence in this proposal.

## First implemented slice

The first source increment adds an Electron project library and per-project
SQLite/manifest folder. Create, list, reopen after process death, and register
an existing folder on a fresh installation are implemented and covered by real
subprocess/SQLite and installed-Electron tests. The local service imports bytes
to an immutable hash path, commits an idempotent SQL receipt, verifies pinned
objects in diagnostics, and creates a verified backup before a v1-to-v2
migration. It rejects Windows project folders too deep for hash-addressed media
before creating anything and never recreates a missing project database.

The desktop renderer reuses the website's project-directory and access-card
design. A direct desktop password sign-in uses the hosted public Auth config,
verifies the user online with Supabase `getUser`, stores the refresh token with
Electron `safeStorage`, and opens an account-scoped local project catalog. The
main process denies project IPC before verification and after sign-out. A real
EMV test-account smoke passed against the live Auth endpoint in source Electron,
packaged Electron and an installed Windows NSIS app. It created a project,
imported an asset, verified SQL and object integrity, restarted and reopened,
registered the folder in a fresh account catalog, and checked sign-out denial.
The current installer is unsigned. It is a development artifact, not ready for
distribution. System-browser PKCE and offline previously-verified identity
remain to implement; the current direct password screen is transitional.
Story Atom, paid provider work, the full project workspace and output export
remain unwired to local authority. This slice is not the finished migration.

## Local durability increment

The desktop project directory now exposes backup and restore through native
file pickers. A versioned `.mwb` archive contains a consistent SQLite snapshot,
the project manifest, all SQL-referenced immutable media objects, and an older
schema migration backup when present. Backup verifies file receipts before
publishing the archive. Restore validates the archive members, hashes, SQL
identity and integrity before registering the restored folder. An existing
project is never overwritten. Untracked project content or a Story Atom store
causes backup to stop with an explicit error; it is never silently omitted.

The source service and rebuilt frozen service passed eight focused checks. A
source Electron flow and a freshly installed NSIS app used the live EMV account
to create a project, import bytes, back it up, sign out, restart, restore it to
a new local account catalog, verify media integrity and deny project access
after sign-out. This proves the desktop auth, UI, IPC and local SQL/files path
for this increment. It does not prove Story Atom authoring, frames, video,
provider charging, export, or completion of a fresh product. The current
archive explicitly refuses Story Atom projects until both local SQL authorities
can be captured under one coherent backup contract.

## Story Atom store foundation

The internal local service can now initialize and inspect an empty graph store
through the pinned Story Atom vendor, with a deterministic sandbox ID bound to
the desktop project. Initialization builds the store in an unpublished sibling
folder, validates it, then atomically publishes the bound directory. On
restart, the service requires the exact existing `store.db`, verifies its
integrity and project row identities, and never calls the vendor's
create-on-open path if the file is gone. A committed project event records the
binding; a retry can fill the event after a crash between publication and the
SQL commit. The frozen Windows service bundles the vendor schema and pin, and
its build checks the actual submodule commit against the pin before stamping.

This is backend groundwork only. The renderer does not yet expose Story Atom
authoring, and no authored graph or product output is created by initialization.
The next increment must establish the linked graph publication checkpoint and
include all required sandbox data in verified backup/restore before the first
authoring wave becomes a user-facing operation.

## Deterministic local work folders

The Electron main process now selects `%USERPROFILE%\Documents\Media\Morpheus Wire`
as the Windows work root and scopes its Projects, Assets and Backups subfolders
to the verified account with a stable 24-hex digest. The account ID itself is
not used as a path. Pickers open in the relevant folder; the project root is
shown in Studio. The local catalog scans direct project children at startup,
re-registers valid folders after catalog loss, and returns a visible
unavailable entry with the error for a malformed project folder. Existing
explicit location selection remains available.

The animated Morpheus Wire logo remains in the Studio UI, and the existing
multi-size brand `favicon.ico` now supplies the app window, installer and
uninstaller icons. Verification must confirm the generated installer embeds
the icon and that source and installed app flows use the same account-root
contract.
