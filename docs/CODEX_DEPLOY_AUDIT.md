# Deploy Audit: `morpheuse-wire`

## Executive summary
- P0: `web_gateway.py` exposes unauthenticated `/runtime/{project_id}/...` and `/bridge/projects/{project_id}/cover` paths that resolve projects by scanning all owner directories; a guessed `project_id` can route to another user's on-disk project and backend session (`web_gateway.py:547-577`, `web_gateway.py:801-833`, `web_gateway.py:1243-1295`).
- P0: On a cold Railway replica, `bridge_select_project` creates an empty stub directory when the user's project files are missing locally, then starts `server.py` against that stub. The next pipeline run can fail immediately because `run_pipeline.py` expects `project_manifest.json` and onboarding/source files to already exist (`web_gateway.py:1173-1178`, `run_pipeline.py:2898-2937`, `run_pipeline.py:5236-5239`).
- P1: The Supabase CDN URL cache can return an expired signed URL and only refresh it asynchronously afterward, so expired media links can still be served as “preferred” URLs (`server.py:153-168`, `server.py:1099-1105`).
- P1: The reported frontend error is real: `normalizeWorkspace()` assumes `fetchApi()` returned JSON with `snapshot.project`, but if the app hits the gateway instead of a selected runtime, the gateway catch-all can return `index.html` and `normalizeProject(snapshot.project)` crashes on `createdAt` (`apps/morpheus-studio/src/services/api.ts:117-123`, `apps/morpheus-studio/src/services/api.ts:298-312`, `apps/morpheus-studio/src/services/api.ts:350-353`, `web_gateway.py:1327-1344`).
- P1: The recent Supabase migrations are not safe to re-run as written: both create triggers/policies without `drop ... if exists` or equivalent guards, so replaying them will error on duplicate objects (`supabase/migrations/20260415080000_user_projects.sql:29-61`, `supabase/migrations/20260415090000_user_media_bucket.sql:18-56`).
- Deploy readiness is otherwise mostly sound: all `Dockerfile` `COPY` targets exist, `apps/morpheus-studio` production build succeeded locally via `npm run build:web`, and gateway `/health` is available before any project is selected (`Dockerfile`, `apps/morpheus-studio/package.json`, `web_gateway.py:972-979`).
- `web_gateway.py` binds Railway’s `$PORT` correctly and does not require a selected project to answer `/health` (`web_gateway.py:972-979`, `web_gateway.py:1347-1354`).
- The pipeline child process is not at risk of pipe-buffer deadlock in the current code: `server.py::_spawn_pipeline_phase_job` pumps both stdout and stderr concurrently while waiting (`server.py:2245-2256`, `server.py:2287-2311`).
- `SCREENWIRE_SKIP_SERVER_BOOT` is honored in both `start_server()` and `wait_for_server()`, so the current repo does skip nested uvicorn boot/wait in managed mode (`run_pipeline.py:390-402`, `run_pipeline.py:445-453`).
- I could not fully verify `CMD ["python", "web_gateway.py"]` in the host shell because the host Python environment is missing installed deps (`ModuleNotFoundError: httpx` on import), but `requirements.txt` contains that dependency and the codebase passes `py_compile`; this is unverified outside the container, not a repo syntax failure (`requirements.txt`, `web_gateway.py:16`, local check on 2026-04-15).

## P0: ship blockers
- `web_gateway.py:547-577`, `web_gateway.py:801-833`, `web_gateway.py:1252-1295`
  Risk: unauthenticated runtime access. `resolve_project_dir()` scans `PROJECTS_ROOT/*/{project_id}` across all owners, and `/runtime/{project_id}` routes call `ensure_backend(project_id)` without any ownership check. A guessed or leaked `project_id` can cause cross-user backend startup and file access.
  Proposed fix sketch: remove the cross-owner scan for all externally reachable routes; require auth on `/runtime/*` and carry the authenticated `owner_user_id` into `ensure_backend()`, or mint a signed session token from `/bridge/projects/{project_id}/select` and require that token on runtime proxy requests.

