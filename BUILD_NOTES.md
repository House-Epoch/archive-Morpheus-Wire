# BUILD NOTES — JOB MW-3 (Morpheus side of the shared press contract)

Branch `samo_build_mw1`, continued from f5592c7. Inputs: the SHARED PRESS CONTRACT in the job prompt, `C:\luna-build\astra\LATEST.md`
(2026-10-19, RED) and Story Atom read-only at `C:\luna-build\sa1` (samo_build_sa1 @58b781d; it has no press code yet). Nothing
deployed, no live Supabase or Railway touched, nothing merged or pushed to `samo` or `main`.

## What was built this round (pushed)

1. **Press gate** (01211da, `src/core/press.js`). A paid action runs only for a person's widget press. `withPress` refuses
   with **403 + `raise_flag` (kind `press_refused`)** and pays nothing when `press_id` is missing or not `press_<32 hex>`,
   or when Story Atom's `POST /internal/verify_press {press_id, user_id, project_id, workspace_id, action, payload_hash}`
   (SERVICE_TOKEN + X-User-Id, new `storyAtom.verifyPress`) answers anything but `{valid:true}`. Story Atom unreachable
   during verification: 503, nothing paid, and the flag is held in the outbox. Actions are `approve`, `frame_regenerate`,
   `rebase`.
2. **Every spending endpoint goes through it** (`src/core/internal.js`): `/internal/approve` (always), `/internal/rebase_choices`
   (always), `/internal/frame_flag` when a decision is `regenerate` with a `job_id`. The unconditional `{ pressed: true }`
   (Astra critical 1, `internal.js:24`) is gone: `pressed: true` is only passed inside a verified press. `/internal/approve`
   now carries `project_id` + `workspace_id` (the press binding) and the wave or job must belong to them (else 400).
