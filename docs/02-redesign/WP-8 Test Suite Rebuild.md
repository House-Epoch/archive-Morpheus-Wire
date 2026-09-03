---
aliases: [WP-8, test rebuild, coverage]
tags: [type/workpackage, area/testing, project/morpheus-wire, status/planned]
updated: 2026-09-03
depends_on: nothing; runs alongside every other package
---
# WP-8 Test Suite Rebuild

## Where the suite stands

- `main` before the cutover: 5,109 tests, 42 failing.
- After the cutover: about 2,950 tests, 27 failing, of which 22 are the same
  pre-existing failures. ~200 test files were deleted and ~130 pruned because
  they pinned removed code. Coverage of Story Atom-native paths must be rebuilt.
- Guard rails added on 2026-09-03: `tests/test_conftest_guard.py` (conftest
  present, credentials stripped, outbound HTTP refused) and an httpx-transport
  network guard in `conftest.py` that works on Windows.

## Fixtures to build on

| Fixture | Path | What it gives |
|---|---|---|
| Frozen film package | `tests/fixtures/storyatom_package_smoke/orchid_confident_short_film_20260818/` | complete Story Atom sandbox + `smoke_production_state.json` + `expectations.json` + trace hash; used by CI's package smoke |
| Reference contract | `…/orchid_reference_contract_20260818/` | cast/age/state/prop/location reference packages |
| Wave-4 | `…/orchid_wave4_20260818/` | scenes/beats before frames |
| Sandboxes | `tests/fixtures/storyatom_sandbox/{blue-door-fixture,orchid_florist_v15,v15_local_wizard}` | store-less graphs for graph_handle reads |
| Progress safety | `tests/fixtures/progress_safety/` | deferred-variant and waiting-render cases |

Add one shared builder, `tests/support/storyatom_project.py`:
`make_project(tmp_path, *, scope="short-film", frames=2, pages=0, rendered=set())`
→ writes `story_atom/<slug>/graph/project_graph.json` with cast/age/state,
location/subloc, prop/mode, scene/beat, frame_/panel_ + media leaves, and
`graph/production_state.json` with the requested cids stamped. Every new test
starts from it instead of hand-rolled dicts.

## The 22 pre-existing failures — triage

| Test(s) | Cause | Action |
|---|---|---|
| `test_usage_job_cost_attribution.py` (5) | context/env/header binding of `usage_job_id` | fix `core/usage_tracking.py` context propagation; these guard billing attribution and must pass |
| `test_module_boundaries.py` (3) | routes import persistence; core imports web; persistence imports pipeline (`pipeline.storyatom.legacy_v5` gone, others remain) | fix the layering violations they name; they are the architecture's guard rails |
| `test_stage_spend_invariant.py` (2) | unpackaged location/prop items in the references plan | decide with the spend rewrite: plan must include unpackaged identities as `deferred`, not drop them |
| `test_storyatom_consume_only_run.py` (2), `test_storyatom_frozen_production_rehearsal.py`, `test_storyatom_package_smoke.py` (trace hash), `test_storyatom_native_runtime.py` | fixture expectations drifted from the current package shape | regenerate `expectations.json` and re-bless the trace hash **after** diffing the trace against the blessed one ([[Vendor Pin Bump]] step 4) |
| `test_story_atom_vendor_pin.py::test_video_agents_refuse_on_screen_text` | vendor prompt assertion | fix in Story Atom or update the assertion after confirming intent |
| `test_scoped_deliverable_gate.py::…ignores_non_graph_v5_projects` | tests a v5 concept | delete |
| `test_ensemble_pipeline_spec.py::…resume_phases_are_derived_from_continue_contracts` | ladder spec vs `phase_schedule` | update to the single ladder |
| `test_sidecar_chat_route.py`, `test_retry_after_blocked_tool.py`, `test_workspace_workers.py`, `test_xai_native_video_route.py` | one each; read the assertion | fix or rewrite against the new tool surface / route |
| `test_d089_storyatom_timeout_artifacts.py::…resets_idle_deadline…` | subprocess timing flake under load | give it a `slow` marker and a longer deadline |

## Coverage to add (behaviour, not files)

1. **Gateway tenancy**: foreign project → 404; `archived_v5` → 410 and hidden
   from the list; share token read-only; internal secret required.
2. **Derived status** ([[WP-1 Derived Status and Terminal Classes]]): every
   ladder position, failure card, sweep.
3. **Worker classifier**: each cause → exactly one terminal class; never blank.
4. **Spend**: `build_spend_plan(None, stage, project_dir=…)` prices from the
   package; a non-`None` graph raises; `only` is a hard ceiling; deferred
   variants are listed, not blocked; no provider call without authorization
   (`pipeline/media/workflow._render` is private).
5. **Media tools**: `edit_frame`, `regenerate_frame`, `extend_clip`,
   `revert_frame`, `transform_media` stamp production state through
   `StoryAtomGraph.stamp_image/stamp_video`; `mass_edit` commit stamps heads.
6. **Morpheus tools** (`pipeline/llm/project_tools.py`): each read tool
   against the fixture; `update_graph_node` receipt reflects the node after
   the write; `plan_preview` → `plan_commit` applies edits and reports render
   targets; blocked tools raise the named error.
7. **Export**: `frame_image_entries`, `entity_reference_entries`,
   `video_clip_entries` from a fixture with partial renders.
8. **Worker bridge**: command plan per scope (film, comic, trailer) and per
   job key; phase without a Story Atom stage raises.
9. **Persistence**: `sync_project_tree` stamps pointers before unlink; asset
   index rows for every uploaded file; `hydrate_project_tree` targeted by kind.
10. **Frontend**: keep vitest at 100 % of files colocated; extend Playwright
    to run `workspace-rendering.spec.ts` in CI against the frozen-package
    gateway the `e2e` job already boots.

Untested modules today (no test names them): `pipeline/llm/media_tools_agent.py`,
`web/routes/gateway_profile.py`, `web/media_tools_service.py`,
`web/project_debug_persistence.py`, `web/sidecar_video_preflight.py`,
`web/sidecar_review_finalization.py`, `web/sidecar_review_runtime.py`,
`core/media_safety.py`, `core/service_ports.py`, `core/storage_policy.py`,
`persistence/media_revisions_audit.py`.

## Policy

- Unit tests never touch the network or a bucket: the conftest strips
  credentials and refuses outbound httpx; a test that needs Supabase carries
  `@pytest.mark.live` and runs only with `MORPHEUSWIRE_ALLOW_NETWORK_TESTS=1`
  against `MORPHEUSWIRE_TEST_SUPABASE_URL` — never production.
- Fixture project ids must be unmistakable (`test_fixture_<name>`), never
  `project` or `proj`, so a leak is visible in any table.
- CI fails on a missing `tests/conftest.py` (the guard test) and on any new
  failure relative to the recorded baseline set (`scripts/ci_compare_failures.py`
  diffs `--junitxml` node ids against `tests/baseline_failures.txt`).

## Acceptance

- Backend CI green on `main` (0 failures, the baseline file deleted).
- Every module under `pipeline/storyatom`, `pipeline/media`, `pipeline/llm`,
  `web/routes` is imported by at least one test.
- The ten behaviours above each have a named test file.
