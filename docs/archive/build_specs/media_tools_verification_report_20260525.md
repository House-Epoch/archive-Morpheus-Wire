# Media Tools Verification Report - 2026-05-25

## Scope

Verified the currently declared Media-Tools functionality on the `Media-Tools`
PR branch against a real test-user project through the local frontend and
REP-Box browser sandbox.

Primary project:

- User id: `9835f239-5a5d-4797-a1b2-b3f8915e6e44`
- Project id: `codex_state_probe_20260525t024541z_1779677142613_01ksegc7jnfxdtyhxt4tsg0yef`
- Local project root: `/home/nikoles16/.morpheuswire-local-data/projects/9835f239-5a5d-4797-a1b2-b3f8915e6e44/codex_state_probe_20260525t024541z_1779677142613_01ksegc7jnfxdtyhxt4tsg0yef`

Runtime surface:

- REP-Box browser sandbox: `http://127.0.0.1:8010`
- Studio frontend: `http://host.docker.internal:5173/?surface=studio`
- Gateway/web base: `http://127.0.0.1:3000`
- Sidecar: `http://127.0.0.1:8000`
- Frontend bridge base remains gateway-backed. In Vite dev, `/bridge/*`
  stays relative and proxies through the gateway; it must not point directly
  at the sidecar.

## Live Checks Completed

### Auth and Workspace Load

- Signed into the studio as the test user through the real frontend auth flow.
- Opened the project workspace through the project library.
- Confirmed the timeline toolbar surfaced Select, Gap, Mass Edit, Image,
  Prompt, Video, and Display Dialogue controls.

### Frame Edit, Regenerate, Revert, and History

- `f_001` edit was dispatched through the bridge and committed to the
  conventional head path `frames/composed/f_001_gen.png`.
- Revision history was opened from the UI and `rev_0` was restored.
- `f_002` regenerate was triggered through the UI context menu and produced a
  new head plus a revision entry.
- `f_003` edit was triggered through the UI edit modal and produced a new
  head plus a revision entry.
- Signed URL access for mutated image heads was verified through Supabase
  Storage probes.

### Mass Edit

- Dispatched a `mass_edit` operation scoped to `f_004`.
- Job completed successfully with `mass_edit complete: 0 frames edited`.
- The evaluator ran and returned `needs_edit: false`, so the no-op outcome was
  expected for that frame.

### Add Frame

- Used the Gap tool in the UI and added a new frame at the gap after `f_004`.
- The new frame landed as `f_007` at `sequenceIndex: 4`.
- Local manifest grew from 6 frames to 7 frames.
- Local output `frames/composed/f_007_gen.png` existed and was uploaded.

Persistence bug found and fixed:

- Initial live check showed Supabase Storage still had the old
  `project_manifest.json` with 6 frames even though the local manifest had
  `f_007`.
- The bridge now syncs Add Frame outputs by uploading the generated image,
  `project_manifest.json` when manifest splice succeeds, and
  `graph/narrative_graph.json` when graph splice succeeds.
- Re-checked remote Storage after repair:
  - remote manifest frame count: `7`
  - remote `f_007` present: `true`
  - remote `f_007.sequenceIndex`: `4`
  - remote `f_007.addedVia`: `media-tools.add_frame`
  - remote `f_007` signed URL probe: `206 Partial Content`

### Extend Clip

- Used the Gap tool UI to open Extend for `f_006`.
- Submitted a 1-second extension.
- The modal entered `Extending...` and completed without surfacing an error.
- Verified persistence after completion:
  - local head `video/clips/f_006.mp4` exists
  - previous head archived at `video/clips/.revisions/f_006/f_006_rev_0.mp4`
  - local promoted head size: `2519448` bytes
  - archived previous size: `2516021` bytes
  - remote row size for `video/clips/f_006.mp4`: `2519448` bytes
  - remote signed URL probe: `206 Partial Content`

### Transition Clips

- Used the Gap tool UI to open Transition for the adjacent `f_005 -> f_006`
  pair.
- The modal opened and built the expected Seedance request path.
- A manual test with explicit `duration_seconds: 2` failed upstream with:
  `Duration must be between 4 and 15 seconds, or -1 for intelligent duration.`
- Confirmed the intended contract in code:
  - default is `-1`
  - the modal starts with "Let model choose" checked
  - when auto duration is checked, the request sends `duration_seconds: -1`
  - explicit manual duration is validated as `4..15`
- A full successful transition generation was not completed after that provider
  rejection before the verification session was interrupted.

## Automated Checks

Ran focused checks around the touched media-tools surface:

- `python3 -m py_compile web/routes/media_tools.py pipeline/agent/skills/media_tools/add_frame.py pipeline/agent/skills/media_tools/transition_clips.py`
- `pytest tests/test_media_tools_review_regressions.py tests/test_media_tools_revisions_and_splice.py tests/test_media_tools_import_rules.py tests/test_media_tools_schemas.py`
  - result: `50 passed`
- `npm run build:web` from `apps/morpheus-studio`
  - result: TypeScript and Vite production build completed
- Follow-up focused validator check:
  - `pytest tests/test_media_tools_review_regressions.py -q`
  - result: `16 passed`

## Residual Findings

- Project-library cover requests produced repeated `401` responses for
  `/bridge/projects/{id}/cover` image loads. This was observed while checking
  the media tools but is separate from the media mutation routes.
- Workspace logs also showed missing signed-url rows for some prop variants,
  for example `props/generated/prop_brass_locket_glowing_blue.png` and
  `props/generated/prop_field_radio_cracked_sparking.png`.
- After returning to the project library during the interrupted transition
  retry, the browser showed `Runtime backend unavailable` and REP-Box recorded
  transient `502` responses for runtime workspace/worker calls. Gateway health
  still returned healthy from the host.

## Current Assessment

- Verified end-to-end through UI and Storage: edit, regenerate, restore
  history, mass edit dispatch/status, add frame, and extend clip.
- Add Frame cloud persistence was a real issue and is now covered by route
  sync behavior plus regression tests.
- Seedance transition default should remain `-1`. Explicit manual values must
  be `4..15`; `2` is invalid per the provider response.
- Transition still needs one clean successful live run using default `-1` or a
  valid explicit `4..15` value to close the live verification loop for the
  woven transition output.
