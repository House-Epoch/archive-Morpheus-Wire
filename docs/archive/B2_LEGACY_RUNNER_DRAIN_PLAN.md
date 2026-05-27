# B.2 — `pipeline/legacy_runner.py` Drain Plan

**Date:** 2026-05-26
**Source file:** `pipeline/legacy_runner.py` (4,121 lines, 122 top-level declarations)
**Goal (from `docs/CLEANUP_PLAN.md` §B.2):** file deleted; `pipeline/orchestrator.py` owns everything.
**Constraint (from plan):** *"High coordination risk — must be slice-by-slice, each slice verified with the smoke harness."*

This document is the **slicing plan**. The actual drain happens in subsequent
small PRs, each landing one slice + its smoke-verification result.

---

## 1. Why this needs its own plan

Checklist 5.6j/5.6k said "delete `run_pipeline.py`." The root file is already
gone — what's left in `legacy_runner.py` is the still-resident set of helpers,
phase drivers, CLI shell, and process-management code that were too coupled
to drain in one slice. Survey at HEAD:

| Cluster | Lines | Top-level decls | Inside-file callsite weight |
|---|---:|---:|---|
| Process mgmt + signal handlers | 117–249 | 4 | low — utility |
| Logging helpers + progress markers | 287–388 | 11 | very high — 184 internal calls |
| Subprocess streaming | 388–602 | 2 | low — phase-internal |
| Timer class | 604–625 | 1 class | high — every phase wraps in it |
| Server start/stop | 627–732 | 4 | medium — invoked by `main` + a few phases |
| Manifest read/write/advance | 733–807 | 5 | high — every phase reads/writes |
| Project reporting/cover wiring | 808–870 | 5 | medium |
| Context seed + graph validation | 872–1010 | 3 | medium |
| `run_agent` / agent cache | 1011–1230 | 4 | very high — the agent invocation surface |
| Manifest queue + dedup | 1232–1310 | 2 | medium |
| `verify_files` / regen helpers | 1311–1326 | 2 | low |
| Quality gates (phase 1–5) + runner | 1326–1492 | 8 | high — per phase |
| Resume detection / prerequisites | 1492–1530 | 2 | high — startup |
| Phase reuse + creative-output assembly | 1530–1690 | 3 | high — phase startup |
| **Phase 1–5 drivers** | 1689–3197 | ~15 | the bulk; each already has a peer in `pipeline.phases.*` |
| Per-phase context wirings (phase 6 subgroups) | 3228–3546 | ~25 | already mostly delegated; mostly callback wiring |
| Phase 6 driver context construction | 3531–3679 | 2 | medium |
| Phase 7 export | 3679–3719 | 1 | low |
| `print_summary` | 3721–3760 | 1 | low |
| `parse_args` + `main()` | 3763–4121 | 2 | the entrypoint |

**External Python importers:** 7 modules
- `web/workspace_phase_status.py`
- `web/sidecar_app.py` (comment-only mentions)
- `tests/test_pipeline_architecture_contract.py`
- `tests/test_phase6_video_extension.py`
- `tests/test_scene_beat_compatibility_allowlist.py`
- `pipeline/phase5_frame_worker.py`
- `workers/supabase_pipeline_worker.py` (comment-only mentions)

Per a grep at HEAD, **no module actually `from pipeline.legacy_runner import X`** — most external mentions are docstrings/comments describing behavior. That means drains don't have to maintain a re-export shim; they can move outright.

---

## 2. Slicing strategy

Each slice is one PR. Each PR must end with:

