# BUILD NOTES — JOB MW-1 (Morpheus media layer)

Branch `samo_build_mw1` (from `samo` @ 6963013). Spec: `docs/samo/` only; file 12 is the master, newest Oct 19 decisions win.
Nothing was deployed; no live Supabase or Railway was touched; nothing was merged or pushed to `samo` or `main`.

## What was built

### 1 · Deletions (contract §6)
Removed tools: `graph_node`, `save_graph`, `run_graph_batch`, `read_graph`, `query_graph`, `get_chr_window_graph`, `get_time_window`,
`get_story_node`, `write_story_node`, `update_story_node`, every `vault_*` (+ `complete_level`), `list/read/write_document`, every
`*_agent_task` (+ `get_agent_runner_status`), `plan_moodboard`, `plan_board`.
Also removed, because they only worked on Morpheus's own story store (simplest option consistent with "no own story store"):
`list_projects`, `create_project`, `open_project`, `open_workspace`, `get_project_context`, `generate_story_bible`, `questionnaire`,
`verify_workspace`, `get_project_state`, `complete_stage`, `reopen_stage`, `set_cut`, `create/read_workflow_plan`, `run_workspace_snapshot`,
`run_story_bible`, `compile_media_prompt`, `plan_plate/clip/page/cover/clip_edit/voiceover`, `tag_reference_image`, `compose_ingredient_sheet`.
Removed modules: `graph.js`, `vault/*`, `workspace.js`, `agent-task-runner.js`, `execution/plates.js`, `reference-assets.js`,
`temporal-appearance.js`, `media-style.js`, and the `morpheus_story_atom` skill (graphing is Story Atom's `story_atom_skill`).
KEPT per §6: `set_master_audio`, `set_clip_audio` (now workspace-scoped), the provider job loop, waves.

### 2 · Keyed off Story Atom ids (`migrations/20261019000000_mwcp_v14_samo_media_layer.sql`)
- Drops the story store (`mwcp_story_*`, `stage_state`, `level_pass`, `vault_queries`, `documents*`, `agent_tasks`) and `mwcp_projects`
  (07: wipe-and-rebuild pre-approved; DEPLOYMENT v0.2 does not keep `mwcp_projects`).
- Rebuilds `mwcp_media`, `mwcp_selections`, `mwcp_node_media`, `mwcp_waves`, `mwcp_execution_jobs/events/inputs` keyed by
  `project_id text` = the Story Atom project id, validated as full-word lowercase snake_case. Nodes, workspaces, slots and time points
  are Story Atom ids too (`time_point_0001` form).
- Ids Morpheus mints itself are snake_case `<word>_<32 hex>`: `media_…`, `link_…`, `job_…`, `wave_…`. Storage keys are
  `<project_id>/<media_id>/<file>`.
- SQL gateways now take the owner the service resolved (`p_owner`) instead of a token hash (local OAuth or the shared token);
  every function is service_role only, RLS owner policies on every table. OAuth and provider tables are unchanged.

### 3 · Handoffs (`src/core/story-atom.js`, `src/core/internal.js`, `src/core/tools/flags.js`, `src/core/tools/waves.js`)
- `raise_flag` (MW → SA): MCP tool + used internally for every failure (provider failure, refused/unlinkable output, tagging failure,
  dialogue incomplete / check unavailable, undispatchable job, Story Atom unreachable). Payload `{project_id, source:"system", kind, node, message}`.
- `stale_set` (SA → MW): pulled from Story Atom for a workspace; marks links stale locally (`mark_stale`) and feeds the `rebuild` wave.
- `rebase_choices` (SA → MW): MCP tool and `POST /internal/rebase_choices`. Records each choice; KEEP OLD makes the version before the
  rebase current again (nothing deleted); REBASE returns the rebuild list from `stale_set` in build order with its estimate; EDIT ONLY
  rebuilds nothing. Running the rebuild is the `rebuild` wave (needs APPROVE).
- `frame_flag` (MW → SA): MCP tool records + hands `{time_point, value}` to Story Atom; `POST /internal/frame_flag` (the FRAME REVIEW
  press arriving via Story Atom) additionally approves the frame's prepared `frame_regenerate` job at once (regenerate press = approval).
  The model-facing tool never approves.
- `link_media` (MW → SA): every clean link is handed over with `{node, media_id, role, workspace_id, time_point, rebase}` (+ `project_id`, `link_id`).
- `estimate_wave` / `request_wave_approval` / `read_wave` → required_media scoped to a workspace: items come from Story Atom's
  `required_media(workspace_id)` (`[{node, slot, kind}]`), priced from the route table; wave `rebuild` comes from `stale_set`.
  No ceiling, no reservation, no ledger (01 rules 5, 12). An approved item admits at most `max_jobs` non-cancelled jobs (image: job + one
  retry; clip: clip + its one extension). APPROVE arrives as `POST /internal/approve` (`{wave_id|job_id, manifest_hash, expected_version}`);
  the homepage `/operations/*` approval stays as a fallback. There is no MCP approval tool.

### 4 · Media job queue (`mwcp_usurp`, `src/core/queue.js`)
Jobs carry `output_key` and `request_seq`. A newer request for the same output cancels older ones still queued (`prepared`/`approved`,
`error_code: superseded`, `superseded_by`); a running one finishes. Results link with their job's `request_seq`, so a slower older result
lands in version history (not current) and never overtakes a newer one. `queueRunner` (enable with `QUEUE_RUNNER_ENABLED=true`,
`QUEUE_INTERVAL_MS`, needs `PROVIDER_DISPATCH_ENABLED=true`) submits approved jobs and collects running ones; a job it cannot submit is
cancelled (nothing spent) and flagged.

### 5 · Story Atom down
Any failed call (network error, timeout, 5xx) marks Story Atom down; a probe each runner tick or any success marks it up. While down:
running jobs are still collected and stored, their links/flags/frame flags are held in `mwcp_outbox`; nothing new starts (runner skips,
`execute_provider_job` refuses `story_atom_unavailable`); after 60 s one `story_atom_unreachable` flag per affected project is held.
On return the outbox is flushed in order, links are marked synced, and the queue resumes. `service_status` reports `connected | reconnecting`.

### 6 · Shared service token
`SERVICE_TOKEN` (≥ 32 chars) and `SA_INTERNAL_URL` from env only; constant-time comparison; never in code (a test scans `src/`).
MW → SA: `Authorization: Bearer <SERVICE_TOKEN>` + `X-User-Id: <user id>`. SA → MW: `/internal/*` routes require the same pair
(404 when `SERVICE_TOKEN` is unset). With both variables set, `/mcp` verifies the ONE shared sign-in token with Story Atom
(`POST {SA}/internal/verify_token`, cached 60 s) and local OAuth tokens are not accepted; without them the local OAuth path stays (dev/tests).

### 7 · Whisper dialogue check + ONE automatic extend (`src/core/execution/dialogue.js`, `checkClipDialogue` in `jobs.js`)
After a `clip` is ingested: transcribe, compare word for word in order per time point (fillers allowed between words), strike complete
time points. At the first missing one: trim the last 3 s (FFmpeg), store it as an internal working file, and admit ONE `clip_extend` job
under the clip's approval (unique index on `extension_of`) with prompt `Finish scene dialogue.` + unstruck lines + the clip's
`tag_details`, same 480p/audio settings. Still missing after the extension → flag with the exact "no further extensions until you
approve" message. Every check is recorded in `mwcp_dialogue_checks`. Whisper = `WHISPER_URL` (OpenAI-compatible transcription endpoint,
optional `WHISPER_API_KEY`, `WHISPER_MODEL`); FFmpeg = `FFMPEG_PATH` or `ffmpeg` on PATH. Unavailable → recorded + flagged, never guessed.