3. **No other approval path.** The homepage browser approve routes (`POST /operations/waves/:wave/approve`,
   `POST /operations/jobs/:job/approve`) and the `approval_url` they backed are removed (board: "approval — APPROVE widget
   only"). Their GET reviews stay. There was already no MCP approval tool. The model `rebase_choices` tool is
   preview/record only: it records the choices and returns `would_restore` (KEEP OLD) plus the rebuild preview. KEEP OLD is
   restored only on the press. The model `frame_flag` tool can't carry a `press_id` (strict schema) and never approves.
4. **Rebase wave key** (Astra warning 3, migration `20261021000000_mwcp_v17_press_contract.sql`). `editor_rebuild` ignores
   any caller key. It derives `rebase_<sha256(jsonb [project_id, workspace_id, choices, base_version, stale_set])>` in SQL.
   Choices are sorted by node; `stale_set` is Story Atom's stale items `{node, media_id, reason}` sorted by node:media_id.
   A retry of the same press reuses the key and the wave. A new edit (new `base_version` or a changed stale set) gets a
   new key and a new wave instead of `idempotency_conflict`. The REBASE press body now needs `base_version`.
5. **Same-press retries** (`mwcp_presses`, v17). After `{valid:true}` the press is recorded with its binding, then its
   result. A retry with the same binding returns the recorded result without asking Story Atom again (Story Atom marks
   presses used) and spends nothing new. The same `press_id` with any other binding gets 403 + flag. If recording the
   result fails after the work ran, the response still succeeds (logged), and a retry re-runs the idempotent steps. The
   acceptance reset (`mwcp_reset_project`, re-created in v17) also counts and deletes presses.
6. **Fake Story Atom** (`tests/fake-story-atom.js`). `press(user, action, body, {ttl_ms})` mints `press_<32 hex>` like the
   contract (binding, single use, 10 min). `POST /internal/verify_press` returns `{valid:true}` once for exactly that
   binding from the same X-User-Id and marks it used. Otherwise it returns `{valid:false, reason: unknown|used|expired|mismatch}`.

## Tests (this round)

`npm test` (build + `node --test tests/*.test.js`): **108 tests, 107 pass, 0 fail, 1 skipped** (the skip is the same one
as before). Run before each push. New `tests/press.test.js` (6 tests):
- payload_hash canonicalization; the fake and Morpheus hash the same way.
- APPROVE negatives:
  - missing press, malformed press, unknown press;
  - expired press;
  - mismatched action, workspace, user and payload;
  - press already used at Story Atom; same press reused for another body.

  Each gets 403 and one flag, and nothing is approved. Then the real press approves once, and its retry answers without
  calling `verify_press` again.
- APPROVE bound to the wave's own workspace.
- Frame regenerate:
  - missing, expired and wrong-action presses are refused, and nothing is queued;
  - keep / edit need no press;
  - the model tool can't approve;
  - the same-press retry gives the same answer;
  - a used press can't approve another job.
- REBASE negatives: missing, expired and mismatched presses, plus a model tool that tries to send a press. Story Atom down
  gives 503 with a held flag and no wave. Once Story Atom is back, the same unused press rebuilds.
- REBASE key:
  - a retry of the same press keeps the same key and wave, with no second verify;
  - a legacy `idempotency_key` is ignored;
  - a new `base_version` gives a new key and wave;
  - a grown stale set gives a new key and no conflict;
  - the key equals the documented SQL hash.

The existing waves / flags / queue / execution / story-atom tests now go through real presses from the fake.

## Choices made where the spec is silent (MW-3)

- **payload_hash** = sha256 hex of the canonical JSON of the body exactly as Story Atom forwards it, minus `press_id`. Canonical
  means object keys sorted at every depth, no whitespace, `undefined` members dropped. **Story Atom must hash the identical
  body it forwards** (`src/core/press.js` `canonicalJson`; the fake does the same independently).
- **action** names: `approve`, `frame_regenerate`, `rebase`.
- **frame_flag**: only a regenerate with `job_id` needs a press; a keep / edit record spends nothing and is accepted without one.
- **base_version**: an int ≥ 0 or a string of 1–200 characters chosen by Story Atom (e.g. the changed nodes' versions,
  `character_julie@4`), meaning the revision the REBASE FORM was answered on. Required on `/internal/rebase_choices`.
- The new migration is v17 (v14–v16 left as they are), so an environment that already has v16 only applies v17.
- A press whose verification succeeded but whose work threw (e.g. 400 for a mismatched job) stays recorded without a
  result. A retry re-runs the work and fails the same way; it does not reach Story Atom again.

## Open questions (MW-3)

1. **Story Atom must build its half to match** (sa1 has no press code yet). It needs to:
   - mint the press only in the person-only widget action;
   - forward `press_id` on `/internal/approve`, `/internal/rebase_choices` and regenerate `frame_flag`;
   - add `project_id` + `workspace_id` to the approve body and `base_version` to the rebase body;
   - hash the forwarded body per the rule above;
   - serve `POST /internal/verify_press` returning `{valid:true}` / `{valid:false, reason}`;
   - make `story_atom_rebase` preview/record only.

   Until then the live handoff refuses every paid press, which is safe.
2. Jobs without a workspace (`prepare_provider_job` without `workspace_id`) can't be approved, because the press binding
   requires a workspace_id. Is that intended (every paid job belongs to a workspace), or should the binding allow `null`?
3. The homepage approval page (fallback where no widget can show) is gone with its routes. If a no-widget host still needs
   approval, the homepage would have to obtain a Story Atom press too.
4. Two concurrent retries of one press can both run the idempotent work. Waves and approvals are idempotent, but the second
   frame regenerate would return 400.
5. Astra gaps 4–5 (SDK widget delivery, live two-service acceptance) are outside this job and still open.

# BUILD NOTES — JOB MW-2 (Morpheus alignment + remaining media code)

Branch `samo_build_mw1`, continued from 2ad3075. Inputs read first: `C:\luna-build\astra\LATEST.md` (independent audit) and
the MW-1 notes below. Ruling from Nik (2026-10-19) noted: the LEVEL DAG arrows on the board are the source of truth (L3 →
World edges kept); that is Story Atom's validator, nothing in this repo encodes the DAG. Nothing was deployed; no live
Supabase or Railway was touched; nothing was merged or pushed to `samo` or `main`. The `/internal/*` route names and
payload shapes in `src/core/story-atom.js` are unchanged.

## What was built this round (one commit each, all pushed)

1. **User ids are Story Atom's `user_<name>`** (82e1eb1). `mwcp_valid_user` (`^user_[a-z0-9]+(_[a-z0-9]+)*$`); every
   `owner_user_id` is `text` with that check. v14 (never deployed) was edited in place; new v15 converts the pre-v14
   OAuth connections, receipts and provider tables (wipe pre-approved, 07), drops every FK to `auth.users` and every
   `auth.uid()` owner policy (users are not Supabase auth users: no PostgREST access at all; the service reads for the
   owner it resolved), returns `mwcp_owner` as text and rewrites `mwcp_oauth` / `mwcp_provider` without the uuid cast.
   `X-User-Id`, the `verify_token` answer and the homepage session must be `user_<name>`; a uuid is refused. With
   `SA_INTERNAL_URL` + `SERVICE_TOKEN`, the homepage session (`/portal`, `/providers`, `/oauth` consent) is the shared
   token verified by Story Atom. Also fixed audit warning 5: the health probe needs an authenticated `ok` (401/404 keep
   the outage).
2. **Editor REBASE = ordered rebuild of ALL stale, paid as run** (abf41f0, 12 editor Path B, OPEN PLANNING GAPS 2). The
   REBASE FORM press (`POST /internal/rebase_choices`) makes an `editor_rebuild` wave: the whole `stale_set`, approved as it
   is made, no APPROVE form. Items carry a build stage (references 1 → cover 2 → storyboards 3 → video/comic 4 → audio 5).
   SQL `claim` raises `REBUILD_WAITING` (transient for the queue) while an earlier-stage item has no job yet or a job still
   running; a failed earlier item (flagged) does not hold the rest. The model-facing `rebase_choices` tool records and
   reports only.
3. **Compositors** (3e518e9 library, 8b50f82 wiring), `src/core/compose/`:
   - `text.js`: monospace auto-fit (largest size that fits; floor 6 px; ellipsis + `overflow` when it cannot fit).
   - `layout-sheet.js`: shot layout sheet 3×2 at 3024×1296, each cell ONLY its time point's graph details (number + id,
     location, time of day, cast, props, action; never verbatim or dialogue); 1-cell 1008×567 sheet for B REGENERATE;
     2:3 panel layout sheet (1024×1536, 2 columns) for comic pages.
   - `reference-sheets.js`: time point resolve; priority-drop packer; cast sheet (only cast in the board's time points,
     cap 9 by billing, priority = crop rank across people then billing); location sheet (top-down, icon, sub-locations
     by connection count); prop sheet (resolved cell by connection count). PNG 2048×1152.
   - `dissect.js`: turnaround A 648×1152 · B · C 752² · D/E 752×197; prop grid `ceil(√N)` × `ceil(N/cols)` at the nearest
     supported ratio; storyboard six 1008×648 cells → trim 40/41 → 1008×567 original → 1088×612 for the board.
   - `director-board.js`: 5040×2160 with the exact frame/band/sidebar geometry and every cast tier (1 = OPTION 2;
     2 stacked 1132×637; 3–5 column cards 491/367/293; 6 = 2×3 738×415; 7–9 front+back 234×416; 10–18 front only).
   - Wiring: `prepare_provider_job` freezes `dissect` (turnaround by default for cast_turnaround / identity_variant /
     cast_state / person_age / wardrobe / condition; required for `prop_grid` and `storyboard`). After ingest, crops and
     cells are linked to their nodes (with tagged copies); storyboard frames are linked to their own time points
     (snap-back) and the director board is composed and linked (board node, role `board`, slot `director_board`,
     internal). Failure → `dissect_failed` flag.
   - Tools: `plan_boards` (one location per board), `compose_board_sheets` (layout + location + cast + prop sheets, states
     resolved; returns `generation_inputs` in the decided order and `video_inputs_after_board`), `compose_director_board`
     (repopulate after a frame redo), `prepare_style_transfer` (original as image 1, style ref sheet as image 2, under the
     references wave), `assemble_workspace` (clips in cut order, A1 under at 0.5, VO over via adelay, muted clips silent;
     one FFmpeg command; stored and linked to the workspace, role `assembly`; failure → `assembly_failed` flag).
   - SQL: `derived_reserve` (shown crops / internal working files), `audio_get`, role `assembly`. Fixed an MW-1 bug: the
     `audio_set` alias `m` clashed with a plpgsql variable, so `set_master_audio` always failed.