1. `pytest tests/test_module_boundaries.py tests/test_event_name_registry.py tests/test_env_compat.py tests/test_cost_tracking.py -q` → all pass.
2. `pytest -q --ignore=tests/projects` → no new failures (the pre-existing `test_scene_beat_compatibility_allowlist` failure stays as-is).
3. **Smoke verification** — at minimum a Python `pipeline.orchestrator` dry-run import + `--help`; ideally `scripts/test_harness.py --smoke` if the harness is wired up in dev. *(B.2 cannot regress production behavior; we are not allowed to land a slice that only "compiles" — it must demonstrate the pipeline shell still functions.)*
4. `pipeline/legacy_runner.py` shrinks by the slice's byte count; the moved code lives under `pipeline/runtime/<module>.py` (new package) or an existing peer module if one already owns the concept (e.g. `pipeline.phases.phase_X_*`).

### Recommended slice order

Lowest-risk first; each slice unblocks the next:

| # | Slice | Target | Approx size | Risk |
|---|---|---|---:|---|
| **1** | Process mgmt + signal handlers (`_register_proc`, `_unregister_proc`, `_shutdown_handler`, `_with_repo_pythonpath`) | `pipeline/runtime/processes.py` | ~130 lines moved | low |
| **2** | Color constants + log helpers (`log`, `log_header`, `log_ok`, `log_warn`, `log_err`, `fail`, `emit_substage`, `emit_checkpoint`, `live_log`, `_phase_label`, `_format_eta`, `_progress_eta_suffix`) | `pipeline/runtime/log.py` | ~100 lines moved, ~180 internal callsites repointed | medium (volume) |
| **3** | Subprocess streaming (`_stream_subprocess_windows`, `_stream_subprocess`) | `pipeline/runtime/streaming.py` | ~210 lines moved | low — leaf utilities |
| **4** | Timer class | `pipeline/runtime/timer.py` | ~25 lines moved, ~10 internal callsites repointed | low |
| **5** | Server start/stop (`start_server`, `_server_already_running`, `wait_for_server`, `stop_server`) | `pipeline/runtime/server.py` | ~100 lines moved | medium — touches subprocess lifecycle |
| **6** | Manifest read/write/advance helpers (`read_manifest`, `write_manifest`, `block_phase`, `advance_phase`, `mark_project_complete`, `save_phase_report`, plus `_manifest_runtime_context`) | `pipeline.manifest_runtime` already exists; extract and re-route through it | ~70 lines moved + many internal callsite repoints | medium-high — every phase touches |
| **7** | Quality gates (`verify_files`, `quality_gate_phase_1..5`, `run_quality_gate`, `_phase2_node_rep_json_issues`, helpers) | `pipeline/quality_gates.py` already exists; merge | ~200 lines moved | medium — coupled to manifest read |
| **8** | Resume + prerequisite helpers (`detect_resume_phase`, `verify_prerequisites`, `_dedupe_issues`, `_phase_reuse_status`, `_assemble_creative_output_from_drafts`) | `pipeline.phase_reuse` already exists; merge | ~180 lines moved | medium — phase startup |
| **9** | Context seed / graph validation (`build_context_seed`, `_validate_graph_has_entities`, `_validate_graph_has_frames`, `_run_phase_3_postprocessing`, `_reconcile_scene_cast_presence`) | `pipeline/runtime/context_seed.py` | ~150 lines moved | medium |
| **10** | Agent invocation (`run_agent`, `_agent_cache_family`, `_agent_prompt_cache_key`, `check_agent_result`) | `pipeline/runtime/agent_invoker.py` | ~200 lines moved | high — the agent surface, called by every phase driver |
| **11** | Manifest queue (`flush_manifest_queue`, `_merge_by_key`) | `pipeline.manifest_runtime` (with #6) | ~80 lines moved | low |
| **12–18** | Phase driver bodies (`phase_0_verify`, `phase_1_*`, `phase_2_*`, `phase_3_graphing`, etc.) move into their already-existing `pipeline.phases.phase_N_*` siblings. The bodies in legacy_runner.py become call-throughs that the orchestrator dispatch table already routes to. | `pipeline/phases/phase_N_*.py` | varies — biggest slices are ~500 lines each | high — needs phase-by-phase smoke run |
| **19** | Per-phase context-construction helpers (`_phase6_video_clip_context`, `_phase6_video_media_context`, `_phase6_video_stitching_context`, etc.) | `pipeline/phases/phase_6_video/contexts.py` | ~250 lines moved | medium — wiring only |
| **20** | CLI shell (`parse_args`, `main`, `print_summary`) | `pipeline/orchestrator.py` (the destination shell) | ~400 lines moved | medium — entrypoint relocation |
| **21** | **Delete `pipeline/legacy_runner.py`** | — | -0 lines remaining | trivial |

---

## 3. Per-slice PR template

Each slice PR should:

1. Branch `chore/cleanup-phase-b2-slice-NN-<short-name>` off latest `dev`.
2. Move *only* the listed symbols + their callsite imports.
3. Leave a placeholder comment in `legacy_runner.py` at the old location pointing readers to the new module **only** when there is a documented external reference to the old location. Each slice must also retarget or remove stale docstrings/tests that mention moved helpers.
4. Run the local verification gate from §2 and paste the results in the PR description.
5. Run the smoke harness (`scripts/test_harness.py --smoke`) and capture the resulting mp4 path in the PR description.
6. Use the same per-slice description shape as the Phase C.2 slices used (#117–#120).

---

## 4. Risks called out by the source

- **180 internal callsites** of the logging helpers (slice 2). Sed-rename across one file is mechanical but a single missed callsite leaks a `NameError` at runtime. Mitigation: post-rename `git grep` for any remaining `log_ok(`/`log_warn(`/etc. with no module prefix inside `legacy_runner.py`.
- **`fail()` is `sys.exit(1)`.** It's called 19 times across phase drivers and quality gates. Moving the symbol is safe; making sure callers explicitly import it (not just rely on the module-level alias) is the trap.
- **`LIVE_MODE` module-level constant** (referenced in `live_log`). Slice 2 needs to either move it too or take it as an arg. Recommend moving with the slice.
- **`Timer` class** is created with no constructor args and exposes `.elapsed`. Moving it is safe; every phase driver constructs one. Slice 4 has to repoint all `Timer()` callsites.
- **`run_agent`** (slice 10) calls subprocess + manifest writes + emits substage markers + handles caching. It depends on slices 2, 6, and 11 having landed. Reorder if needed.
- **Phase driver moves** (slices 12–18) are the load-bearing ones — every existing pipeline run goes through them. Each must be smoke-tested end-to-end on a sample project.
- **CLI shell move** (slice 20) renames the entrypoint Railway's worker invokes. Coordinate with the worker's `ORCHESTRATOR_PATH` constant (already points at `pipeline/orchestrator.py`).

---

## 5. Sequencing relative to other phases

B.2 does **not block** Phase C work (env-var compat layer + naming renames). Phase B.2 changes module *shapes*; Phase C changes module/identifier *names*. They can interleave, but to minimize merge-conflict pain:

- Land slice 2 (log helpers) **before** any C.1.x callsite-migration PR touches `pipeline/`. The new `pipeline/runtime/log.py` will inherit the canonical/legacy attribution layer once C.1.x reaches it.
- Land slices 12–18 (phase driver moves) **before** Phase D (delete retired prompts) — phase drivers reference prompt paths that D may relocate.

---

## 6. Definition of done

- `pipeline/legacy_runner.py` removed via `git rm`.
- `git grep "legacy_runner"` returns only docs/archive entries or explicitly marked transition notes that are removed by the final cleanup slice.
- `pipeline.orchestrator` is the sole pipeline entrypoint, with its dispatch table calling into the phase modules under `pipeline.phases.*`.
- Smoke harness produces a playable mp4 against a sample project.
- `MORPHEUS_REDESIGN_CHECKLIST.md` items 5.6j and 5.6k flipped to `[x]` with the PR list.

---

## 7. This PR

This PR ships *only the plan document*. No `pipeline/legacy_runner.py` edits. Slicing begins in the next PR.