### 8 · Tagged + clean copies (`src/core/execution/links.js`, `image-preparation.js`)
Linking a reference/icon/state/sheet makes a tagged copy (name in a black box, top right; the style reference gets a diagonal yellow
STYLE REFERENCE ONLY band), stored as its own media (`variant: tagged`, `clean_media_id`) and linked to the same node/role/slot/workspace/time
point. Generation inputs are swapped to the tagged copy; `list_media`, `list_node_media` (default), previews, delivery and the portal show
clean copies only (`get_media_delivery` refuses a tagged id). Only clean links are handed to Story Atom. Tagging failure → flag.

### 9 · Route table (`src/core/execution/routes.js`) and sweep
Seedream 5 Flash: `cast_turnaround`, `prop_grid`. Nano Banana 2.1 (fallback GPT Image 2.5 flare medium): every edit/multi-ingredient route
(identity_variant, cast_state, person_age, wardrobe, condition, prop_mode, location_draft/icon/final, location_state, place_landmark,
sublocation, tour, style_transfer, cover_edit, storyboard, frame_edit, frame_regenerate). GPT Image 2.5 flare high 2:3 (fallback Nano
Banana): `comic_page`. Seedance 2.5 omni_reference 480p native audio ≤ 30 s: `clip` (+ `clip_extend`). text2speech_v2 ElevenLabs: `voiceover`.
Old names (Soul 2, Z Image, Grok Video, Kling, Seed Audio, moodboard_sample, GPT boards) are gone from `skills/` and `src/` (test-enforced).
All registered skills were rewritten to the new tool surface and flow.