4. **AGENTS.md** (b33ca19) rewritten for the samo media-only role (no graph workflow), with the Story House role + soul
   reinforcement text; skills now name the new tools; README rewritten.
5. **Acceptance reset** (aff0fe9): `mwcp_reset_project(project, owner?, dry_run)` (v16, service role only) and
   `scripts/reset-acceptance.mjs --project <id> [--owner <user_id>] [--yes]` (dry run by default; `--yes` deletes media,
   links, jobs with events/inputs/dialogue checks, waves, held flags and handoffs, rebase choices, workspace audio and
   selections, then removes the stored files through the Storage API). Story Atom resets its own side.
6. **Repo renames, contract §7** (e0d72fc): `morpheus-reference-plates` → `morpheus-generate-references`
   (`morpheus_generate_references`), `morpheus-moodboard` → `morpheus-media-style` (`morpheus_media_style`), base/state
   plates → `morpheus_base_references` / `morpheus_state_references`, `moodboard_sample` → `media_style_sample`; doctrine
   stage `media_style`. The pinned `reference/electron/` copy keeps its original names (it is hash-checked source).

## Tests (this round)
`npm test` before every push; last run **102 tests: 101 pass, 0 fail, 1 skipped** (`core-sync`, skips by design).
New: `compose.test.js` (11, pixel-checked), `compose-service.test.js` (6), `reset.test.js` (2); added to
`story-atom.test.js` (user ids everywhere, probe), `flags.test.js` (ordered rebuild, gate vs queue scan), `skills.test.js` (renames, AGENTS.md).
Updated for the new behaviour: `database`, `security`, `execution` (no owner policies), `provider-io`, `queue` (the five
crops of a dissected sheet are linked and handed over too). FFmpeg is not installed on this machine: assembly is tested
through its exact command plan and an injected runner; the real render is unverified here.

