# Architecture Workflow

`docs/Architectural_Report.md` is the stable architecture snapshot entrypoint
for agents and reviewers. After major code changes or architectural decisions,
refresh it with:

```bat
docs\Architecture\run_architecture_reports.bat
```

```bash
bash docs/Architecture/run_architecture_reports.sh
```

The generated snapshot must include representative codebase context and
instruction material such as `docs/AGENT_READ_HERE_FIRST/`, while excluding `.env`,
`.env.*`, secrets, generated runtime artifacts such as `.test-artifacts/`,
`.local/`, and media outputs. The generator snapshots tracked repo files only so
untracked local work is not published through architecture artifacts.

Local parity rule: local usage is deprecated as a product runtime.
`bin/local-dev.sh` exists only to mirror the Railway web/worker split. Local
workers do not claim configured Supabase queue jobs unless explicitly enabled. Set
`SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS=1` only when intentionally testing live
deploy-parity claims; those claims are stamped with
`SCREENWIRE_WORKER_NAME=local-...` and `SCREENWIRE_WORKER_ORIGIN=local-dev`.
Direct non-hosted worker starts are passive unless
`SCREENWIRE_ALLOW_QUEUE_CLAIMS=1` is set.
Authenticated project routes must treat Supabase ownership/project rows as the
source of truth; local project directories are cache only after cloud
authorization succeeds. The old flat `PROJECTS_ROOT/{project_id}` layout and
read-side local asset/media backfills are no longer supported.
Bare `pytest` is configured by `pytest.ini` to collect the canonical `tests/`
suite only; local `experimenting/` worktrees are not default check inputs. Live
smoke and probe harnesses must use the same Supabase-backed auth path. The live
pipeline smoke is always active in the default suite; that run loads repo `.env`
then `.env.local`, requires
`TEST_ACCOUNT_USER` / `TEST_USER_PASSWORD` or the
`MORPHEUSWIRE_DEV_USER_EMAIL` / `MORPHEUSWIRE_DEV_USER_PASSWORD` aliases, signs
in through Supabase Auth, and bootstraps through the gateway before any local
sidecar operation. Missing auth or live-stack readiness is a failing live test,
not a local-only fallback.

Pipeline snapshot rule: the active story-to-graph contract is the Phase 1
hermetic manifest writer, which asks `grok-latest` for strict JSON construction
blocks in a skeleton pass plus per-beat frame waves. The runtime deterministically
projects those blocks to `creative_output/manifest.md` for the current parser;
model-authored delimiter/DSL output is retired. Retired outline/prose artifacts
are compatibility data only and should not be described as the active graph
source in refreshed architecture reports. Phase 2 is mandatory Stage 2
node-REP frame-contract authoring; the retired prose REP fallback, graph
healers, schema auto-coercion, entity enricher, guiding agents, QA tidy agent,
and prose counterwave stack are removed. Phase 3 owns deterministic parse plus
prompt assembly/materialization only; project cover art is generated in Phase 4
with the reference pack. Phase 5 does not inject previous-frame continuity
ladder/lookback media into frame prompts.

Pipeline dispatch rule: server and worker subprocesses enter through
`pipeline/orchestrator.py`. The root `run_pipeline.py` entrypoint is deleted;
remaining compatibility helpers live in `pipeline/legacy_runner.py` during the
phase split and should not be added as a new subprocess dispatch target.

Phase-6 video snapshot rule: describe video generation as bundle-aware. The
planner writes `video/bundles/vpb_*.json`, freezes dialogue-boundary
exceptions, may use REP visual-push decisions over rendered frame images, and
generates one `video/clips/bundles/{bundle_id}.mp4` for multi-frame pushes.
Phase 7 consumes `manifest.frames[].videoPath` before filename fallbacks and
de-dupes adjacent repeated bundle clip paths.

Timeline media-view snapshot rule: image and prompt views are frame-indexed,
but video view is generated-clip-indexed. The workspace API annotates
contiguous frames that share a clip with `videoPush*` metadata, and the studio
renders those as one wider video segment instead of forcing clip output to
align 1:1 with frame thumbnails.

Dialogue-extension snapshot rule: Phase 6 uses Whisper transcription when
available to verify dialogue completion. The default provider is Replicate
`vaibhavs10/incredibly-fast-whisper` through `REPLICATE_API_TOKEN`, with OpenAI
Whisper selectable through `SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER`.
It subtracts transcribed spoken words from the authored line, extends from the
last three seconds of the current clip, and repeats until the line or ending
phrase is complete, capped by `SCREENWIRE_VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS`.
If a generated continuation produces no new matched authored words, the loop
stops instead of issuing the same remaining-dialogue prompt again.

Rebuild architecture snapshot rule: `docs/AGENT_READ_HERE_FIRST/` is now the
small first-read instruction surface aligned to the Morpheus redesign document
and REP definition. Architecture reports should describe Phase 3 prompt
assembly as direct `FrameNode` / prompt-node flow. Deleted packet/storyboard
concepts must not be documented as active runtime architecture.

Admin Console reporting rule: LLM/API/media generation spend is
project-attributed from `screenwire_token_usage`, not inferred from handler
names on usage jobs. Mechanical project reporting lives in
`web/team_console_mechanics.py` and combines token cost, image/video generation
metadata, prompt-input metadata, onboarding/source text size, pipeline events,
usage jobs, and infra sessions for the Costs and Projects tabs.