## Tests
`npm test` (builds `build-data`, then `node --test tests/*.test.js`), Node 24.22, PGlite real SQL, fake Story Atom and fake Higgsfield servers:
**77 tests: 76 pass, 0 fail, 1 skipped** (`core-sync`, skips by design in the canonical repo).
New: `story-atom.test.js`, `queue.test.js`, `flags.test.js`, `waves.test.js` (rewritten), `fake-story-atom.js`, `fake-higgsfield.js`.
Ported: `database`, `security`, `execution`, `provider-io`, `mcp`, `surfaces`, `skills`, `oauth`. Deleted with their features: `story`,
`vault`, `graph`, `vault-time-spine`, `agent-*`, `plates`, `reference-assets`, `state-first-board-references`, `temporal-appearance`.
Baseline before the job: 3 failing tests (route/price drift); those tests were replaced.

## Choices made where the spec is silent (simplest consistent option)
1. **Handoff transport.** HTTP JSON over `SA_INTERNAL_URL`: `POST /internal/{verify_token, required_media, stale_set, link_media, raise_flag, frame_flag}`
   on Story Atom; `POST /internal/{rebase_choices, frame_flag, approve}` + `GET /internal/health` on Morpheus. User header `X-User-Id`.
   Arrows in 01 §3 read as data direction: required_media/stale_set are pulled by MW.
2. **Ids.** Project/workspace/node ids are opaque Story Atom snake_case strings; user ids are uuids (Supabase auth users, shared DB).
   `slot` = route name; `kind` is carried, not interpreted. `frame_flag` also carries `project_id` and `workspace_id` (a time point alone is not unique).
3. **Link roles:** reference, icon, state, sheet, frame, board, clip, comic_page, cover, style_ref, audio_track, voiceover.
4. **Tag label** = `label` sent with the link, else derived from the node id (`character_evan_mercer` → "Evan Mercer").
5. **Verify-token response** `{active, user_id, scopes?}`; missing scopes → all four Morpheus scopes.
6. **Prices** not in the board: Nano Banana 4K storyboard 3, Seedance video_edit 3/s (from the existing dated table); a clip's estimate
   includes its 3 s extension; unknown clip length prices 30 s. Seedream model id assumed `seedream_5_flash`.
7. **Owner of a project:** Morpheus scopes every row to (project id, owner); it does not ask Story Atom who owns a project id.
8. Retry after a failed automatic check is allowed by `max_jobs` but not counted in the estimate.

## Independent review (fixed)
A separate review of the diff found, and this branch fixed: wave jobs now bind tool, a named model and every priced argument (a
1080p or model-less job inside an approved wave is refused); NULL-safe `prepare_extension` guards with the clip's tool and model; the
FRAME REVIEW press approves only a `prepared` `frame_regenerate` job of the same workspace, tool and route models; a clean reference with
no tagged copy is refused as a generation input (`media_not_tagged`); tagged links keep their clean link's request order; non-current
(late) results are not announced to Story Atom; new handoffs queue behind held ones; an outbox item rejected 5 times stops blocking;
`verify_token` rejections are 401 (sign in again), not 503; newest-wins prepare is serialized per output; re-linking refreshes request
order; A1 must be a ready audio item; the portal hides working files.

## Known gaps (from the review, not fixed here)
- One tagged copy per clean image: the same image linked to two nodes (or a renamed node) reuses the first label.
- Owners can read their own tagged rows through PostgREST (`authenticated` select); storage objects stay private.
- Post-ingest steps (link handoff, tagging, dialogue check) run after `ingest_complete`; if one throws, a retry of collect does not redo
  them (no reconciliation scan yet).
- A running job whose collect keeps failing (e.g. refused output origin) stays in the runner's scan; no backoff yet.
- The outbox flush is single-process (no row claim): two replicas could deliver an item twice.

## Open questions
1. Story Atom must implement the `/internal/*` endpoints and payloads above (and accept `link_id`/`project_id` extras); confirm or rename.
2. Exact Higgsfield model ids/params for Seedream 5 Flash and Seedance edit/extend need a live `get_provider_tool_schema` check.
3. Whisper endpoint/key for production; FFmpeg availability on the Railway image.
4. Compositors (shot layout sheet, reference sheets, director board), dissect, style transfer, assembly and the cover gather step are
   separate MW jobs: prompts are still passed in by the caller; no code fills the 04 templates yet.
5. Repo renames in 01 §7 (reference-plates → generate-references, moodboard → media-style) not done: they rename registered skill names.
6. `AGENTS.md` (served by `get_agent_policy`) still describes the old vault/graph workflow; it was outside "skills/ and src/".
7. Acceptance-test reset script (07) for Morpheus rows (media, links, jobs, waves, outbox) not built.
8. Should `execute_provider_job`/`collect_provider_job` become widget-only now that the queue runs approved jobs (08 §4)?
9. The SDK role (`morpheus-cloud-sdk` inline widget) remains; widgets move to the Story Atom SDK per 06/07.