## Choices made where the spec is silent (MW-2)
1. User-id pattern `user_<snake>`, ≤ 160 chars. Without Story Atom configured (dev), a homepage Supabase session must carry
   `app_metadata.user_id`; the auth uuid is never used as a user id. Terms acceptance is checked only on that dev path
   (with Story Atom, user setup is web-home's).
2. v14 was edited in place (unmerged, never deployed); v15/v16 are new files.
3. Rebuild ordering: stage = route wave (references, cover, storyboards, output) with voiceover as stage 5; frame redos
   count as storyboards, a clip extension as output. "Run" = a job reached `ingested`, `provider_failed` or was cancelled.
4. A board's entity look = its state at the first of the board's time points where it appears.
5. Sheets canvas 2048×1152; usable floor = row height 288 px; images keep their ratio (letterboxed white). Sheets, layout
   sheets and the director board are internal working files (generation inputs, never listed, never tagged again).
6. Director board placement: cast area y 56–1330; location top-down 1419×798 at (3574, 1346); frame numbers in a black
   64 px badge; text band = dialogue, `SOURCE (verbatim, this time point)`, `time point … · 5 s`. Pieces are fit
   (contain), never cropped; E1·E2·E3 are the head-trio strip cut in thirds.
7. Turnaround crop placement: A and B side by side; C, D, E stacked in the right 752 px column (6 px spare at the bottom).
   A result at another size but the same ratio (±4 %) is resized first; another ratio is refused (flag).
8. Supported ratios for the prop grid: 1:1, 4:3, 3:4, 3:2, 2:3, 16:9, 9:16, 21:9. Cells are cut by even division.
9. Style transfer prompt: "Edit image 1. Keep everything in image 1 exactly the same: the same subject, identity, layout,
   panels and placement. Change only the look, to the media style of image 2." Wave item key `<node>:style_transfer`.
10. Assembly: 854×480 (16:9) / 480×854 / 480×480, 24 fps, H.264 CRF 23 + AAC 160k; A1 at 0.5, VO at 1.0; the mix lasts
    as long as the cut. `collect_provider_job` with `link: false` skips the dissect too.
11. Reset scope: `--owner` optional (without it every owner's rows for that project id go); storage files are removed
    after the rows (a failed removal is reported with the count done).

## Independent review (MW-2, fixed in 18854da)
A separate reviewer read the whole MW-2 diff. Fixed: (1) waiting rebuild jobs could fill the 20-job queue scan and starve
the stage-1 jobs and every other owner's approved jobs; the scan now skips them (`mwcp_rebuild_waiting`, shared with
`claim`); (2) an earlier item whose jobs were all cancelled held later stages until the wave expired; it now releases
them; (3) one silent clip made the whole FFmpeg assembly fail; silent MP4s now get generated silence of their length and
non-video ids are refused; (4) `assemble_workspace` ignored its `idempotency_key`; a retry now returns the same cut.
Checked and found OK by the reviewer: no model-facing path approves or spends; derived filenames and FFmpeg arguments
cannot be injected; media ids stay owner- and project-scoped; the v16 delete order and the v15 function rewrite.

## Known gaps (MW-2)
- Assembly is verified only through its exact FFmpeg command and an injected runner; FFmpeg is not on this machine.
  A WebM clip is assumed to carry audio; a silent MP4 without an `mvhd` duration is refused (`clip_duration_unknown`).
- Dissect runs only when `collect_provider_job` links (`link: false` skips it; a later `link_node_media` does not cut).
- The director board is not recomposed automatically after a frame redo; the agent calls `compose_director_board`.
- A rebuild wave expires after 24 h like any wave; a very long rebuild would need a new REBASE press.
- The prompts of each generation are still written by the caller from the 04 templates (no template filler in code).

## Open questions (MW-2)
1. Story Atom must issue `user_<name>` ids in `verify_token` and `X-User-Id`; confirm the exact pattern
   (`^user_[a-z0-9]+(_[a-z0-9]+)*$` here) matches Story Atom's ids.
2. How does Story Atom hand Morpheus a board's graph details (time points' location, cast, props, action, verbatim,
   dialogue) and the entity media ids? Today the agent passes them to `compose_board_sheets` / `prepare_provider_job`;
   no `/internal` route reads the graph (the route list was fixed for this job).
