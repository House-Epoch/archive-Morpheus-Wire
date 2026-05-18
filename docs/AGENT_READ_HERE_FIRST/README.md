# AGENT_READ_HERE_FIRST

Priority 0 onboarding for agents working on the Morpheus Wire web-deployed pipeline.

## Required Snapshot Refresh

After major code changes or architectural decisions, refresh the mandatory repo snapshot entrypoint by running `docs\Architecture\run_architecture_reports.bat` on Windows or `bash docs/Architecture/run_architecture_reports.sh` on Linux/macOS. The generated stable entrypoint is `docs/Architectural_Report.md`.
The snapshot must include representative codebase and instruction material while excluding secrets, generated runtime artifacts such as `.test-artifacts/`, generated media, and local project outputs.
Ignored experimentation trees such as `experimenting/` and local service temp directories such as `supabase/.temp/` are excluded from the generated snapshot.

## Read Order
1. **REMEMBER.md** — Architectural decisions, lessons learned, critical context
2. **Build spec** — `docs/build_specs/cc_first_deterministic_spec.md` (1072 lines, the active implementation spec)
3. **Project status** — `docs/PROJECT_STATUS/ACTIVE_OBJECTS.md` for current work items
4. **OBSERVABILITY.md** — where to read live error logs, Team Console usage tables, Railway stdout, and `/data` volume JSONL (read before debugging a production incident)
5. **MEDIA_DELIVERY.md** — how images/videos are served, Supabase Storage CDN + transform knobs, performance technique catalog, and the path to retiring the Railway volume (read before touching asset-serving code or the volume mount)
6. **CONCURRENCY_ROADMAP.md** — multi-user / concurrent-request hardening plan. Audit of current posture vs industry standard, eight tracked initiatives `OBJ-014`..`OBJ-021` (gunicorn workers, submit-disable sweep, BroadcastChannel, TanStack Query, Idempotency-Key, writer lease, retire polling, circuit breakers). Read before working on anything in the concurrency / UX-smoothness bucket.

## Phase-3 Loop & Dead-letter Recovery (2026-04-24)

Three code paths reinforce each other to form the previously-observed
"Phase 3 refuses to end and restarts in a loop" symptom. **Fix is live as
of 2026-04-24** — if you see a project stuck with repeated
`worker_job_dead_lettered` events, the operator recovery is:

1. **Inspect**: Read the most recent `screenwire_pipeline_jobs` row for
   the project.
   - `payload.dead_lettered = true` with `failure_cause = 'attempts_exhausted'`
     ⇒ the reclaim cap was hit (WORKER_MAX_ATTEMPTS=5).
   - `payload.failure_cause = 'phase_3_references_blocked'` ⇒ the new
     Phase-3 partial checkpoint fired (`manifest.phase_3.status = 'blocked'`
     in the project artifact mirror + Supabase Storage). Reference assets
     are incomplete and need to be healed **before** retrying.
   - `payload.failure_cause = 'worker_hydrate_incomplete'` ⇒ the
     pre-flight hydrate check found `project_manifest.json` or
     `source_files/onboarding_config.json` missing after the retry pass.
     The logical-path rehydrate in `persistence.assets.Assets.hydrate_project_tree`
     could not recover — verify `screenwire_project_assets` has valid
     rows for both paths.

2. **Clear**: `POST /api/projects/{project_id}/workers/{worker_id}/clear-failure`.
   This is a mandatory explicit step — the old behavior where /retry
   silently re-queued dead-lettered rows is **blocked by a 409** now.
   Clear-failure resets `attempt_count=0`, wipes `payload.dead_lettered`,
   stamps `payload.prior_failure_cause` for audit, and logs a
   `worker_job_failure_cleared` pipeline event.

3. **Retry**: `POST /api/projects/{project_id}/workers/{worker_id}/retry`.
   With the row cleared, the spawn path now runs the normal enqueue
   upsert with `attempt_count=0` + `next_eligible_at=null`, and the
   hardened claim RPC (migration `20260424093054_phase3_claim_rpc_dead_lettered_guard.sql`)
   enforces the cap on queued rows in addition to the reclaim branch.

**Manifest schema note**: `manifest.phases.phase_N.status` now has a
fourth value `'blocked'` (alongside `queued`, `ready`, `running`,
`complete`). A blocked phase is terminal-but-not-advanceable — see
`server._phase_blocked()` / `_next_pipeline_target()` — and stores a
`blockedReason` + `blockedDetails` dict for UI display. `advance_phase`
clears these keys on healed re-run.

## Web-Deploy Parity (bin/local-dev.sh)

Railway runs two services from the same Dockerfile, differentiated by
`SCREENWIRE_SERVICE_ROLE={web,worker}`. Running `python3 -m web.sidecar_app`
alone locally bypasses the queue/claim-RPC/reclaim code paths — the
exact surface the Phase-3 loop lived in. Local usage is deprecated as a
product runtime; use `bin/local-dev.sh` only as a deployment-parity harness:

```bash
bin/local-dev.sh              # sidecar + worker + gateway (mirrors Railway)
bin/local-dev.sh web          # web.sidecar_app sidecar only (:8000)
bin/local-dev.sh worker       # supabase_pipeline_worker.py only
bin/local-dev.sh gateway      # web.gateway only (:3000)
```

`/data` scaffolding is created automatically, with a `$HOME`-based
fallback if `/data` is root-owned. Supabase credentials are loaded from
`.env.local` if present. Local-dev does not claim configured Supabase queue
jobs unless explicitly enabled. When enabled, local claims are stamped with
`SCREENWIRE_WORKER_NAME=local-...` and `SCREENWIRE_WORKER_ORIGIN=local-dev`
so operators can separate local and deployed workers in job rows/logs. Set
`SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS=1` only when you intentionally want live
deploy-parity claims. See `bin/local-dev.sh` for the full contract. Direct
non-hosted worker starts are also passive by default; set
`SCREENWIRE_ALLOW_QUEUE_CLAIMS=1` only for an intentional queue-consuming
worker outside Railway.