- `web_gateway.py:1243-1249`, `web_gateway.py:547-577`
  Risk: `/bridge/projects/{project_id}/cover` bypasses `fetch_user_project_row()` entirely and uses the same cross-owner resolver. That is a direct cross-user file-read path for cover images.
  Proposed fix sketch: require `Request`, authenticate the caller, load `fetch_user_project_row(owner_user_id, project_id)`, and resolve the directory with `user_project_dir(owner_user_id, project_id)` only.

- `web_gateway.py:1173-1178`, `server.py:1473-1487`, `run_pipeline.py:2898-2937`
  Risk: cold-replica selection creates an empty project stub and then boots a backend on it. The backend can accept UI actions, but `run_pipeline.py --resume --through-phase 3` will immediately fail because `project_manifest.json`, `source_files/onboarding_config.json`, or source text are absent.
  Proposed fix sketch: do not create empty project dirs on select. Either block selection with a “project not hydrated on this replica” error, or implement actual rehydration from Storage/Postgres before starting `server.py`.

## P1: degrade-but-works
- `server.py:153-168`, `server.py:1099-1105`
  Risk: `_cdn_signed_url()` returns the cached signed URL whenever an entry exists, even if `expiresAt <= now()`. The refresh is scheduled in the background, but the caller still gets the stale URL first.
  Proposed fix sketch: return the CDN URL only when `expiresAt > now()`. If expired, either fall back to origin immediately or synchronously refresh before returning.

- `apps/morpheus-studio/src/services/api.ts:117-123`, `apps/morpheus-studio/src/services/api.ts:298-312`, `apps/morpheus-studio/src/components/ProjectWorkspace.tsx:24-36`, `web_gateway.py:1327-1344`
  Risk: exact source of `Failed to hydrate workspace: Cannot read properties of undefined (reading 'createdAt')`. `fetchApi()` returns plain text for non-JSON responses; `WorkspaceAPI.get()` then passes that value to `normalizeWorkspace()`, which blindly dereferences `snapshot.project.createdAt`. If `apiBaseUrl` still points at the gateway and the catch-all serves `index.html`, this crashes exactly as reported.
  Proposed fix sketch: make `fetchApi()` reject unexpected `text/html` for API routes, validate `snapshot.project` before normalization, and prevent `ProjectWorkspace` from polling until a runtime `apiBaseUrl` has been configured by `desktopService.selectProject()` or `getBackendState()`.

- `supabase/migrations/20260415080000_user_projects.sql:29-61`, `supabase/migrations/20260415090000_user_media_bucket.sql:18-56`
  Risk: migrations are not idempotent. Re-running them after partial deploys or manual replay will fail on existing trigger/policy names.
  Proposed fix sketch: prepend `drop trigger if exists ...` and `drop policy if exists ...` statements, or wrap creation in `do $$ begin ... exception when duplicate_object then null; end $$;`.

- `llm/agent_runner.py:67-115`, `llm/xai_client.py:142-147`
  Risk: phase 1-3 agent work hard-fails when `XAI_API_KEY` is absent. `_run_print_mode()` always constructs `SyncXAIClient()`, and the client raises immediately with `ValueError("XAI_API_KEY environment variable is required")`.
  Proposed fix sketch: add an explicit startup preflight before spawning any agent subprocess, and surface a single structured “missing XAI_API_KEY” error in the parent job state before launching child processes.

- `web_gateway.py:754-777`, `web_gateway.py:824-833`
  Risk: backend startup failures are only surfaced to the caller as “Backend exited early with code X” or “did not become healthy in time.” Because stdout/stderr are inherited rather than tailed, the API response has no local context and debugging depends on external log access.
  Proposed fix sketch: redirect per-project backend output to a per-project log file or rolling in-memory tail, and include the last few lines in the raised `RuntimeError`.

## P2: nits / tech debt
- `server.py:161-167`, `server.py:171-184`, `server.py:202-233`, `server.py:273-276`, `server.py:841-869`
  Risk: background signed-URL refresh and media-mirror tasks are truly fire-and-forget and are not tracked or cancelled on shutdown. They likely die with process exit, but shutdown is not fully explicit.
  Proposed fix sketch: track these tasks in a set, cancel/await them during lifespan shutdown, and suppress expected cancellation noise.