3. Should the REBASE press also rebuild other workspaces that chose DO IT NOW (one press per workspace today)?
4. Exact text of the style transfer prompt and the 1-cell regenerate size (1008×567 chosen) are not in the spec.
5. Is a prop grid's cell order (base, then states) guaranteed by Story Atom's state list order?
6. Production FFmpeg on the Railway image (assembly and the dialogue tail both need it).

---

# BUILD NOTES — JOB MW-1 (Morpheus media layer)

Branch `samo_build_mw1` (from `samo` @ 6963013). Spec: `docs/samo/` only; file 12 is the master, newest Oct 19 decisions win.
Nothing was deployed; no live Supabase or Railway was touched; nothing was merged or pushed to `samo` or `main`.
(MW-1 notes as written; items superseded or closed by MW-2 are marked.)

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
2. **Ids.** Project/workspace/node ids are opaque Story Atom snake_case strings; user ids were uuids here — SUPERSEDED in MW-2: user ids are Story Atom `user_<name>` strings.
   `slot` = route name; `kind` is carried, not interpreted. `frame_flag` also carries `project_id` and `workspace_id` (a time point alone is not unique).
3. **Link roles:** reference, icon, state, sheet, frame, board, clip, comic_page, cover, style_ref, audio_track, voiceover.
4. **Tag label** = `label` sent with the link, else derived from the node id (`character_evan_mercer` → "Evan Mercer").
5. **Verify-token response** `{active, user_id, scopes?}`; missing scopes → all four Morpheus scopes.
6. **Prices** not in the board: Nano Banana 4K storyboard 3, Seedance video_edit 3/s (from the existing dated table); a clip's estimate
   includes its 3 s extension; unknown clip length prices 30 s. Seedream model id `seedream_5_0_flash` (live Higgsfield catalog, models_explore list 2026-10-22; `seedream_5_flash` was refused as unknown).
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
- ~~Owners can read their own tagged rows through PostgREST~~ — closed in MW-2: no PostgREST access to any `mwcp_` table.
- Post-ingest steps (link handoff, tagging, dialogue check) run after `ingest_complete`; if one throws, a retry of collect does not redo
  them (no reconciliation scan yet).
- A running job whose collect keeps failing (e.g. refused output origin) stays in the runner's scan; no backoff yet.
- The outbox flush is single-process (no row claim): two replicas could deliver an item twice.

## Open questions
1. Story Atom must implement the `/internal/*` endpoints and payloads above (and accept `link_id`/`project_id` extras); confirm or rename.
2. Exact Higgsfield model ids/params for Seedream 5 Flash and Seedance edit/extend need a live `get_provider_tool_schema` check.
3. Whisper endpoint/key for production; FFmpeg availability on the Railway image.
4. MW-2 built the compositors, dissect, style transfer and assembly. Still open: the caller still writes each generation's
   prompt from the 04 template (no code fills the templates from graph fields yet), and the cover gather step.
5. ~~Repo renames in 01 §7~~ — done in MW-2.
6. ~~`AGENTS.md` still describes the old vault/graph workflow~~ — rewritten in MW-2.
7. ~~Acceptance-test reset script~~ — built in MW-2 (`scripts/reset-acceptance.mjs`).
8. Should `execute_provider_job`/`collect_provider_job` become widget-only now that the queue runs approved jobs (08 §4)?
9. The SDK role (`morpheus-cloud-sdk` inline widget) remains; widgets move to the Story Atom SDK per 06/07.
