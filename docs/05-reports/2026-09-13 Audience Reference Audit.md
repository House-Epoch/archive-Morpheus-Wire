# Viewer retirement reference classification

Audit of tracked and newly added text files in both worktrees, excluding generated artifacts and this report. Remaining executable references are retirement filters or explicitly historical read compatibility; no active Viewer writer, owner or dependency remains.

| Repository / file | Matching lines | Classification |
|---|---|---|
| Morpheus: `apps/morpheus-studio/src/services/api.problemDetails.test.ts` | 32 | test (legacy rejection/readability or zero-Viewer fixture) |
| Morpheus: `docs/01-architecture/Story Atom Runner.md` | 96, 517, 535 | documentation / historical compatibility |
| Morpheus: `docs/05-reports/2026-09-12 Orchid Single Call Repair.md` | 97 | documentation / historical compatibility |
| Morpheus: `docs/05-reports/2026-09-12 Orchid Viewer Replacement Readiness.md` | 4 | documentation / historical compatibility |
| Morpheus: `docs/05-reports/2026-09-13 Fresh Orchid Regression.md` | 134 | documentation / historical compatibility |
| Morpheus: `pipeline/storyatom/authoring_checkpoint.py` | 49, 72, 140 | recovery logic (excludes retired records) |
| Morpheus: `pipeline/storyatom/graph_authority.py` | 4, 5 | historical compatibility (read-only recognition / retirement filter) |
| Morpheus: `pipeline/storyatom/publication_receipts.py` | 82 | recovery logic (excludes retired records) |
| Morpheus: `tests/fixtures/storyatom_package_smoke/orchid_confident_short_film_20260818/story_atom/orchid-handoff-smoke-final-20260818/graph/project_graph.json` | 206471…220014 (88 matching lines) | test (legacy rejection/readability or zero-Viewer fixture) |
| Morpheus: `tests/fixtures/storyatom_package_smoke/orchid_reference_contract_20260818/story_atom/sw_orchid_reference_contract_20260818/graph/project_graph.json` | 57847…61858 (108 matching lines) | test (legacy rejection/readability or zero-Viewer fixture) |
| Morpheus: `tests/fixtures/storyatom_package_smoke/orchid_wave4_20260818/story_atom/sw_orchid_wave4_20260818/graph/project_graph.json` | 37055…39754 (144 matching lines) | test (legacy rejection/readability or zero-Viewer fixture) |
| Morpheus: `tests/fixtures/storyatom_sandbox/orchid_florist_v15/graph/project_graph.json` | 50960…58372 (176 matching lines) | test (legacy rejection/readability or zero-Viewer fixture) |
| Morpheus: `tests/fixtures/storyatom_sandbox/v15_local_wizard/graph/project_graph.json` | 1717, 1721, 1725, 1730, 1765, 1775, 1780, 1943 | test (legacy rejection/readability or zero-Viewer fixture) |
| Morpheus: `tests/test_audience_graph_handoff.py` | 46 | test (legacy rejection/readability or zero-Viewer fixture) |
| Morpheus: `tests/test_semantic_profile_vendor_boundary.py` | 23 | test (legacy rejection/readability or zero-Viewer fixture) |
| Morpheus: `tests/test_storyatom_authoring_checkpoint.py` | 155, 159 | test (legacy rejection/readability or zero-Viewer fixture) |
| Morpheus: `tests/test_storyatom_readiness.py` | 74 | test (legacy rejection/readability or zero-Viewer fixture) |
| Story Atom: `Story Atom Graph.md` | 69, 132, 136, 683, 684, 688, 696, 848, 1170, 1244 | documentation / historical compatibility |
| Story Atom: `agent_prompts/design/Agent_Roster_v1.5.md` | 93 | documentation / historical compatibility |
| Story Atom: `agent_prompts/design/Canon_and_Naming_v1.5.md` | 81, 84, 103, 235, 303 | documentation / historical compatibility |
| Story Atom: `agent_prompts/design/Context_Assembly_v1.5.md` | 39, 122, 125, 341 | documentation / historical compatibility |
| Story Atom: `agent_prompts/design/Diagnose_v1.5.md` | 24, 42 | documentation / historical compatibility |
| Story Atom: `agent_prompts/design/Pipeline_v1.5.md` | 132, 262 | documentation / historical compatibility |
| Story Atom: `agent_prompts/notes/assistant_agent.md` | 164 | documentation / historical compatibility |
| Story Atom: `agent_prompts/notes/beat_agent.md` | 210, 215 | documentation / historical compatibility |
| Story Atom: `agent_prompts/notes/chrono_agent.md` | 347 | documentation / historical compatibility |
| Story Atom: `agent_prompts/notes/cuts_agent.md` | 111, 195, 199, 239 | documentation / historical compatibility |
| Story Atom: `agent_prompts/notes/dialogue_agent.md` | 151, 306 | documentation / historical compatibility |
| Story Atom: `agent_prompts/notes/dlgx_agent.md` | 47 | documentation / historical compatibility |
| Story Atom: `agent_prompts/notes/faction_agent.md` | 143 | documentation / historical compatibility |
| Story Atom: `agent_prompts/notes/lore_agent.md` | 111, 153 | documentation / historical compatibility |
| Story Atom: `agent_prompts/notes/page_agent.md` | 50, 69, 124, 145 | documentation / historical compatibility |
| Story Atom: `agent_prompts/notes/scene_agent.md` | 36 | documentation / historical compatibility |
| Story Atom: `agent_prompts/notes/viewer_agent.md` | 4, 10, 13, 15, 53, 61, 69, 70, 71, 72, 74, 75, 87, 121, 122, 124, 134 | documentation / historical compatibility |
| Story Atom: `docs/arc_character_continuity_plan.md` | 33 | documentation / historical compatibility |
| Story Atom: `docs/blocking_analysis.md` | 317 | documentation / historical compatibility |
| Story Atom: `docs/chrono_at_2_1.md` | 205 | documentation / historical compatibility |
| Story Atom: `docs/codex_review.md` | 178, 195 | documentation / historical compatibility |
| Story Atom: `docs/comic_package_contract.md` | 68 | documentation / historical compatibility |
| Story Atom: `docs/full_review_findings.md` | 17, 165, 314 | documentation / historical compatibility |
| Story Atom: `docs/v1.5_contract.md` | 544 | documentation / historical compatibility |
| Story Atom: `docs/v1.5_open_decisions.md` | 57, 74, 433, 437, 438, 442, 453, 543 | documentation / historical compatibility |
| Story Atom: `docs/viewer_compact_recovery.md` | 6, 8 | documentation / historical compatibility |
| Story Atom: `storyatom/canon.py` | 260, 317 | historical compatibility (read-only recognition / retirement filter) |
| Story Atom: `storyatom/contracts/graph_authority.py` | 4, 5 | historical compatibility (read-only recognition / retirement filter) |
| Story Atom: `storyatom/diagnose/checks.py` | 7, 751, 888, 1201, 1202, 1204 | historical compatibility (diagnostic examples only) |
| Story Atom: `storyatom/wiki/model.py` | 293, 2071, 2078 | historical compatibility (read-only recognition / retirement filter) |
| Story Atom: `tests/test_accepted_wave_routing.py` | 21, 37, 44 | test (legacy rejection/readability or zero-Viewer fixture) |
| Story Atom: `tests/test_arc_progression.py` | 419 | test (legacy rejection/readability or zero-Viewer fixture) |
| Story Atom: `tests/test_audience_context.py` | 53 | test (legacy rejection/readability or zero-Viewer fixture) |
| Story Atom: `tests/test_audience_migration.py` | 15, 16, 17, 19, 20, 34, 35, 36, 40 | test (legacy rejection/readability or zero-Viewer fixture) |
| Story Atom: `tests/test_audience_wave_routing.py` | 26 | test (legacy rejection/readability or zero-Viewer fixture) |
| Story Atom: `tests/test_canon.py` | 93, 135, 587 | test (legacy rejection/readability or zero-Viewer fixture) |
| Story Atom: `tests/test_chrono_spine_execution.py` | 66, 68 | test (legacy rejection/readability or zero-Viewer fixture) |
| Story Atom: `tests/test_diagnose_report.py` | 38, 39, 138, 329 | test (legacy rejection/readability or zero-Viewer fixture) |
| Story Atom: `tests/test_legacy_outcome.py` | 12, 17, 22, 23, 24 | test (legacy rejection/readability or zero-Viewer fixture) |
| Story Atom: `tests/test_mandates.py` | 3, 4, 6, 11, 190, 279, 282, 287 | test (legacy rejection/readability or zero-Viewer fixture) |
| Story Atom: `tests/test_ms_production_authoring.py` | 86, 87, 88 | test (legacy rejection/readability or zero-Viewer fixture) |
| Story Atom: `tests/test_semantic_acceptance.py` | 27 | test (legacy rejection/readability or zero-Viewer fixture) |
| Story Atom: `tests/test_thematic_merge.py` | 42 | test (legacy rejection/readability or zero-Viewer fixture) |
| Story Atom: `tests/test_wave_spec.py` | 81, 244 | test (legacy rejection/readability or zero-Viewer fixture) |
| Story Atom: `tests/test_wiki_model.py` | 202, 254, 597 | test (legacy rejection/readability or zero-Viewer fixture) |
