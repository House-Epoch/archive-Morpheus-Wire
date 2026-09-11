---
aliases: [execution plan, work packages, roadmap]
tags: [type/plan, project/morpheus-wire, status/active]
updated: 2026-09-04
---
# Execution Plan

Ordered work packages from the as-built system to the [[Redesign Shape]].
Each has a scope, the files it touches, and an acceptance test that is a fact,
not a feeling. WP-0 was executed on 2026-09-03. Every other package has its
own implementation note (linked in the table) with named files, functions,
SQL and verification steps, written to be picked up cold.

| WP | Name | Status |
|---|---|---|
| 0 | Clean cutover: remove v5, ensemble, orchestrator, spatial, dead frontend, old docs | **done 2026-09-03** — [[Deletion Ledger]], [[2026-09-03 Cleanup Report]] |
| 1 | Derived project status + terminal-class hygiene — [[WP-1 Derived Status and Terminal Classes]]; the gate-to-gate behaviour it enables is [[Gate Flow Contract]] | next |
| 2 | Configuration and schema hygiene — [[WP-2 Configuration and Schema Hygiene]] | next |
| 3 | Sidecar retirement — [[Sidecar Retirement]]; approve endpoint and realtime push per [[Gate Flow Contract]] | after 1 |
| 4 | Durable state migration — [[Durable State Migration]] | with 3 |
| 5 | Database cleanup — [[WP-5 Database Cleanup]] | after 4 |
| 6 | Edge: local JWT verification, CDN, CSS split — [[WP-6 Edge - Auth, CDN, CSS]] | any time |
| 7 | Economy consolidation — [[WP-7 Economy Consolidation]] | after 5 |
| 8 | Test suite rebuild on Story Atom fixtures — [[WP-8 Test Suite Rebuild]] | **done 2026-09-03** — CI green on `main`; coverage keeps growing with every package |
| 9 | Sound leaf handler — [[WP-9 Sound Handler]] | later |
| 10 | Director agents (frame, clip) and callsheet — [[WP-10 Director Agents and Callsheet]] | exploration; comics: [[ADR-012 Comic panel and page direction]] |
| 11 | Morpheus assistant: story edits through the store, media jobs, swap, upload commit form, vision review — [[WP-11 Morpheus Assistant]] | next, after [[Sidecar Retirement]] step 4 |
| 12 | Production readiness: the fixes for [[2026-09-04 Production Audit]] (silent logout, verified data-integrity bugs, job payload and approval durability, pricing truth, one graph open per request, truthful readiness and alerts, pipeline money safety, front-end resilience, observability floor, cleanup) — [[WP-12 Production Readiness]] | **active 2026-09-04**; parts A–C before any other package, the rest interleave |

## WP-1 Derived status and terminal classes

Scope: `web/workspace_progress_storyatom.py` becomes the only writer of
`user_projects.status` / `current_gate`; delete the other assignments
(`web/workspace_phase_status.py` fallbacks, worker listing sync); add the
worker-loop assertion sweep; add `scripts/rederive_project_status.py`;
`_classify_failure_cause` never returns blank/unknown (fallback class
`retry_transient` with excerpt when the excerpt matches a transport signature,
else `needs_input` with the excerpt as the message).
Acceptance: `count(generating_*)` = distinct projects with a non-terminal job,
continuously; zero blank causes in 7 days of new error rows.
Detail: [[Project Status Derivation]].

## WP-2 Configuration and schema hygiene

Scope: delete dead env vars from Dockerfile, `.env.example`, `bin/start-service.sh`
and Railway (list in [[Environment Variables]] § "Flags being retired");
remove the `SCREENWIRE_*` aliases and the `MORPHEUSWIRE_SUPABASE_*` duplicates
from code and Railway; delete `supabase/schema.sql`; set `config.toml`
storage limit to 512 MiB; add a CI job running `supabase db reset` over the
migration chain plus `supabase test db`; make `pip-audit` blocking once clean.
Acceptance: `railway variables` shows no retired name; CI has a green
`database` job; `grep -r SCREENWIRE_ .` returns nothing outside git history.

## WP-3 Sidecar retirement

Scope and order: [[Sidecar Retirement]] steps 1–10.
Acceptance: two web replicas serve one project with zero 5xx; no
`backend_spawned` log line after cutover; open-project p95 < 800 ms.

