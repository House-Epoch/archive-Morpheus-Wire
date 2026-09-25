---
tags: [type/decision, project/morpheus-wire, status/ratified]
status: ratified
date: 2026-09-24
---

# ADR-015 Desktop Studio owns project execution

## Decision

The product is moving to a downloadable Electron Studio. Every project-facing
page and operation belongs there: project library, creation, onboarding,
settings, authoring, Story Atom, review, references, frames, video or comic
pages, progress, recovery and export. Local SQLite databases and the
content-addressed project directory are the durable authority for those facts.
`project.sqlite` owns workflow, media receipts and catalog facts; the pinned
Story Atom `story_atom/<sandbox>/store.db` remains the sole authored-graph
authority. `graph/project_graph.json` is its derived projection, never a second
graph writer. A committed workflow checkpoint must identify the accepted store
publication so interrupted work can reconcile the two SQLite files. The hosted
site retains public distribution pages, login and account
authorization, account credentials/settings, subscription/pricing, wallet and
transaction history. It does not create or execute new Studio projects after
cutover.

On Windows, the default work root is `%USERPROFILE%\Documents\Media\Morpheus Wire`.
Projects, source assets and backups live in separate subfolders scoped by a
stable hash of the verified account ID; project directories keep a stable
UUID-derived name. Native pickers open at these roots. The local catalog scans
the account's default Projects folder on startup so a lost catalog can be
rebuilt from valid project folders, and surfaces invalid candidates with their
diagnostic instead of silently omitting them. Explicit user-selected paths
remain supported.

Supabase Auth and the hosted financial ledger remain authoritative for identity,
entitlements, managed-provider purchase intents, billing and refunds. The
desktop must never hold a Supabase service-role credential or provider key.
Managed paid requests use a server gateway that authenticates, authorizes and
records the purchase before dispatch. Output that cannot yet be committed on
the desktop needs bounded encrypted delivery escrow so a client crash cannot
discard paid work. The exact protocol and retention policy are release gates.

## Transition

This decision supersedes ADR-002 and ADR-011 **for new desktop projects**.
Existing hosted projects and Railway workers continue under their cloud-only
rules until imported or archived; this decision does not introduce disk fallback
into that running path. Shared Story Atom, Director, provider and money contracts
must keep the same semantics across placements, while the persistence adapters
have separate explicit authorities. The desktop cannot claim full production
readiness until all project pages and execution stages use local authority and
the migration proof in [[2026-09-24 Desktop Studio Migration Proposal]] passes.

The first implemented slice creates, lists, registers and reopens local projects
in SQLite. It bundles a Python service in a Windows installer and can commit
hash-verified asset bytes to local files with SQL receipts. Desktop sign-in
uses the hosted public Supabase Auth configuration and verifies the identity
online before project IPC is enabled; catalogs are scoped by verified account.
The refresh token is encrypted outside the project folder. This direct
password sign-in is a transitional implementation: system-browser PKCE, offline
identity use, paid generation, Story Atom, the complete project workspace and
the original Studio design across all pages remain release work. Those
limitations must remain visible in verification and release reporting.

The next internal service increment initializes an empty Story Atom `store.db`
with the pinned vendor Store and publishes an exact sandbox binding. It first
builds the store outside the project and atomically publishes the bound
directory, so an interrupted initialization can be retried. Reopen requires
the bound database to exist and pass integrity and identity checks; a missing
store is never replaced. This prepares local graph authority but does not yet
run authoring waves or expose a graph workflow in Studio. The current backup
format refuses projects with a Story Atom store until a linked checkpoint and
complete sandbox backup can restore both SQLite authorities.

## Consequences

- Never write the same project fact to both local SQL and Supabase as peers.
- Local process crashes recover from the project database and verified local
  bytes, not process memory or leftover scratch.
- No new managed paid provider call while the desktop is offline or the server
  cannot safely authorize and reconcile it.
- A copied project can be registered from its directory after catalog loss.
- Cloud-to-desktop import is one-way and hash-verified; preserve the cloud copy
  read-only during the migration window.
- Update the reliability contract, money protocol, security model and runbooks
  for each migration stage before that stage is released.

Related: [[ADR-002 Supabase is the only durable state]] · [[ADR-011 One runtime architecture]] · [[Reliability Contract]] · [[2026-09-24 Desktop Studio Migration Proposal]]