- `server.py:932-946`
  Risk: the server-level signal/atexit handlers only log and `sys.exit(0)`; they do not explicitly cancel UI pipeline jobs or background uploads. Cleanup mostly relies on FastAPI lifespan and process teardown order.
  Proposed fix sketch: route signal handling through the same async shutdown path used by lifespan cleanup, or remove the custom signal handler and let uvicorn own shutdown.

- `graph/grok_tagger.py:60-67`
  Risk: `_TAXONOMY_PATH` points at a developer home directory. The code does fall back to inline taxonomy text, so this is not a deploy failure, but it is brittle and misleading.
  Proposed fix sketch: move the taxonomy into the repo and load it from a stable relative path.

- `apps/morpheus-studio/src/services/api.ts:22-38`, `apps/morpheus-studio/src/services/desktop.ts:9-24`, `skills/*`, `run_pipeline.py:128`
  Risk: there are several `localhost`/`127.0.0.1` fallbacks. Most are valid for same-container or dev use, but they increase ambiguity during deploy debugging.
  Proposed fix sketch: centralize “internal-only loopback” URLs vs. “browser-facing” URLs and document which fallbacks are intentional.

## Env var inventory

| VAR | read at | required? | fallback | impact when missing |
| --- | --- | --- | --- | --- |
| `PORT` | `web_gateway.py:1351` | Required by Railway, optional in code | `8000` | Gateway still starts locally on `8000`; on Railway, wrong value means the platform cannot route traffic correctly. |
| `SCREENWIRE_PROJECTS_ROOT` | `web_gateway.py:31`, `run_pipeline.py:124` | Conditionally required | Gateway defaults to `/data/projects` if `/data` exists, else repo `projects/`; pipeline defaults to `APP_DIR/projects` | Wrong value can point the pipeline at the wrong project tree and cause immediate “project not found” / missing-manifest failures. |
| `SCREENWIRE_TEMPLATE_ROOT` | `web_gateway.py:32` | No | `APP_DIR/projects/_template` | Project creation/template copy falls back to repo template; startup continues. |
| `SUPABASE_URL` | `web_gateway.py:36`, `media_mirror.py:33` | Required for auth + storage features | Falls back to `VITE_SUPABASE_URL` | If absent with the anon/service keys, auth is disabled and media mirror is unavailable; gateway still starts. |
| `VITE_SUPABASE_URL` | `web_gateway.py:36`, `media_mirror.py:33` | No | None beyond empty string | Only used as alternate source for `SUPABASE_URL`. |
| `SUPABASE_ANON_KEY` | `web_gateway.py:37` | Required for browser auth flows | Falls back to `VITE_SUPABASE_ANON_KEY` | If absent, `auth_enabled()` is false; auth/bootstrap flows degrade and project listing becomes effectively local-dev only. |
| `VITE_SUPABASE_ANON_KEY` | `web_gateway.py:37` | No | None beyond empty string | Alternate source for `SUPABASE_ANON_KEY`. |
| `SUPABASE_SERVICE_ROLE_KEY` | `web_gateway.py:38`, `media_mirror.py:34` | Required for server-side Supabase reads/writes and Storage signing | Empty string | Gateway still starts, but `supabase_rest_*` writes/selects raise 503/return empty and media mirroring/signing is disabled. |
| `SUPPORT_EMAIL` | `web_gateway.py:39` | No | `info@morpheuswire.io` | Only changes user-facing contact text. |
| `SUPER_ADMIN_EMAILS` | `web_gateway.py:42` | No | Empty set | No bootstrap super-admin overrides. |
| `PROJECT_DIR` | `server.py:98`, `llm/agent_runner.py:75`, multiple `skills/*` | Yes for `server.py`; optional for most skills | Skills mostly fall back to `os.getcwd()` | `server.py` exits at startup if missing. Skills usually degrade to cwd-relative behavior; that can be wrong but not always fatal. |
| `SCREENWIRE_OWNER_USER_ID` | `server.py:110` | No | `PROJECT_DIR.parent.name`, then `""` for legacy flat layout | Media mirror ownership prefix may be wrong or disabled; backend otherwise starts. |
| `REPLICATE_API_TOKEN` | `server.py:114`, `graph/grid_generate.py:30` | Required for Replicate-backed image/video generation only | Empty string | Server boots, but Replicate handlers/grid generation fail when invoked. |
| `XAI_API_KEY` | `server.py:115`, `server.py:2015`, `run_pipeline.py:3328`, `run_pipeline.py:4570`, `llm/xai_client.py:144`, `graph/frame_enricher.py`, `graph/frame_prompt_refiner.py:39`, `graph/grok_tagger.py:46` | Required for Grok-backed agents/reasoning; optional for startup | Empty string | Server boots, `run_pipeline` skips Grok tagging/refinement in some branches, but `llm.agent_runner` and several graph utilities exit/fail when called. |
| `SCREENWIRE_ENABLE_MANIFEST_QUEUE` | `server.py:116` | No | Disabled | Server starts with the queue reconciler off and graph materialization remains authoritative. |
| `SW_PORT` | `server.py:2279`, `server.py:4917`, `llm/project_tools.py:433` | No | `8000` | Per-project backend binds to `8000` unless the gateway overrides it; wrong value breaks same-container internal routing. |
| `SW_SERVER_URL` | `run_pipeline.py:128`, `skills/graph_generate_assets:40`, `skills/sw_*` generation/read helpers | Conditionally required | `http://localhost:8000` | In managed mode, missing override sends skills/pipeline health checks to the wrong process (`localhost:8000` gateway) and can break internal calls. |
| `SCREENWIRE_APP_ROOT` | `run_pipeline.py:32` | No | directory containing `run_pipeline.py` | Mostly affects repo-relative path resolution. |
| `SCREENWIRE_VIDEO_CONCURRENCY` | `run_pipeline.py:138` | No | `2` | Only changes video generation parallelism. |
| `SCREENWIRE_VIDEO_REFINE_CONCURRENCY` | `run_pipeline.py:139` | No | `5` | Only changes prompt refinement parallelism. |
| `SCREENWIRE_VIDEO_RETRIES` | `run_pipeline.py:140` | No | `3` | Only changes retry count for video generation steps. |
| `SCREENWIRE_SKIP_SERVER_BOOT` | `run_pipeline.py:400`, `run_pipeline.py:451` | Conditionally required in managed server mode | Falsey/absent | If missing when `run_pipeline.py` is spawned by `server.py`, it may try to boot or wait on another server instead of reusing the managed one. Current `server.py` does set it. |
| `SCREENWIRE_RUN_ID` | `telemetry.py:13`, `skills/sw_generate_*`, `skills/sw_extend_video`, `skills/sw_fresh_generation` | No | Generated or empty | Telemetry correlation only; pipeline generates one if absent. |
| `SCREENWIRE_PHASE` | `telemetry.py:14`, `skills/sw_generate_*`, `skills/sw_extend_video`, `skills/sw_fresh_generation` | No | Empty string / runtime-set | Telemetry correlation only. |
| `XAI_PROMPT_CACHE_KEY` | `llm/agent_runner.py:24` | No | Derived from prompt/model | Only affects prompt cache reuse. |
| `SKILLS_DIR` | `llm/agent_runner.py:81` | No | `repo_root/skills` | Project-tool execution still works with repo default. |
| `SCREENWIRE_ENABLE_STORYBOARD_GUIDANCE` | `graph/feature_flags.py:15-17` | No | `False` | Feature flag only. |
| `SCREENWIRE_VIDEO_HTTP_TIMEOUT` | `skills/sw_generate_video:11`, `skills/sw_extend_video:12` | No | `1800` | Only changes client timeout for internal video calls. |
| `PYTHONPATH` | `web_gateway.py:1132` | No, but parent injects it | Existing env or empty | Missing injection can break subprocess module imports depending on working directory. |

