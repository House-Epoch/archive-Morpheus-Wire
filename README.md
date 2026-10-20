# morpheus-cloud-mcp

Morpheus Wire, the media layer of Story House (docs/samo is the spec; file 12 is the master). It makes, stores and
delivers media for projects whose story lives in **Story Atom**: Story Atom owns users, projects, the graph, workspaces
and flags; Morpheus Wire keys everything off Story Atom's ids and never writes the story.

## What it does

- **Route table** (`src/core/execution/routes.js`): which model makes which generation, at what shape and price. Seedream
  5 Flash for cast turnarounds and prop grids; Nano Banana 2.1 for every edit and multi-ingredient image (GPT Image 2.5
  flare medium fallback); GPT Image 2.5 flare high for comic pages; Seedance 2.5 omni_reference 480p with native audio
  for clips; text2speech_v2 (ElevenLabs) for voiceover.
- **Required media waves** of one workspace (`estimate_wave`, `request_wave_approval`, `read_wave`): items come from Story
  Atom's `required_media` or `stale_set`, priced from the route table. APPROVE arrives from Story Atom's widget at
  `POST /internal/approve` with the press's one-time `press_id`. No ceiling, no ledger.
- **Press contract** (`src/core/press.js`): a paid action (APPROVE, a frame regenerate, a REBASE choice) runs only for a
  person's widget press. Story Atom mints `press_<32 hex>` bound to {user_id, project_id, workspace_id, action,
  payload_hash}; Morpheus Wire asks `POST {SA}/internal/verify_press` and proceeds only on `{valid:true}`. No press or
  an invalid one is 403 and a raised flag, nothing paid. Model tools only preview or record; there is no browser or MCP
  approval route. A retry of the same press answers from `mwcp_presses`.
- **The job queue** (`src/core/queue.js`): approved jobs are submitted and collected; results are verified, stored
  (clean + tagged copies), linked and handed to Story Atom. Newest request wins per output.
- **Compositors** (`src/core/compose/`): shot layout sheet (3×2, 3024×1296), cast/location/prop reference sheets
  (priority-drop, cast cap 9), dissect at known lines (turnaround crops, prop grid cells, storyboard frames trimmed
  40/41 px), the 5040×2160 director board, style transfer requests and assembly (FFmpeg: clips in cut order, A1 under,
  voiceover over).
- **Handoffs with Story Atom** (`src/core/story-atom.js`, `src/core/internal.js`): `required_media`, `stale_set`,
  `link_media`, `raise_flag`, `frame_flag`, `rebase_choices`, `verify_token`, `verify_press`, over the shared `SERVICE_TOKEN` and the
  person's user id (`X-User-Id`, `user_<name>`). While Story Atom is unreachable, handoffs are held in `mwcp_outbox`.
- **Editor rebuild**: a verified REBASE press (`POST /internal/rebase_choices`) creates the ordered rebuild of everything
  stale (references → cover → storyboards → video/comic → audio), approved as it is made and paid as it runs. Its key is
  `rebase_<sha256(project_id, workspace_id, choices, base_version, stale_set)>`: the same press retried is the same wave,
  a new edit is a new one.
- **OAuth**: with `SA_INTERNAL_URL` and `SERVICE_TOKEN` set, `/mcp` and the homepage session accept the one shared token
  Story Atom issues; without them the local OAuth server serves development and tests.

The agent policy is `AGENTS.md` (`get_agent_policy`); the skills are `skills/*/SKILL.md` (`get_skill`, prompts).

## Data

Migrations in `migrations/` (v14 media layer keyed by Story Atom ids, v15 Story Atom user ids). Every row is scoped to
(project id, owner user id) through service-only SQL gateways; there is no PostgREST access. Media lives in the private
`mwcp-media` bucket, reachable only through short-lived signed URLs.

## Configuration

`PUBLIC_ORIGIN`, `HOMEPAGE_ORIGIN`, `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `SERVICE_TOKEN`, `SA_INTERNAL_URL`,
`PROVIDER_TOKEN_KEY`, `PROVIDER_DISPATCH_ENABLED`, `QUEUE_RUNNER_ENABLED`, `QUEUE_INTERVAL_MS`, `WHISPER_URL`
(`WHISPER_API_KEY`, `WHISPER_MODEL`), `FFMPEG_PATH`.

## Commands

```bash
npm ci
npm test
npm start
# acceptance reset (01 §8 step 9): dry run by default, deletes only with --yes
node scripts/reset-acceptance.mjs --project <story_atom_project_id> [--owner <user_id>] [--yes]
```

`npm test` builds `build-data/` first and runs the real SQL in PGlite with fake Story Atom and Higgsfield servers.