## WP-4 Durable state migration

Scope: the table in [[Durable State Migration]]; the `store.db` wave-boundary
snapshot; `payload.checkpoint`; `morpheuswire_write_leases`; asset-index
pointers written before local unlink everywhere (grep `unlink(` in
`persistence/assets/core.py` and the worker).
Acceptance: the three verification scenarios in that note pass in a canary.

## WP-5 Database cleanup

Scope: one migration dropping the 13 orphan ledger tables and 5 stage-lease
RPCs, the 24 `screenwire_*` views (after rewriting `is_screenwire_*` helpers
against base tables and renaming them `is_morpheuswire_*`), `job_queue` and
its RPCs, `morpheuswire_charge_rates_v0_stub`,
`screenwire_pipeline_phase_renumber_backup`, `public.projects`,
`public.project_assets`; a trigger keeping `morpheuswire_projects` in sync
with `user_projects`; a `DEFERRABLE` FK check.
Acceptance: `supabase db reset` green; every RLS policy references a base
table; no view grants to `authenticated`.

## WP-6 Edge

Scope: JWKS-based JWT verification with GoTrue fallback for revocation-
sensitive routes; Cloudflare (or Railway edge) in front of `app.morpheuswire.io`
caching `/assets/*`; split `App.css` per lazy surface; move `public/` demo
media to Storage.
Acceptance: zero `503 auth_backend_transient` in 7 days; shell TTFB < 100 ms
from the edge; Lighthouse first contentful paint improves with identical
screenshots (pixel diff).

## WP-7 Economy consolidation

Scope: one overdraft floor (`resolve_overdraft_floor(tier)`) used by the RPCs,
the schema check and Python; retire `morpheuswire_credit_holds` from the LLM
path in favour of post-paid meters; flip `core/cost_router.py` to
`morpheuswire_charge_rates` once the operator table is populated and audited.
Acceptance: a trial wallet cannot go below its tier floor in a live test;
ledger control totals equal across a full canary.

## WP-8 Test suite rebuild

Scope: the 2026-09-03 cutover deleted or pruned tests that pinned removed
code. Rebuild coverage on the frozen Story Atom fixtures
(`tests/fixtures/storyatom_package_smoke/*`): worker classification, status
derivation, spend authorization, media tool stamping, gateway tenancy (410 on
archived, 404 on foreign), the Morpheus tool surface
(`pipeline/llm/project_tools.py`) against a fixture graph.
Acceptance: every module in `pipeline/storyatom`, `pipeline/media`,
`pipeline/llm`, `web/routes` has at least one test importing it; backend CI
green on `main`.

## WP-9 Sound

Scope: bind `sound_<picture>.prompt` to an audio handler; add the `sound`
stage to the spend plan and export mux.
Acceptance: a canary exports with generated ambience and billed audio items.

## WP-10 Director agents and callsheet

Scope: two Grok 4.3 calls inside the media loop, `frame_director_agent` and
`clip_director_agent`, that read Story Atom fields, the last rendered unit and
a callsheet of every rendered frame, and steer the prompt about to ship: the
first frame renders as authored, every later frame gets a corrected,
validated prompt with optional director-chosen prior frames; clips get one
validated prompt under the 4096-character cap. No regenerations. Read-only
over Story Atom; recorded in `production_state` and the ledger; advisory and
fail-open.
Acceptance: renders equal authorized items, every quoted dialogue line
survives verbatim, flags off is byte-identical to `main`.
Detail: [[WP-10 Director Agents and Callsheet]] (exploration-grade handoff,
2026-09-03; not sequenced until the canary cost is measured). Decision: [[ADR-009 Director agents steer prompts on the Morpheus side]].

## Tracking and completion

Progress is ticked in the [[Developer Checklist]]; a package is complete only
when it meets the [[Definition of Done]] (local proof, CI, live canary with
recorded evidence, vault updated, boundaries respected).

## Sequencing rule

Never mix a money or schema change with a cleanup change in one PR. Every WP
lands behind CI on its own branch and is proved by a canary on production
before the next starts.

Related: [[Redesign Shape]] · [[Deletion Ledger]] · [[2026-09-03 Cleanup Report]]
