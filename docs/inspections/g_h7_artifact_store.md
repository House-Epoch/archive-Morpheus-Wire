# G-H7 — Cloud-first act_frame artifact store (Q-B)

**Status:** DONE  
**Code:** `pipeline/spatial/artifact_store.py`  
**Locked to:** `docs/REFACTOR_GAPS_AND_ROUTES.md` §0 Q-B + end-state §13.5  

## Rules

| Concern | Behavior |
|---|---|
| After H9 stamp | durable authority = **storage keys** on `ActFrameRef` |
| Local `spatial/acts/…` | optional **dev cache**, not SoT |
| MapCog disk | never required for Phase 5 / regen after keys exist |
| Missing act_frame | FCW-only (Q-E / G-H8) — never hard-block |

## Key layout

- Logical path: `spatial/acts/{scene}/{beat}/{frame}/act_frame.json`
- Object key: `{project_id}/{logical_path}` in bucket `project-assets` (`SUPABASE_PROJECT_ASSET_BUCKET`)
- `guess_asset_kind` → `spatial_artifact` for tree sync

## API

```python
from pipeline.spatial.artifact_store import (
    InMemoryCloudStore,
    upload_act_artifacts,
    stamp_storage_keys_on_ref,
    resolve_act_frame_bytes,
)
from pipeline.spatial.act_frame import write_act_frame, load_act_frame_for_generation
```

- `write_act_frame` stamps `storage_key` + `storage_bucket`
- `upload_act_artifacts` puts JSON (+ POV/plan/labels) into a `CloudBlobStore`
- `load_act_frame` / `load_act_frame_for_generation` resolve local → cloud (or `prefer_cloud=True`)

## Confirm evidence

- Tests: `tests/test_artifact_store_g_h7.py`
- Wipe local `spatial/` after upload → Phase 5 still `mode=act_frame` from keys
- Live Supabase: wrap keys with existing `Assets.ensure_asset_synced` (same logical path)
