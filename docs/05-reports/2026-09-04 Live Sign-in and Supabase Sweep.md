---
aliases: [live sign-in proof 2026-09-04, supabase sweep 2026-09-04, workspace timeout 2026-09-04]
tags: [type/report, area/gateway, area/auth, area/supabase, project/morpheus-wire]
updated: 2026-09-04
---
# 2026-09-04 Live Sign-in and Supabase Sweep

The owner reported "Supabase is not connected to the website" after the
2026-09-04 deploys (#632 `ca8cc2e7`, #633 `8a7d50bd`). This note records
what was measured on the live site and in the production database, what the
cause was, and what now makes the check mechanical. Evidence for
[[Definition of Done]] § 3 and [[Deploy]] § Post-deploy probe.

## What was proven live (Playwright, test account from `.env.local`)

The repo's own live-stack smoke (`apps/morpheus-studio/e2e/smoke.spec.ts`)
against `https://app.morpheuswire.io`, credentials passed to the browser
process through its environment only:

| Step | Result |
|---|---|
| `/auth/config` → Supabase URL + anon key | 200 |
| `/auth/lookup` for the test email | 200, `hasAccount: true`, `role: super_admin` |
| Supabase password grant (browser → `supabase.co`) | 200, session stored (`sb-*-auth-token`) |
| Home renders, project directory loads | 115 project cards from `morpheuswire_projects` |
| Sign out | landing restored |
| **Open first project (Strangers in the Night)** | **"Workspace fetch timed out after 75s"** |

Timings for that run: email lookup → password field 14.4 s, sign-in → home
18.1 s, projects loaded 25.5 s, workspace open failed at 92.5 s. So Supabase
was connected throughout; the gateway was too slow to use.

## Supabase itself is healthy

Through the Supabase CLI (`supabase inspect db … --linked`, `supabase db
query … --linked`, project `ecemhjaqlfzbirxwtudc`) and the Auth admin API:

- Database 863 MB, index and table cache hit rate 1.00, WAL 352 MB, no
  long-running queries, no blocking, no exclusive locks, dead-row counts
  ordinary, 26 of 60 connections in use (7 PostgREST, 5 Storage, rest
  platform).
- Auth: 12 accounts, 11 confirmed, 0 banned, all `email` provider. 5 distinct
  project owners. Sessions in the last 30 days for 3 users; only the owner in
  the last 7 days. `auth.audit_log_entries` is empty (auditing is not
  retained), so failed-password attempts leave no server-side trail.
- **8 concurrent password grants** for the test account straight at Supabase
  Auth: 8 × 200, p50 545 ms, max 564 ms.
- **8 concurrent `/auth/lookup` calls through the gateway**: 8 × 200, **p50
  10.7 s**. Same instant, same Supabase. The slowness is ours.
- Web and worker logs: 0 `supabase_request_failed` in 4 000 web lines; the
  worker had one 409 on `morpheuswire_token_usage` (a *user* id written as
  `project_id`, rejected by the FK, so that cost row was lost) and one 502 on
  `/internal/extend-video`.
- Data hygiene, not outages: 58 062 `morpheuswire_token_usage` rows have
  `project_id` NULL (FK is `ON DELETE SET NULL`; 59 in the last 24 h, all
  `xai` chat calls). 144 of 320 projects have `owner_user_id` NULL. Neither
  affects sign-in.
- `morpheuswire_client_errors` (7 days): 16 rows, none auth-related. Three
  "Could not open workspace / timed out after 75s" at 01:23, 01:27, 01:32 UTC
  (before today's deploys) and five "Failed to fetch dynamically imported
  module LandingPage-*.js" at 04:05 UTC, which is a tab holding the previous
  bundle across the deploy.

## Cause: the gateway starves itself on graph opens

`railway logs --service web`, 4 000 lines: 141 `event_loop_stall` events;
124 in sidecar runtimes (`runtime/blocking_call_on_loop`), 13
`web-gateway/blocking_call_on_loop`, 4 `web-gateway/gil_held_by_thread`. The
sampled frames all end in the same place:

```
resolver.resolve_bindings → binding_requirements → graph_recovery.recover_v2_requirements
  → authored_frame_facts → open_story_atom_graph → load_production_state / load_project_graph
```

`authored_frame_facts` (PR #626, 2026-09-03) opens the Story Atom handle for
**every clip package** while the planner resolves bindings. `load_project_graph`
was already reused inside `story_atom_graph_read_scope()`, but
`StoryAtomGraph.open` also walks the sandbox directory, parses the multi-MB
`production_state.json` and reconciles dialogue audits on each call. One
status derivation therefore reopened the handle ~30 times; the projects
directory does that per card (`bridge_list_projects_summary_timeout` at 4 s
fired on every page), the workspace snapshot does it again, and the same
plan runs in each running sidecar. Threads doing that hold the GIL, so even
`/version` answered in 5–6 s and `/auth/lookup` in 10–13 s.

## Fixes (PR after #633)

1. `open_story_atom_graph` returns the same handle for the same project while
   a read scope is active (`pipeline/storyatom/graph_handle.py`); outside a
   scope every call is fresh. `plan_packages` and `derive_storyatom_status`
   each run under one scope, so every caller (gateway card, workspace
   snapshot, sidecar, worker) gets one open per plan. Test:
   `tests/test_storyatom_graph_read_scope.py::test_the_handle_is_opened_once_per_read_scope`.
   Measured on the scratch copy of Strangers in the Night, one
   `derive_storyatom_status` (what each project card and workspace open runs):

   | | handle opens | seconds | status |
   |---|---|---|---|
   | before | 87 | 7.3 | `video_review`, 92 |
   | after | 1 | 1.55 | `video_review`, 92 |
   The probe's stall scan (2 000 lines, 79 `web-gateway` events) also named
   two blockers on the gateway loop itself, both fixed in the same PR:
   `user_project_dir` called `Path.resolve()` (a stat per path component on
   the projects volume) for every card and media URL — now a lexical
   single-segment check (`tests/test_gateway_user_project_dir.py`); and
   `select_rows` decoded multi-hundred-KB project-asset pages on the loop
   under the signed-URL route — responses ≥ 128 KB now decode in a worker
   thread (`persistence/client.py::_decode_json`).
2. The loop watchdog keeps the outermost repo frames as well as the innermost
   (`core/loop_watchdog.py::_repo_frames`), so the next report names the route
   that paid for the block, not only the leaf.
3. The live-stack smoke is current again (`form` "Sign in" button, loader
   `data-morpheus-app-rendered` instead of `text=Workspace`, the export
   wizard looked for inside a workspace) and waits the Studio's own 75 s.
4. `scripts/post_deploy_probe.py`: gateway latency budget, `event_loop_stall`
   scan by service and diagnosis with top frames, Playwright live sign-in and
   workspace open. Required by [[Definition of Done]], [[Deploy]] and
   `AGENTS.md` rule 6 before a deploy is called done.

## After the deploy (PR #634 → `e677a398`, web and worker `SUCCESS` 04:55 UTC)

`python scripts/post_deploy_probe.py --samples 5 --lines 800` → **PASS**.

| Check | Before (deploy `8a7d50bd`) | After (`e677a398`) |
|---|---|---|
| `/ready` p95 | 3.8 s first sample; probe p95 21.6 s | 830 ms |
| `/version` p95 | 5–6 s | 578 ms |
| `/auth/config` p95 | 2.4 s | 583 ms |
| `/auth/lookup` p95 | 10–13 s (8 concurrent: p50 10.7 s) | 675 ms |
| `event_loop_stall` in the scanned window | 205 in 2 000 lines, 74 `web-gateway` | **0** in 423 fresh lines |
| Playwright live smoke | login ok; **workspace open timed out at 75 s** | login 24.7 s, workspace open 24.8 s, agent panel 36.6 s: **3 passed** |
| Standalone proof script, first project open | failed at 92.5 s | loading splash gone at **7.3 s**, agent panel visible |

Same Supabase, same data, same account; the only change is the gateway no
longer starving its own loop.

## Open
- The worker's `token_usage` insert that carried a user id as `project_id`
  (one lost cost row) needs its call site found.
- `owner_user_id` NULL on 144 projects and the 58k unattributed
  `token_usage` rows belong to [[WP-5 Database Cleanup]].
