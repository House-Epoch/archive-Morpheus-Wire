# AGENT_READ_HERE_FIRST

Priority 0 onboarding for agents working in the screenwire-pipeline.

## Required Snapshot Refresh

After major code changes or architectural decisions, refresh the mandatory repo snapshot entrypoint by running `docs\Architecture\run_architecture_reports.bat` on Windows or `bash docs/Architecture/run_architecture_reports.sh` on Linux/macOS. The generated stable entrypoint is `docs/Architectural_Report.md`.

## Read Order
1. **REMEMBER.md** — Architectural decisions, lessons learned, critical context
2. **Build spec** — `build_specs/cc_first_deterministic_spec.md` (1072 lines, the active implementation spec)
3. **PROJECT_STATUS/** — at repo root (`PROJECT_STATUS/ACTIVE_OBJECTS.md`) for current work items
4. **OBSERVABILITY.md** — where to read live error logs, Team Console usage tables, Railway stdout, and `/data` volume JSONL (read before debugging a production incident)
5. **MEDIA_DELIVERY.md** — how images/videos are served, Supabase Storage CDN + transform knobs, performance technique catalog, and the path to retiring the Railway volume (read before touching asset-serving code or the volume mount)
6. **CONCURRENCY_ROADMAP.md** — multi-user / concurrent-request hardening plan. Audit of current posture vs industry standard, eight tracked initiatives `OBJ-014`..`OBJ-021` (gunicorn workers, submit-disable sweep, BroadcastChannel, TanStack Query, Idempotency-Key, writer lease, retire polling, circuit breakers). Read before working on anything in the concurrency / UX-smoothness bucket.

## Active Pipeline (high level)

```
Phase 0  verify              run_pipeline.phase_0_verify
Phase 1  scene mapper        graph/scene_mapper.py  →  source_files/scene_map.json
         creative_coordinator agent (uses scene_map as authoring spine)
Phase 2  graph build:
         2a  cc_parser       deterministic Python — entities, frames, dialogue, edges
         2b  frame_enricher  parallel Grok per-frame — cast + prop blocking
         2b.5 grok_tagger    Grok cinematic tag per frame
         2c  validators      continuity_validator, video_direction_validator
         2d  prompt_assembler + materializer
Phase 3  Replicate assets    cast composites, location grids, props, storyboards
Phase 4  frame composition   per-frame nano-banana-pro
Phase 5  video clips         per-frame grok-imagine-video
Phase 6  export              ffmpeg stitch  →  video/export/*_final.mp4
```

REMEMBER.md notes the architecture decisions behind each phase.

## Replicate Model References

These fragment files are the source inputs for the generated repo-root
`API_REFERENCE.md`. Rebuild with `python3 build_api_reference.py` or run
`python3 build_api_reference.py --watch` while editing files in this directory.

| Document | Model | Type | Cost |
|----------|-------|------|------|
| [replicate_p-image.md](replicate_p-image.md) | PrunaAI P-Image | Text-to-image | $0.005/image |
| [replicate_p-image-upscale.md](replicate_p-image-upscale.md) | PrunaAI P-Image-Upscale | Image upscaling | $0.005–$0.01/image |
| [replicate_nano-banana-2.md](replicate_nano-banana-2.md) | Google Nano Banana 2 (Gemini 3.1 Flash) | Text-to-image / Editing | See doc |
| [replicate_nano-banana-pro.md](replicate_nano-banana-pro.md) | Google Nano Banana Pro (Gemini 3 Pro) | Text-to-image / Editing | $0.15–$0.30/image |
| [replicate_grok-imagine-video.md](replicate_grok-imagine-video.md) | xAI Grok Imagine Video | Image-to-video | See doc |

## External APIs
- **xAI (Grok)** — Creative Coordinator reasoning, parallel prose workers, frame enrichment, cinematic frame tagging, and vision refinement
- **Replicate** — Image generation (p-image, nano-banana), video generation (grok-imagine-video)

Historical note: older docs may still mention Anthropic Opus / Haiku for Phase 1 or frame enrichment. That is not the active runtime path.
