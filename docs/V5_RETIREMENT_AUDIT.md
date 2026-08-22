# PR #450 live-path audit

Recorded 2026-08-15 on `architecture/retire-v5-storyatom-packages`.

## Pin

Story Atom `b2894d99852c2f62bc88d82b47a0628aec7b7b02` agrees across submodule, `STORY_ATOM_PINNED_REF`, Dockerfile ARG, and `restore_story_atom.sh`.

## What is package-native

- Intake: `pipeline/storyatom/packages/`
- Readiness/planner + ReferenceResolver
- Cast / frame / comic / clip execution adapters
- `production_state` package/reference hashes
- Media runtime uses packages when that family exists in the handoff
- Spend prefers package items for packaged families
- Export zip builders prefer package + production_state
- Worker artifact progress prefers package readiness at media phases
- Studio workspace payload includes packages + production_state
- Outline bible prefers canonical `nar_` / authored registries
- Runner no longer translates Story Atom stages into NarrativeGraphV5 when an authored SA graph exists

## Remaining v5 (isolated / non-product)

These still exist for the ensemble test engine and historical fixtures. They are not the Story Atom product handoff:

- `pipeline/graph/v5/` models used by `storyEngine=ensemble`
- `pipeline/storyatom/translate.py` — labeled migration-only
- `web/workspace_graph_v5.py` — compatibility fallback after SA-native read
- Ensemble runner phases when `storyEngine=ensemble`

A repository search for `NarrativeGraphV5` will still find those files. That is leftover isolation work, not a live Story Atom fallback. The live SA path does not require a `narrative_graph.v5.json` harvest after stages 1/3/4.

## Live remnant guards (2026-08-22)

`pipeline.storyatom.legacy_v5.story_atom_owns_project` is the choke point that
keeps leftover v5 from acting like a second authored graph:

- Runner phase 0 no longer writes a v5 scaffold for `storyEngine=storyatom`.
- Resume reconstructs an in-memory project holder; a missing v5 file is normal.
- `_write_graph_v5`, snapshot→local v5 sync, spend classification, gate/job
  pricing, the media-runtime planner, and project-cover registry load all fail
  closed or skip when Story Atom owns the project, including a hollow sandbox.
- Ensemble (`storyEngine=ensemble`) and sealed v5-only leftovers keep the
  compatibility reader.
