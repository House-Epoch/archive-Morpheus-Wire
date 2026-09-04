---
aliases: [developer checklist, work checklist, progress tracker]
tags: [type/checklist, project/morpheus-wire, status/active]
updated: 2026-09-03
---
# Developer Checklist

Tick a box only when the fact next to it is true and the evidence is in the
PR ([[Definition of Done]]). Each section mirrors its work-package note; the
note is the specification, this page is the tracker. Keep the `Status` lines
current — they are what the next person reads first.

## Before any work package

- [x] `tests/conftest.py` is present and `tests/test_conftest_guard.py` passes
- [ ] The branch is cut from current `main`; the PR title names one work package
- [ ] The WP note has been read end to end and its acceptance facts copied into the PR description as unchecked boxes

## WP-0 Clean cutover — Status: **done 2026-09-03**, [PR #626](https://github.com/houseepoch/morpheuse-wire/pull/626)

- [x] v3/v5 graph packages, ensemble engine, orchestrator, spatial lane, prompt library removed
- [x] Story Atom-native chat tools; correlation helpers moved; models moved
- [x] Frontend dead code, 42 UI primitives, 31 npm deps removed; lint clean
- [x] Vault written; old docs removed; code citations rewritten
- [x] All live modules import; frontend tsc/eslint/vitest/build green; backend 0 new failures
- [x] Follow-up sweep: last `narrative_graph*.json` readers and the graph-source policy removed (image tagger, admin metrics, demo, schema route, chat coordination, sidecar bootstrap) — [[Deletion Ledger]] § Follow-up sweep
- [ ] Migration `20260903090000_archive_v5_projects.sql` applied to production (owner: no CLI login or DB password on the dev machine)
- [ ] Migration `20260903170000_morpheuswire_agent_plan_commits.sql` applied to production (Morpheus plan commits fail closed until then)
- [x] PR #626 merged 2026-09-03 15:59 UTC (`cacd8d46`); both Railway services `SUCCESS`, `/ready` 200, `/version` commit and pin match
- [ ] Production test junk removed (cleanup SQL in [[2026-09-03 Cleanup Report]]) — owner's call
- [x] First live canary after deploy: outline → references → script → frames → video → export, attempt 1 throughout — [[2026-09-03 Live Canary]]
- [x] Post-deploy probe exists and is required by [[Definition of Done]] and [[Deploy]]: `scripts/post_deploy_probe.py` (gateway latency, `event_loop_stall` scan, Playwright live sign-in + workspace open) — added after the 2026-09-04 workspace timeouts, [[2026-09-04 Live Sign-in and Supabase Sweep]]
- [ ] Every deploy note from 2026-09-04 on quotes `output/post_deploy_probe.json`

## WP-1 Derived status and terminal classes — Status: not started · [[WP-1 Derived Status and Terminal Classes]]

- [ ] `pipeline/storyatom/status.py` with `ProjectStatus` / `PipelineState` and `derive_project_status(project_dir, approvals=…, jobs=…)`
- [ ] `persistence/projects.write_derived_status` is the only writer; gateway checkpoint patch and worker listing sync route through it; `_project_phase_status` deleted
- [ ] Derivation called after every job transition, gate approval, reference upload, cancel
- [ ] `_classify_failure_cause` fallback: never blank/unknown; `payload.terminal_class` persisted on every error row
- [ ] Worker sweep `repair_stale_status_labels` every 60 s; event registered
- [ ] `scripts/rederive_project_status.py --dry-run` reviewed, then `--apply` run once (expected ≈68 rows)
- [ ] `tests/test_project_status_derivation.py` covers every ladder position, failure card, archived, sweep
- [ ] **Acceptance:** `count(generating_*) == distinct projects with a non-terminal job`, checked continuously; 0 blank causes in 7 days
- [ ] Vault: [[Project Status Derivation]] and [[Worker and Job Lifecycle]] todos closed

## WP-2 Configuration and schema hygiene — Status: in progress (D.2 dead report generators done 2026-09-03, PR #629) · [[WP-2 Configuration and Schema Hygiene]]

