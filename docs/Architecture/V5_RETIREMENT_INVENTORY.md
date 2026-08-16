# Slice 0 — NarrativeGraphV5 live dependency inventory

Recorded 2026-08-15 on `architecture/retire-v5-storyatom-packages` off `dev`.
This is the Slice 0 success gate for PR #450: every live v5 dependency has an
explicit disposition before deletion.

Disposition vocabulary:

- `DELETE` — remove from live runtime
- `PACKAGE_READER` — replace with Story Atom package intake
- `REFERENCE_BINDING` — replace with ReferenceResolver
- `PRODUCTION_STATE` — keep/strengthen as operational truth
- `UI_READ_MODEL` — replace v5 projection with canonical SA + production_state
- `MIGRATION_ONLY` — isolate from live imports
- `UNRELATED_KEEP` — not a v5 story-inference dependency

## Live producers (write `NarrativeGraphV5` / `narrative_graph.v5.json`)

| Path | Role today | Disposition |
|---|---|---|
| `pipeline/ensemble/runner.py` | Phase 0–5 checkpoint; SA stages translate into v5 then persist | `PACKAGE_READER` + `PRODUCTION_STATE` — SA stages harvest packages; do not persist a second story graph |
| `pipeline/storyatom/translate.py` | Builds v5 from SA sandbox graphs | `DELETE` from live SA path; leftover helpers stay `MIGRATION_ONLY` |
| `pipeline/storyatom/v15_graph.py` | Projects `store.db` / `project_graph.json` into translate intermediates | `PACKAGE_READER` for handoff discovery; keep CID-indexed authored reads for UI |
| `pipeline/storyatom/entity_hydrate.py` | Copies SA entities onto v5 checkpoint | `DELETE` once packages + production_state carry identity |
| `pipeline/storyatom/outline_artifacts.py` | Writes bible/outline from v5 | `UI_READ_MODEL` — project from canonical `nar_`/`ke_`/`cfl_`/`thm_`/`chr_`/`scene_`/`page_`/`cut_` |
| `pipeline/storyatom/import_v5.py` · `legacy_v5.py` | One-way v5 → SA import | `MIGRATION_ONLY` |
| `pipeline/agent/graph_sdk.py` | Mutates v5 injects / dirty | Semantic edits → SA edit path (`UNRELATED_KEEP` capability, `DELETE` v5 transport) |

## Live consumers (read v5 to decide production)

| Path | Role today | Disposition |
|---|---|---|
| `pipeline/ensemble/media_runtime.py` | Cast/frame/page/clip generation from v5 nodes + some native SA lookups | `PACKAGE_READER` + `REFERENCE_BINDING` — keep handlers |
| `pipeline/ensemble/spend.py` | Prices v5 nodes | `PACKAGE_READER` — count package items |
| `pipeline/ensemble/spatial_slices.py` | Spatial ids from v5 | `UNRELATED_KEEP` Spatial; input becomes canonical SA ids |
| `pipeline/ensemble/media_plan.py` | Frame/page render sets from v5 | `PACKAGE_READER` |
| `pipeline/video_clip_plan.py` | Clip partition / timing reconstruction | `DELETE` live planner; consume `clip` packages |
| `pipeline/export_archives.py` | Export order from v5 | `PACKAGE_READER` + `PRODUCTION_STATE` |
| `pipeline/agent/render_v5.py` | Dirty media from v5 | `DELETE` live; package hash invalidation |
| `pipeline/agent/graph_read_v5.py` | v5 read view | `UI_READ_MODEL` |
| `pipeline/agent/edit_cost.py` | Dirty cost from v5 | `PACKAGE_READER` |
| `web/workspace_graph_v5.py` | Studio graph authority | `UI_READ_MODEL` |
| `web/workspace_outline.py` | Outline from `graph_v5` | `UI_READ_MODEL` |
| `web/workspace_sockets.py` · `workspace_entity_sockets.py` | Cards / outline / script | `UI_READ_MODEL` if they still join v5 |
| `workers/supabase_pipeline_worker.py` | Completeness / listing against v5 files | `PACKAGE_READER` + `PRODUCTION_STATE` |
| `media/image_tagger.py` | Tags via v5 nodes | `REFERENCE_BINDING` / `UNRELATED_KEEP` tagging |
| `pipeline/graph/v5/` | Models, dirty, invalidation | `DELETE` live; isolate leftover as `MIGRATION_ONLY` |

## Production / orchestration that must survive

| Path | Disposition |
|---|---|
| `pipeline/storyatom/production_state.py` | `PRODUCTION_STATE` — add package/reference hashes |
| `pipeline/storyatom/adapter.py` | Keep subprocess boundary; stop “translate to v5” contract |
| `pipeline/storyatom/graph_handle.py` | Canonical authored reads + artifact join |
| `pipeline/handlers/*` | `UNRELATED_KEEP` |
| `core/economy*.py` · queue · storage · spend auth | `UNRELATED_KEEP` — rekey to package ids |
| Studio cards/tabs/approvals/progress | `UI_READ_MODEL` — do not redesign |

## Tests / fixtures

| Path | Disposition |
|---|---|
| `tests/fixtures/graph_v5/**` | Rewrite to `storyatom.generation_packages.v1` fixtures where they encode live contracts |
| Tests that import `NarrativeGraphV5` as the current product graph | Rewrite to packages + production_state |
| Ensemble-only unit fixtures | May remain `MIGRATION_ONLY` / isolated ensemble tests |

## Explicit non-goals (leave alone)

- Seedance / new provider product tiers
- SpatialLang redesign
- Location/prop package families Story Atom has not defined
- Unrelated Studio visual redesign