## Pipeline subprocess rc=1 root cause hypotheses
1. Cold-replica stub directory is the most likely current root cause.
   Evidence: `bridge_select_project()` explicitly creates an empty directory when the authenticated row exists but this replica does not yet have the project files (`web_gateway.py:1173-1178`). `server.py` then launches `run_pipeline.py` against `PROJECT_DIR.name` (`server.py:1473-1487`). `run_pipeline.py` later hard-fails on missing `project_manifest.json`, missing `onboarding_config.json`, or missing story source (`run_pipeline.py:2898-2937`). That matches “rc=1 almost immediately” on Railway very well.

2. Missing `XAI_API_KEY` is the next most likely failure if phase 1-3 gets far enough to spawn an agent.
   Evidence: `llm.agent_runner._run_print_mode()` instantiates `SyncXAIClient()` unconditionally (`llm/agent_runner.py:67-75`), and `_BaseXAIClient` raises immediately when `XAI_API_KEY` is absent (`llm/xai_client.py:142-147`). This does propagate visibly to child stderr because `agent_runner.py` catches and prints the exception (`llm/agent_runner.py:179-188`).

3. A stale deployment that predates the `SCREENWIRE_PROJECTS_ROOT = PROJECT_DIR.parent` fix would also cause immediate rc=1.
   Evidence: the current repo now sets `child_env["SCREENWIRE_PROJECTS_ROOT"] = str(PROJECT_DIR.parent)` and comments that the old global root caused “Project not found” exits (`server.py:2281-2286`). If Railway is still running an older image, that prior bug is consistent with early death.

