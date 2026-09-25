---
aliases: [Home, Morpheus Wire Vault]
tags: [type/map, project/morpheus-wire]
updated: 2026-09-10
---
# Morpheus Wire — Engineering Vault

This folder is an Obsidian vault and the **only** documentation surface of the
repository. Open `docs/` as a vault in Obsidian, or read the Markdown directly.
Every note is tracked in Git. Notes describe the system as designed on
2026-09-03; where the code still lags the design, the note says so explicitly
in a `> [!todo]` callout and the work is listed in [[Execution Plan]].

> [!abstract] One sentence
> Story Atom authors the story graph (`chr_`, panels, pages); Morpheus Wire is the
> multi-tenant runner, scheduler, spend gate and media layer that turns those
> leaves into references, frames or panels, clips or composed comic pages, and
> exports, with **Supabase as the only durable state** and a Studio front end
> whose design is frozen except for the bounded project-workspace journey in
> [[ADR-014 Progressive Studio project journey]].

> [!note] Desktop migration
> The abstract describes the existing hosted product. [[ADR-015 Desktop Studio
> owns project execution]] moves all project pages and execution to Electron,
> with local SQLite and project files as authority for new desktop projects.
> Supabase remains for identity and financial records.

## Start here

1. [[Product]] — what the product delivers and to whom ([[Product Outline]] and [[Product Spec v0.2.1]] are the owner's original sketches).
2. [[Architecture Shape]] — the target three-layer shape in one picture.
3. [[Redesign Shape]] — what changes from the as-built system, and what stays.
4. [[Execution Plan]] — ordered, acceptance-tested work packages; tick progress in the [[Developer Checklist]] and judge completion by the [[Definition of Done]].
5. [[Deletion Ledger]] — what was removed on 2026-09-03 and what is still to go.

## Architecture (as designed)

- [[Topology and Deployment]] — Railway web + worker, one image, boot, health.
- [[Gateway]] — the authenticated edge: routes, auth, tenancy, static serving.
- [[Worker and Job Lifecycle]] — claim, heartbeat, state machine, terminal classes.
- [[Story Atom Runner]] — subprocess contract, pins, exit codes, package leaves.
- [[Semantic Submission Recovery]] — durable paid request identities, one-shot retrieval limits and Viewer capacity.
- [[Media Layer]] — handlers, providers, spend authorization, artifact writeback.
- [[MS Normalized Production Handoff]] — source identity translation, catalog selection and exact retry scope.
- [[MS Director Media Input]] — exact cloud image/observation input and the remaining per-frame loop.
- [[MS Paid Director]] — one-request dispatch, cloud recovery and atomic usage accounting.
- [[MS Missing Response Recovery]] — bounded unavailable-response recovery and planned worker draining; local verification and remaining release gates.
- [[MS Observer Affordability]] — reserve mandatory observation money and call capacity before buying a new take.
- [[MS Frame Director Runtime]] — one-at-a-time Morpheus decisions over read-only Story Atom chronology, durable selected moments, generated-media commits and the current video boundary.
- [[MS Director Contract Sweep]] — ordered producer-to-consumer contract matrix for Frame/Video Director input, decisions, paid recovery, Supabase facts, events, Studio projection, output and settlement.
- [[MS Coverage Observer Capacity]] — complete frame-plan image counts and authorized retake headroom before the first lane.
- [[Coverage Identity Ownership]] — server-composed coverage identity and reuse of retained semantic responses.
- [[MS Production Run Approval]] — Progress Approve starts sequential production; durable bootstrap and claimed director worker routing.
- [[MS Video Renderer Profiles]] — exact finite renderer choices, supported visual inputs and unresolved provider capabilities.
- [[MS Paid Media and Output]] — durable wallet execution, paid recovery, clip acceptance and current accepted exports.
- [[MS Autonomous Sequential Production]] — worker-owned frame/video evaluation, continuation and final cloud assembly.
- [[MS Comic Panel and Page Direction]] — panel as production unit, Panel Director, PagePlan, deterministic composer.
- [[MS Saved Request Recovery Display]] — exact saved-request actions, classified explanations and blocked unknown errors.
- [[MS Worker Outcomes]] — safe structured runtime outcomes and owned diagnostic IDs in worker logs.
- [[Data Model]] — Supabase tables, RPCs, RLS, buckets.
- [[Storage and CDN]] — signed URLs, transforms, caching, static assets.
- [[Studio Frontend]] — SPA, data flow, polling and sockets, UI states.
- [[Reliability Contract]] — the numbered rules every failure path must obey.
- [[Pipeline Integrity]] — one revision-bound execution contract; source lineage before paid media.
- [[Security and Multi-tenancy]] — who may read and write what.
- [[Observability]] — logs, events, traces, alerts.
- [[Canonical Execution Trace]] — production-run identity, deferred projections, recovery visibility and accounting isolation; implementation in progress.

## Redesign

- [[Implementation Handoff Execution]] — current WP0–WP10 ownership, dependencies and evidence.
- [[Redesign Shape]] · [[Execution Plan]] · [[Deletion Ledger]]
- [[Gate Flow Contract]] — one state object, one approve call, reads never mutate; why the gates stall today and the timing bounds they must meet.
- Work packages, each cold-developer ready: [[WP-1 Derived Status and Terminal Classes]] · [[WP-2 Configuration and Schema Hygiene]] · [[Sidecar Retirement]] (WP-3) · [[Durable State Migration]] (WP-4) · [[WP-5 Database Cleanup]] · [[WP-6 Edge - Auth, CDN, CSS]] · [[WP-7 Economy Consolidation]] · [[WP-8 Test Suite Rebuild]] · [[WP-9 Sound Handler]] · [[WP-10 Director Agents and Callsheet]] (exploration) · [[WP-11 Morpheus Assistant]] · [[WP-12 Production Readiness]] (the audit fixes, active)
- [[Project Status Derivation]] — the status function WP-1 implements.

## Runbooks

- [[Deploy]] · [[Environment Variables]] · [[Local Development]]
- [[Incident Playbook]] · [[Supabase Read-only Queries]] · [[Vendor Pin Bump]]
- [[Source Extent Repair]] — exact owner-approved coordinate corrections, atomic cloud checkpoint publication and fenced recovery.
- [[MS Executor Renewal]] — seven-day provider evidence, exact cloud proofs and operator renewal/reapproval.
- [[MS Executor Resource Amendment]] — explicit idle pre-media image-context bound changes with unchanged protocol and financial authority.

## Decisions

- [[ADR-001 Story Atom is the only story model]]
- [[ADR-002 Supabase is the only durable state]]
- [[ADR-003 Gateway reads, worker writes, no sidecar]]
- [[ADR-004 Verifiers are advisory]]
- [[ADR-005 Studio design is frozen]]
- [[ADR-006 Retire v5 authoring and the prompt library]]
- [[ADR-007 SpatialLang lane removed from Morpheus]]
- [[ADR-008 Timeline player is an editor transport]]
- [[ADR-009 Director agents steer prompts on the Morpheus side]]
- [[ADR-010 Morpheus edits Story Atom through the store]]
- [[ADR-011 One runtime architecture]]
- [[ADR-012 Comic panel and page direction]]
- [[ADR-013 Sequential Director production without creative budget plans]]
- [[ADR-014 Progressive Studio project journey]]
- [[ADR-015 Desktop Studio owns project execution]] — owner-directed migration
  of all project pages and execution to Electron; hosted auth/account/billing
  remain while the existing cloud path is retired in stages.

## Reports

- [[2026-09-15 PR 847 Consolidation]] - consolidated fixes, older PR disposition, and premerge evidence.
- [[2026-09-13 Production Readiness Assessment]] - preserved historical assessment; see its evidence cutoff.

- [[2026-09-11 Runtime Failure Audit]] — current revision/schema checks, unavailable
  provider responses blocking frames, asset-index evidence and repair acceptance criteria.

- [[MS Production Workflow Proof]] — installed main revisions, native Studio evidence, real provider results and remaining generated-story acceptance.
- [[MS Mobile Preview and Review Status]] — prepared mobile viewer wiring, original-source lookup and typed review display; live verification remains pending.

- [[MS Package Smoke Baseline Audit]] — isolated main-branch reproduction and
  structural proof for corrected frozen reference expectations and trace hashes.
- [[MS Deployment Readiness Instructions]] — runtime defaults, rollout flags,
  required live probe and bootstrap version-skew evidence.

- [[MS Handoff Takeover Audit]] - independent cross-repository audit, tested
  authoring/context fixes, cloud checkpoint evidence and remaining release gates.

- [[2026-09-03 Live Census]] — jobs, projects, failure classes on the day of the redesign.
- [[2026-09-03 Cleanup Report]] — what this session changed, verified how.
- [[2026-09-03 Live Canary]] — first production run after the cutover: seven stages at attempt 1, ledger reconciled.
- [[Financial Reconciliation]] — credit ratio, provider pricing, ledger invariants.
- [[2026-09-04 Live Sign-in and Supabase Sweep]] — Supabase healthy, gateway too slow to use; what the probe now checks.
- [[2026-09-04 Production Audit]] — full site review and codebase audit of `e677a398`: sign-in fragility, pricing drift, silent errors, latency, observability, cleanup. Fixes tracked in [[WP-12 Production Readiness]].

## Conventions

- One fact lives in one note; other notes link to it with double-bracket wikilinks.
- Code cites notes by path, e.g. `docs/01-architecture/Reliability Contract.md`.
- Frontmatter `updated:` is the date the note was last verified against code.
- `> [!todo]` marks a gap between design and code. `> [!danger]` marks a money
  or data-safety invariant.
