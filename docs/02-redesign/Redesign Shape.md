---
aliases: [redesign, target design, what changes]
tags: [type/architecture, project/morpheus-wire, status/active]
updated: 2026-09-03
---
# Redesign Shape

What changes from the as-built system, what stays, and why. The execution
order with acceptance criteria is in [[Execution Plan]].

> [!abstract] The one-line diagnosis
> The as-built system treated "the project" as **a folder on one pod plus a
> second graph**. Every recurring fault class (retry screens, stuck
> `generating_*`, vanished media, wedged gates, worker/web disagreement) is a
> consequence of that model. The redesign makes the project **a set of rows and
> objects in Supabase plus one Story Atom graph**, and makes every process
> stateless with respect to it.

## What goes

| As built | Replaced by | Status |
|---|---|---|
| v5 `NarrativeGraphV5`, `translate`, v3 `GraphStore`, the ensemble authoring engine, the Stage 0–7 orchestrator, the prompt library for those agents | Story Atom graph read through `graph_handle`; production state keyed by cid | **removed 2026-09-03** (see [[Deletion Ledger]]) |
| SpatialLang / native3d previz lane (default off) | descriptive multi-view location grids only | **removed 2026-09-03** |
| Per-project sidecar process spawned by the gateway; proxy 502/503/504 | gateway-native routers; chat as a bounded request; renders as jobs | designed, WP-3 ([[Sidecar Retirement]]) |
| Pod-disk facts: gate approvals, spend vouchers, checkpoint receipts, write leases, media revisions | Supabase rows and objects | designed, WP-4 ([[Durable State Migration]]) |
| Cached `user_projects.status` written by whoever looked last | derived from jobs + production state + approvals on every read | designed, WP-1 ([[Project Status Derivation]]) |
| GoTrue round trip per request → `503 Retry-After` | local JWKS verification | WP-6 |
| Two workspace refresh channels (poll + poll-and-push socket) | one Postgres-change-fed socket, polling only as fallback at idle cadence | WP-3 |
| "unknown" / blank failure causes | three terminal classes, excerpt persisted | WP-1 |
| 13 orphan ledger tables, 24 `screenwire_*` views, `job_queue`, stubs | dropped | WP-5 |
| Three disagreeing overdraft floors, two hold models | one `resolve_overdraft_floor(tier)`, post-paid everywhere | WP-7 |
| 1.2 GB of repo snapshots, dev logs, artifacts, 283 untracked docs | this vault | **removed 2026-09-03** |

## What stays (do not rebuild)

- The Studio's visual design, layout and copy ([[ADR-005 Studio design is frozen]]).
- Supabase Auth, Postgres, Storage; the jobs table as the only queue; the
  claim RPC with the project fence; the worker's classifier and repair sweeps.
- Spend authorization, per-item post-paid billing, the immutable ledger, Stripe.
- Story Atom as the vendored subprocess with the single pin file.
- The media handlers and their model routes; export bundles. The planned
  director layer ([[ADR-009 Director agents steer prompts on the Morpheus side]], WP-10)
  sits in front of the handlers and does not change them.
- The admin console.

## The target request paths

**Open a project** — gateway reads `user_projects` + `morpheuswire_pipeline_jobs`
+ production state (Storage object, cached 20 s) → derives status → returns the
workspace with signed URLs. No process spawn, no hydration of a folder, p95
under 800 ms.

**Approve a gate** — gateway writes the approval row and the spend
authorization for the next stage, enqueues the job, returns the derived
status. The worker claims within one poll (2 s).

**Run a stage** — worker hydrates only what the stage needs from Storage, runs
Story Atom, renders under the authorization, stamps and uploads each item as
it lands, completes when durable facts say so. A pod death costs at most one
wave's authored delta (WP-4 reduces that to one wave boundary).

**Edit through Morpheus** — gateway-hosted chat turn with Story Atom-native
tools (`pipeline/llm/project_tools.py`): text edits apply immediately with a
read-after-write receipt; renders are priced with `plan_preview`, approved,
then executed by the same spend-gated renderer as the pipeline.

**Deliver media** — browser → signed URL → Supabase CDN. Static shell via an
edge CDN in front of Railway.

## Non-goals of this redesign

Sound leaf rendering (WP-9), multi-frame reference-to-video experiments, the
360° location lane, and any pricing change. They are listed so they are not
mistaken for gaps.

Related: [[Architecture Shape]] · [[Execution Plan]] · [[Deletion Ledger]]