Do not reintroduce cloud-to-local permissive fallbacks on authenticated
project routes. If Supabase project ownership lookup, project row listing, or
queue enqueue fails, the local host must fail the same way a cold Railway web
pod fails. Local disk is only a cache after cloud authorization succeeds, not
an authority for tests. The old flat local project layout and read-side local
asset/media backfills are no longer supported. Normal generation paths must
upload explicitly, then serve through Supabase rows/signed URLs.

## Active Pipeline (high level)

```
Phase 0  Onboard                         pipeline.orchestrator -> pipeline.legacy_runner.phase_0_verify
Phase 1  Hermetic Manifest               Grok 4.2 skeleton pass + per-beat frame waves → creative_output/manifest.md
Phase 2  Manifest Reuse Gate             validate the single manifest document; no enrichment rewrite
Phase 3  Graphing                        cc_parser → deterministic manifest tokens/tags → validators → prompt_assembler
Phase 4  Reference Image Populate        cast composites, location grids, props, cover art
Phase 5  Frame Generation                per-frame nano-banana-pro composition
Phase 6  Video Generation                REP visual-push bundles -> grok-imagine-video clips/extensions
Phase 7  Video Export                    ffmpeg stitch  →  video/export/*_final.mp4
```

Server and worker subprocesses enter through `pipeline/orchestrator.py`.
The root `run_pipeline.py` entrypoint is deleted; the remaining compatibility
surface lives in `pipeline/legacy_runner.py` while the phase split finishes.

REMEMBER.md notes the architecture decisions behind each phase.

All normal-path LLM interpretation happens in the Phase 1 hermetic manifest
writer before Phase 3 graph construction. The retired outline/prose path
(`outline_skeleton.md`, `scene_packs/`, `creative_output.md`) is compatibility
only and must not be treated as the active runtime contract. Phase 2 is now a
manifest reuse/quality gate, not a second enrichment writer. Creative/narrative
edits are text-first against `creative_output/manifest.md`.
Morpheus Agent QA is the existing
`intent == "chat"` tier; Morpheus Agent Action is the existing
`intent == "execute"` tier. Action tools edit `creative_output/` text
documents and mark Phase 3+ dirty so the graph rehydrates deterministically
from manifest language. Do not mutate graph JSON directly for story changes.

## Phase-6 Video Bundle Contract

Video generation is no longer strictly one output per frame. Phase 6 now plans
deterministic `video/bundles/vpb_*.json` records from `frame_order`, dialogue
spans, continuity markers, and REP visual-push decisions over the rendered
frame images. Dialogue is the hard boundary rule: continuous frames sharing the
same dialogue can be bundled, but different dialogue sets split the push.

For multi-frame pushes, Phase 6 generates one clip at
`video/clips/bundles/{bundle_id}.mp4` and assigns that path back to every frame
in the bundle. Phase 7 reads `manifest.frames[].videoPath` first and de-dupes
adjacent identical paths so a shared push is stitched once. The current frame
image remains the primary video input; bundle reference images include bounded
neighbor frame refs plus one cast grid/composite instead of a long list of cast
images.

Workspace timeline data carries the same non-1:1 contract through
`videoPush*` fields. Image/prompt timeline views remain frame-indexed; video
view is clip-indexed and groups adjacent frames that share one generated clip
into a single visible segment.

Dialogue clips are Whisper-verified when transcription credentials are
available. Phase 6 defaults to Replicate
`vaibhavs10/incredibly-fast-whisper` via `REPLICATE_API_TOKEN`; set
`SCREENWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER=openai` to use OpenAI
Whisper instead. It extracts audio, transcribes it, subtracts the spoken prefix
from the authored dialogue, and extends from the last three seconds of the
current clip using only the remaining unsaid words. The loop continues until
the full line or configured ending phrase is green, bounded by
`SCREENWIRE_VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS`.

## Replicate Model References

These fragment files are the source inputs for the generated
`docs/API_REFERENCE.md`. Rebuild with `python3 scripts/build_api_reference.py`
or run `python3 scripts/build_api_reference.py --watch` while editing files in
this directory.

| Document | Model | Type | Cost |
|----------|-------|------|------|
| [replicate_p-image.md](replicate_p-image.md) | PrunaAI P-Image | Text-to-image | $0.005/image |
| [replicate_p-image-upscale.md](replicate_p-image-upscale.md) | PrunaAI P-Image-Upscale | Image upscaling | $0.005–$0.01/image |
| [replicate_nano-banana-2.md](replicate_nano-banana-2.md) | Google Nano Banana 2 (Gemini 3.1 Flash) | Text-to-image / Editing | See doc |
| [replicate_nano-banana-pro.md](replicate_nano-banana-pro.md) | Google Nano Banana Pro (Gemini 3 Pro) | Text-to-image / Editing | $0.15–$0.30/image |
| [replicate_grok-imagine-video.md](replicate_grok-imagine-video.md) | xAI Grok Imagine Video | Image-to-video | See doc |

## External APIs
- **xAI (Grok)** — Creative Coordinator reasoning, REP parallel prose workers, optional repair-only frame enrichment, and vision refinement
- **Replicate** — Image generation (p-image, nano-banana), video generation (grok-imagine-video)

Historical note: older docs may still mention legacy Phase 1 or frame-enrichment providers. That is not the active runtime path.