- [ ] `core/settings.py` typed dataclass; worker, gateway, sidecar, persistence client, economy, storage_policy migrated to `settings()`
- [ ] Alias readers deleted (`SCREENWIRE_*`, `MORPHEUSWIRE_SUPABASE_*`) in code, `bin/`, Dockerfile; `tests/test_no_legacy_env_names.py` passes
- [ ] Retired flags removed from Dockerfile ENV, CI env, `.env.example`; `railway variables delete` run on both services (list in [[Environment Variables]])
- [ ] `supabase/schema.sql` deleted; `config.toml` storage limit 512 MiB
- [ ] CI `database` job (`supabase db reset` + `supabase test db`) green; `backend` depends on it
- [ ] `pip-audit` blocking (no `continue-on-error`)
- [ ] Clip-dialogue helpers renamed into `pipeline/media/`; `import_all` and video tests green
- [x] Dead report generator and `docs/tests` fallback removed from the worker — [PR #629](https://github.com/houseepoch/morpheuse-wire/pull/629), [[Deletion Ledger]] § WP-2 D.2
- [ ] **Acceptance:** no retired or alias name in `railway variables --json` on either service; `import_all` 0 failures

## WP-3 Sidecar retirement — Status: not started · [[Sidecar Retirement]] · [[Gate Flow Contract]]

- [ ] Route inventory confirmed against `web/routes/*` (step 1)
- [ ] Read routes moved to gateway routers; no folder hydration on any read (step 2)
- [ ] Approval + enqueue on the gateway: `POST /bridge/projects/{id}/gates/{gate}` with idempotency key; `_continue_workflow_gate`, `_gate_approve_response`, `_ensure_pipeline_catchup*` deleted (step 3)
- [ ] Chat as a bounded gateway request; renders enqueue `media_tool` jobs (steps 4–5)
- [ ] Uploads and exports gateway-native (steps 6–7)
- [ ] Realtime feed from Postgres changes; Studio socket URL unchanged; polling at idle cadence when socket healthy (step 8)
- [ ] Worker internal generation in-process; `/internal/*` hop gone from the worker (step 9)
- [ ] `web/sidecar*.py`, `web/proxy.py`, `RuntimeManager`, `resolve_project_dir(project_id)` without owner, `MORPHEUSWIRE_RUNTIME_*`, `/runtime` Vite proxy deleted (step 10)
- [ ] **Acceptance:** two web replicas serve one project with 0 × 5xx; no `backend_spawned` in logs; open-project p95 < 800 ms cold; gate flips without reload in a six-gate canary with 0 × 409

## WP-4 Durable state migration — Status: not started · [[Durable State Migration]]

- [ ] Gate approvals read from `morpheuswire_approval_events` / `*_approved_at` only
- [ ] Spend vouchers are the authorization rows; `reports/media_spend_*` files no longer written or read
- [ ] Production state written by the fence owner only; gateway reads through a 20 s cache
- [ ] `store.db` snapshot uploaded at every wave boundary; `payload.checkpoint` carries wave suffix and attempt
- [ ] `morpheuswire_write_leases` table replaces the in-memory lease dict
- [ ] Media revisions and style branches as Storage objects + rows; operator-upload lock as a production-state field
- [ ] `grep -rn "project_dir /" web/` reviewed; every remaining hit is a cache rebuildable from Supabase
- [ ] **Acceptance:** pod killed mid-stage → rescued job resumes at the same wave suffix, final cid count equals expected, no duplicate provider calls; two replicas agree within 1 s; deleting `/data/projects` on a web pod breaks no read

## WP-5 Database cleanup — Status: not started · [[WP-5 Database Cleanup]]

- [ ] Pre-flight queries run and pasted into the PR (policies, grants, row counts, code grep)
- [ ] Migration 1: `is_screenwire_*` helpers query base tables; storage policies still pass
- [ ] Point-in-time restore id recorded, then Migration 2: eleven ledger tables, five stage RPCs, `job_queue` + RPCs, stubs, backups, showcase tables, all `screenwire_*` views dropped
- [ ] Migration 3: `user_projects` → `morpheuswire_projects` mirror trigger + one-time backfill; `ensure_project` no longer upserts the mirror
- [ ] **Acceptance:** `supabase db reset` and `supabase test db` green; 0 policies referencing `screenwire_%`; 0 views named `screenwire_%`; canary create → outline → references with no `23503`

## WP-6 Edge — Status: not started · [[WP-6 Edge - Auth, CDN, CSS]]

- [ ] A: `web/auth_jwt.py` verifier (JWKS + HS256 fallback); GoTrue only on revocation-sensitive routes; `tests/test_auth_jwt.py`
- [ ] A **Acceptance:** 0 `supabase_auth_transient` events in 7 days
- [ ] B: Cloudflare in front of `app.morpheuswire.io` with the cache/bypass rules; `CF-Connecting-IP` honoured behind `MORPHEUSWIRE_TRUSTED_PROXY`
- [ ] B **Acceptance:** shell TTFB < 100 ms from a cold region; `/assets/*` `cf-cache-status: HIT`
- [ ] C: `scripts/split_app_css.py`; per-surface CSS imported from lazy entries; static media hashed
- [ ] C **Acceptance:** landing CSS < 150 KB; screenshots pixel-identical at three viewports; concatenated CSS equals the original

## WP-7 Economy consolidation — Status: not started · [[WP-7 Economy Consolidation]]

- [ ] A: `morpheuswire_overdraft_floor(p_user_id)` via `resolve_overdraft_floor(tier)`; RPCs updated; Python floor reads the tier; env override removed
- [ ] A **Acceptance:** trial wallet cannot settle below 0; PAYG below 20 (live canary account)
- [ ] B: no code path creates a hold; `scripts/drain_credit_holds.py --dry-run` reviewed, `--apply` run, ledger rows written; 30 days with 0 inserts; table and RPC dropped
- [ ] C: charge-rate table seeded from `core/financials.py`; 7 days of `cost_router_shadow_diff = 0`; authority flipped by env
- [ ] **Acceptance:** control totals equal across a full canary; wallet balances reconcile to the ledger for every user

## WP-8 Test suite rebuild — Status: **done 2026-09-03**, [PR #626](https://github.com/houseepoch/morpheuse-wire/pull/626) · [[WP-8 Test Suite Rebuild]]

- [x] `tests/test_conftest_guard.py` and the httpx transport guard in `conftest.py`
- [x] `tests/support/storyatom_project.py` builder
- [x] 29 initial failures triaged per the table (fixed, re-blessed, or deleted with reason)
- [x] The ten behaviour suites written (tenancy, derived status, classifier, spend, media tools, Morpheus tools, export, worker bridge, persistence, frontend e2e)
- [x] `scripts/ci_compare_failures.py` + empty `tests/baseline_failures.txt`; CI fails on any new failure and on a missing conftest
- [x] Every module in `pipeline/storyatom`, `pipeline/media`, `pipeline/llm`, `web/routes` imported by `tests/test_wp8_module_imports.py`
- [x] **External acceptance:** backend CI green on the PR head `5d9e55d3` (15 m 54 s) and on `main` at `cacd8d46` (2026-09-03 15:59 UTC run)

## WP-9 Sound — Status: not started · [[WP-9 Sound Handler]]

- [ ] `pipeline/handlers/sound_ambience.py` + model route + registry entry
- [ ] `stamp_audio` / `audio_available` in production state; `audio_clip` asset kind
- [ ] `MediaStage` gains `sound`; `paid_stages_for_job("video_generation")` includes it for film; charge slot and model cost recorded with source URL
- [ ] `pipeline/media/sound_workflow.py` under the same spend gate as clips
- [ ] Export mux with per-clip padding; loudness normalization advisory
- [ ] **Acceptance:** film canary MP4 has an audio stream; one `audio_clip` row per clip; charges match the ledger; comic canary bills nothing for the stage; re-run renders nothing

## WP-10 Director agents and callsheet — Status: exploration, not started · [[WP-10 Director Agents and Callsheet]]

- [ ] `director.frame` / `director.clip` task routes on the specialist seat; `grok-4.3` confirmed to accept image parts with one call
- [ ] `enveloped_instruction(..., details_override=)` puts the director's prompt in the details slot inside the same style/preset envelope; empty override byte-identical
- [ ] Planner orders frames within a container by `delivery_order`; `StoryAtomGraph.frames_for_scene`
- [ ] `pipeline/media/callsheet.py`: frame-id-chipped contact sheets + legend under `reports/callsheet/`, PDF registered as `report_kind="callsheet"`; never under `frames/`, never in a provider request
- [ ] `pipeline/media/frame_director.py` inserted at the frame seam behind `MORPHEUSWIRE_FRAME_DIRECTOR`; first frame untouched; validator (ids, shot line, cap); `FrameInput.prior_frames_allowed`; stamps with authored and submitted prompt; four events
- [ ] `extract_last_frame` on `media/ffmpeg_runner`; `clip_plan.previous_clip`
- [ ] `pipeline/media/clip_director.py` inserted at the clip seam behind `MORPHEUSWIRE_CLIP_DIRECTOR`; mechanical validator (quoted lines verbatim, `t=` markers monotonic, duration, cap); stamps and four events
- [ ] Flags in worker child env, `.env.example`, [[Environment Variables]]; [[Media Layer]] director paragraph
- [ ] **Acceptance:** film canary: image renders == authorized frame items; every clip prompt <= 4096 chars with all quoted lines; flags off byte-identical to `main`; comic canary runs neither director; director LLM cost per unit recorded in the PR
- [ ] Vault: WP note `status:` → `active` when the frame director lands; [[Execution Plan]] row sequenced once the canary cost is known

## Closing a work package

- [ ] Every box above ticked with evidence linked from the PR
- [ ] WP note `status:` set to `done` with the date and PR number; the [[Execution Plan]] table updated
- [ ] Any code comment or note that described the old behaviour updated in the same PR
- [ ] Canary results appended to the WP note under a `## Proof` heading