4. Pipe-buffer blockage in `server.py::_spawn_pipeline_phase_job` is unlikely in the current code.
   Evidence: the parent creates separate async pumps for stdout and stderr before waiting (`server.py:2245-2256`, `server.py:2298-2311`). This is the correct pattern and should prevent full-pipe deadlock.

5. `SCREENWIRE_SKIP_SERVER_BOOT` / `wait_for_server()` is probably not the culprit in the current repo.
   Evidence: both `start_server()` and `wait_for_server()` check the env var and return early (`run_pipeline.py:390-402`, `run_pipeline.py:445-453`). The child env is set in `server.py` before spawning the pipeline (`server.py:2277-2280`).

6. `_expand_includes()` does not fail silently, but it also does not hard-abort.
   Evidence: missing include files are logged as warnings and the original `{{include:...}}` token is left in place (`run_pipeline.py:634-642`). That can degrade prompt quality, but it is not a likely explanation for a near-immediate rc=1.

7. Silent non-zero exits are improved for pipeline jobs, but backend startup still lacks local tail context.
   Evidence: `_spawn_pipeline_phase_job()` records rolling stdout/stderr tails and includes the last few lines in `job["message"]` on non-zero exit (`server.py:2226-2243`, `server.py:2319-2329`). By contrast, gateway backend startup only reports exit code or timeout (`web_gateway.py:754-777`) and does not surface a captured stderr tail in-band.

## Suggested next actions
1. Lock down project routing immediately: require auth on `/runtime/*` and `/bridge/projects/{project_id}/cover`, remove cross-owner `resolve_project_dir()` scanning from request paths, and pass `owner_user_id` through every backend selection/proxy route.
2. Remove stub-directory creation from `bridge_select_project()` until real project rehydration exists. A hard 409/503 with “project data not present on this replica” is safer than starting a backend on an empty directory.
3. Add an explicit pipeline preflight before spawning `run_pipeline.py`: verify `project_manifest.json`, `source_files/onboarding_config.json`, story source presence, and `XAI_API_KEY` when phases 1-3 require agents.
4. Fix signed URL freshness so expired CDN URLs never win over origin URLs; return origin immediately when cached signatures are stale or expired.
5. Harden frontend workspace hydration: reject non-JSON API responses for API routes, validate `snapshot.project` before normalization, and avoid `ProjectWorkspace` polling until a runtime backend base URL is active.
6. Make the two Supabase migrations replay-safe by adding `drop trigger/policy if exists` guards, then test them with a second apply on a disposable Supabase project.
7. Improve startup diagnostics by capturing and surfacing the last N lines of backend stderr/stdout in `RuntimeManager.wait_until_ready()` failures so Railway incidents can be debugged without log scraping.
