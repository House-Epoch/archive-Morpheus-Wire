---
aliases: [WP-8, test rebuild, coverage]
tags: [type/workpackage, area/testing, project/morpheus-wire, status/done]
updated: 2026-09-03
depends_on: nothing; runs alongside every other package
---
# WP-8 Test Suite Rebuild

## Where the suite stands

- `main` before the cutover: 5,109 tests, 42 failing.
- PR #626's first post-cutover backend run: 2,908 passed and 29 failed. ~200
  test files were deleted and ~130 pruned because they pinned removed code.
  The rebuild below resolves that entire accepted-failure set and replaces the
  removed coverage with Story Atom-native fixtures and behavior tests.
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

The builder and its first consumers landed with the PR #626 rebuild.  The
partial-render export suite uses it for film and comic shapes; subsequent
work-package suites should extend that same fixture rather than add another
project writer.

## The 29 initial failures — triage

| Area (initial count) | Cause | Resolution |
|---|---|---|
| Request and usage context (10) | project and usage `ContextVar`s leaked across ordered suite runs; two fixtures passed the context-dependent `PROJECT_DIR` proxy into its own setter | reset usage context per test and bind explicit temporary project paths in catch-up/frontier fixtures |
| Module boundaries (3) | routes imported persistence and peer routes; core imported persistence/pipeline; persistence imported Story Atom modules | add layer-neutral Story Atom path helpers, move billing to `pipeline/media/billing.py`, and put web persistence/media access behind services |
| Rebuilt behavior assertions (10) | assertions named the retired ladder, fallback, prompt shape, worker result shape, or pre-cutover native runtime | update each assertion to the current Story Atom contract; restore the accidentally removed worker bridge entrypoint |
| Spend reliability (2) | tests expected graph fallback for absent location/prop packages | pin Reliability Contract rule 6: missing exact authored packages block before authorization |
| Frozen package hashes (3) | binding diagnostics changed after authored-graph recovery and primary motion validation | diff and re-bless only the final trace hash; preserve the two historical hashes |
| Retired v5 deliverable gate (1) | the entire file tested a removed v5-only concept | delete `tests/test_scoped_deliverable_gate.py` with this reason |

### Frozen trace re-bless audit (2026-09-03)

The new canonical hash is
`df8ea9951fcf665c71af55020bf4a599a3768f6c0660f624d7dfae9cf9eb29e2`.
It was compared against the trace produced from prior blessed commit
`957d15d5` (`e4720847…`) before updating CI:

- both traces have the same authoring revision, 328 package ids, package-kind
  and readiness counts, 272 gap rows, zero drops, zero provider calls, and a
  complete graph handoff;
- the gap rows are byte-for-byte identical;
- source-file hashes, coverage, drops, and graph-handoff observations are
  identical;
- 54 package observations changed only in binding diagnostics.  Authored
  graph recovery resolves 59 bindings instead of 17 and reduces total missing
  bindings from 717 to 704; package readiness and authored payloads are
  unchanged.  The planner now also validates primary video-v2 motion prose, so
  malformed clips remain Story Atom waits instead of reaching media execution.

That is a classification/diagnostic correction, not new authored content or
provider work, so the re-bless is intentional.

### Frozen trace re-bless audit (2026-09-04, PR #633)

The canonical hash moved from `df8ea995…` to
`fba5c4e3cdb12bc5ac42518f9b78554bce1f206833a0e6f0f9732279e07f960b`
when `StoryAtomGraph.frame_reference_ids` started reading `prop_state` rows
by key (production frames write `{prop_id, mode_id}` rows; stringifying the
dict had dropped them). Structural diff of the two traces, 29 differences:

- 16 frame packages gain one missing prop binding each: the mode cell the
  frame now correctly asks for, absent in this media-free fixture
  (`missingByRole.prop` 74 → 90, `missingCount` 704 → 720);
- one frame package binds `mode_letter_folded` (recovered from the graph)
  where it previously bound the bare `prop_letter`;
- two clip packages become graph-recovered and report their real contract
  error (`duration_s 55 is outside Story Atom window 2..15`; motion
  direction not authored) instead of `leftover_video_v2_gap`;
- resolved count (59), place misses (153), source hashes, 328 package ids,
  coverage, drops, gaps and graph handoff are identical.

A diagnostic correction that surfaces requirements the old reader hid, so
the re-bless is intentional.

The current canonical hash is now
`2d93bbc7d15d9a6830b0de1fb00e43db375dd6a5c3e0bab29045b9b91d885649`.
[[MS Package Smoke Baseline Audit]] records the 2026-09-05 structural proof:
the prior `acc3ade8` authority fix keeps three generated roots from being
overridden by upload aliases, and the fixture expectation now reflects those
authored branches. Source story and package bytes remain unchanged.

