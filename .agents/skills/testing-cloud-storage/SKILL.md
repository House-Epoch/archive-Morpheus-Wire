# Testing Web-Deployed Cloud Media Serving

This skill covers testing the cloud-first file serving behavior in the runtime API (`server.py`) and gateway (`web_gateway.py`). The goal is deployment parity: the test harness must expose production cloud-storage failures instead of hiding them behind permissive filesystem behavior.

## Devin Secrets Needed

- `SUPABASE_URL` — Supabase project URL (e.g. `${SUPABASE_URL}`)
- `SUPABASE_SERVICE_ROLE_KEY` — Supabase service role key for storage operations

## Architecture Overview

- **Runtime API** (`server.py`): Runs on `SW_PORT`. File serving via `/api/projects/{project_id}/file/{path}`
- **Gateway** (`web_gateway.py`): Serves the web bridge. Cover endpoint at `/bridge/projects/{project_id}/cover`
- **Supabase Persistence** (`persistence/assets/core.py`): Handles storage sync and signed URL generation (extracted from the historical `supabase_persistence.py` into the `persistence/` package)

## Key Code Paths

- `server.py` — `_MEDIA_SUFFIXES` (line ~1572): Defines media file types (.png, .jpg, .mp4, etc.)
- `server.py` — `_project_file_response()` (line ~1575): Cloud-first file serving with media hard-fail
- `server.py` — Media guard (line ~1627): Blocks runtime-filesystem serving of media in non-persisted paths
- `persistence/assets/core.py` — `get_signed_url_for_rel_path()` (line ~644): Auto-syncs runtime mirror files to Supabase before returning signed URL
- `persistence/assets/core.py` — `should_persist_rel_path()` (line ~220): Excludes `.cache/`, `dispatch/manifest_${SCREENWIRE_EXECUTION_MODE}/`, `graph/assembly_${SCREENWIRE_EXECUTION_MODE}/`

## How File Serving Works

1. When Supabase is configured: ALL persistable files (media AND non-media) get synced to Supabase and served via **307 redirect** to signed URLs
2. Media vs non-media distinction only matters in **error handling**:
   - Media: hard-fail (404 or 502) — never falls back to the runtime filesystem as an authority
   - Non-media: graceful fallback to FileResponse only for explicitly non-media project artifacts
3. Without Supabase: the harness can exercise an offline compatibility mode, but that mode is not the production default and must not be used to validate deployed media delivery.

## Testing Method

Use FastAPI `TestClient` with `follow_redirects=False` against `server.app` to inspect raw HTTP responses. Create synthetic project directories with test files.

**Important**: Run each test in a **separate Python process** to avoid event loop reuse artifacts. The httpx client connections close when the event loop ends, causing subsequent requests in the same process to fail with "Event loop is closed".

## Key Test Scenarios

### 1. Media file → 307 to Supabase (with Supabase configured)
- Create temp project with a PNG in `cast/composites/`
- `GET /api/projects/{id}/file/cast/composites/test.png`
- Expected: HTTP 307, `Location` header contains `supabase.co`
- If broken (old behavior): HTTP 200 with raw PNG bytes from the runtime filesystem

### 2. Non-media file → also 307 (production parity)
- Same project with `project_manifest.json`
- `GET /api/projects/{id}/file/project_manifest.json`
- Expected: HTTP 307, `Location` contains `supabase.co`
- Note: `get_signed_url_for_rel_path` calls `ensure_asset_synced` for all runtime mirror files

### 3. Media in non-persisted path → 404 blocked
- Create PNG in `dispatch/manifest_${SCREENWIRE_EXECUTION_MODE}/` (excluded by `should_persist_rel_path`)
- `GET /api/projects/{id}/file/dispatch/manifest_${SCREENWIRE_EXECUTION_MODE}/test.png`
- Expected: HTTP 404, detail: "Media asset must be served from cloud storage"
- Do NOT use `.cache/` for this test — path normalization strips the leading dot

### 4. No Supabase → offline harness compatibility
- Unset `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` before loading server
- `GET /api/projects/{id}/file/cast/composites/test.png`
- Expected: HTTP 200, content-type: image/png
- Scope: test-only harness behavior. Production media delivery must use Supabase-backed signed URLs.

### 5. Full test suite regression
- `python -m pytest tests/ -q`
- Expected: 277+ passed, 0 failed

## Common Pitfalls

- **Event loop reuse**: TestClient closes the event loop after the first test. Run separate processes or reload server module between tests.
- **Path normalization**: `Path(path).as_posix().lstrip("./")` strips leading dots. `.cache/foo.png` becomes `cache/foo.png`. Use `dispatch/manifest_${SCREENWIRE_EXECUTION_MODE}/` for non-persisted path testing.
- **Environment variable leakage**: Host env vars (SCREENWIRE_EXECUTION_MODE, SUPABASE_URL) affect test behavior. Tests that exercise offline compatibility need explicit monkeypatching.
- **Server module reload**: When changing env vars between tests, clear `sys.modules` entries for `server`, `persistence`, `persistence.assets`, and `persistence.assets.core` to force fresh module load.

## Test Harness Setup

```bash
# Activate venv
source venv/bin/activate

# Verify Supabase credentials
echo $SUPABASE_URL  # Should show supabase.co URL
echo $SUPABASE_SERVICE_ROLE_KEY  # Should be set

# Create required runtime directories for the harness
sudo mkdir -p ${SCREENWIRE_LOG_DIR} ${SCREENWIRE_PROJECTS_ROOT}
sudo chmod 777 /data ${SCREENWIRE_LOG_DIR} ${SCREENWIRE_PROJECTS_ROOT}

# Run tests
python -m pytest tests/ -q
```