## Behavior coverage

1. **Gateway tenancy**: foreign project → 404; `archived_v5` → 410 and hidden
   from the list; share token read-only; internal secret required.
2. **Derived status** ([[WP-1 Derived Status and Terminal Classes]]): every
   ladder position, failure card, sweep.
3. **Worker classifier**: each cause → exactly one terminal class; never blank.
4. **Spend**: `build_spend_plan(None, stage, project_dir=…)` prices from the
   package; a non-`None` graph raises; `only` is a hard ceiling; incomplete
   base packages block before authorization while non-renderable variants defer;
   no provider call without authorization
   (`pipeline/media/workflow._render` is private).
5. **Media tools**: `edit_frame`, `regenerate_frame`, `extend_clip`, and
   `mass_edit` stamp committed heads through
   `StoryAtomGraph.stamp_image/stamp_video`; `revert_frame` preserves that same
   canonical head pointer while swapping its bytes; `transform_media` returns
   a derived asset without falsely claiming it as an authored head.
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

| Behavior | Named suite(s) |
|---|---|
| Gateway tenancy | `tests/test_wp8_gateway_tenancy.py`, `tests/test_project_share_links.py`, `tests/test_skill_internal_secret_headers.py` |
| Derived status | `tests/test_storyatom_progression_contract.py`, `tests/test_workspace_phase_status.py` |
| Worker classifier | `tests/test_supabase_pipeline_worker_ops.py`, `tests/test_worker_unknown_failure_excerpt.py` |
| Spend | `tests/test_wp8_spend_contract.py`, `tests/test_stage_spend_invariant.py`, `tests/test_spend_guard.py` |
| Media tools | `tests/test_wp8_media_tool_stamping.py`, `tests/test_media_tools_review_regressions.py`, `tests/test_media_tools_format_transforms.py` |
| Morpheus tools | `tests/test_wp8_morpheus_project_tools.py` |
| Export | `tests/test_wp8_export_entries.py` |
| Worker bridge | `tests/test_ensemble_worker_bridge.py` |
| Persistence | `tests/test_persistence_assets.py` |
| Frontend | `apps/morpheus-studio/e2e/workspace-rendering.spec.ts` |

`tests/test_wp8_module_imports.py` additionally imports every runtime module
under `pipeline/storyatom`, `pipeline/media`, `pipeline/llm`, and `web/routes`.
`tests/test_docs_wikilinks.py` keeps the repository's Obsidian-only docs surface
closed under wikilinks.

## Policy

- Unit tests never touch the network or a bucket: the conftest strips
  credentials and refuses outbound httpx; a test that needs Supabase carries
  `@pytest.mark.live` and runs only with `MORPHEUSWIRE_ALLOW_NETWORK_TESTS=1`
  against `MORPHEUSWIRE_TEST_SUPABASE_URL` — never production.
- Fixture project ids must be unmistakable (`test_fixture_<name>`), never
  `project` or `proj`, so a leak is visible in any table.
- CI fails on a missing `tests/conftest.py` (the guard test) and on any new
  failure (`scripts/ci_compare_failures.py` diffs `--junitxml` node ids against
  `tests/baseline_failures.txt`). The committed file contains only a comment,
  so the accepted-failure set is explicitly empty.

## Acceptance

- Backend CI green on `main` (0 failures, the baseline file empty).
- Every module under `pipeline/storyatom`, `pipeline/media`, `pipeline/llm`,
  `web/routes` is imported by at least one test.
- The ten behaviours above each have a named test file.

## Proof

Local proof for the PR #626 rebuild on 2026-09-03:

- frozen package trace verified twice with zero provider calls and canonical
  hash `df8ea9951fcf665c71af55020bf4a599a3768f6c0660f624d7dfae9cf9eb29e2`;
- frontend: 456 Vitest tests passed; TypeScript and build passed; ESLint had
  zero errors; the combined frozen-gateway Playwright suite passed 17 tests;
- the in-app browser walked all 13 frozen gateway transitions to `Complete`,
  with provider and billing counters remaining zero and no console errors;
- Python compile/import checks and the Obsidian wikilink check passed;
- the CI-equivalent backend run passed 3,077 tests, skipped 5, deselected 1,
  and failed 0 in 925.89 seconds; the JUnit comparison confirmed 0 current
  failures against the explicitly empty baseline.

PR/main CI and production acceptance remain external merge gates; they are not
facts inferred from the local proof above.
