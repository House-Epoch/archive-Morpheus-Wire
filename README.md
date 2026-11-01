> ## MANDATORY RULE: CLEAR AUTHORITY, one owner per job, never intertwined (EJ, 2026-10-26)
> - **Story Atom (`story-atom`) owns and runs the story engine:** the graph, the source cut, the Time Graph, the name merge pre-binding, binding, every graph prompt, the build.
> - **Morpheus Wire media (`morpheus-media`, `morpheus-media-sdk`) makes the media from that graph.** It reads Story Atom's graph and never writes the story.
> - **Story House Studio (`cloud-studio`, `local-studio`) owns the chat agent integration and every external service, SDK and app surface, nothing more.** It calls Story Atom and Morpheus Wire media through their tools; it holds no engine and no media code.
> - **Never intertwined.** No repo imports, copies or reads another repo's code or files; they meet only through the owner's tools and APIs. Work lands only in the repo that owns it. Wiring the repos into each other breaks things the same way code validators around the LLM do.
>
> Full rule: business-vault `Projects/MorpheusWire/Rule-Clear-Authority.md`.

> ## MANDATORY RULE: no code checks on LLM output (EJ, 2026-10-26)
> Applies to every agent and every change in Story Atom and Morpheus Wire. Read it before writing any code that touches an LLM call or a graph write.
> - **The graph is purely semantic.** Every merge, edge, parent and owner is a meaning the LLM decided. Code never computes, infers, adds, splits or removes a relation.
> - **Never** write code that checks, verifies, validates, gates, filters, ranks away, corrects or overrides what an LLM returned, or what it does to the graph.
> - What the LLM **leaves out stays out**. What it **merges is merged**; what it **edges is edged**. A node it creates **incomplete stays incomplete**.
> - **No deterministic checks.** The one allowed deterministic step is the **name merge PRE-BINDING**, which shrinks the blast radius for the LLM's investigation. Nothing deterministic runs after an LLM answer.
> - **Code changes only from experiments EJ explicitly approved.** A mechanical guardrail for these operations is impossible and must never be attempted. A wrong LLM result is fixed in the prompt, never by code around the answer.
>
> Full rule: business-vault `Projects/MorpheusWire/Rule-No-Code-Checks.md`.

# morpheus-cloud-mcp

Morpheus Wire, the media layer of Story House (docs/samo is the spec; file 12 is the master). It makes, stores and
delivers media for projects whose story lives in **Story Atom**: Story Atom owns users, projects, the graph, workspaces
and flags; Morpheus Wire keys everything off Story Atom's ids and never writes the story.

## What it does

- **Route table** (`src/core/execution/routes.js`): which model makes which generation, at what shape and price. Nano
  Banana 2.1 (Replicate) for every image except the first exploration and the style reference, which are Z-Image
  (GPT Image 2.5 flare high is a fallback only on a connected provider); Seedance 2.5 omni_reference 480p with native audio
  for clips (Morpheus Wire's Higgsfield key by default); text2speech_v2 (ElevenLabs) for voiceover.
- **Required media waves** of one workspace (`estimate_wave`, `request_wave_approval`, `read_wave`): items come from Story
  Atom's `required_media` or `stale_set`, priced from the route table. APPROVE arrives from Story Atom's widget at
  `POST /internal/approve` with the press's one-time `press_id`. No ceiling, no ledger.
- **Press contract** (`src/core/press.js`): the widget channel for APPROVE, prepared frame regenerate and REBASE runs only for a real person's widget press. Story Atom mints `press_<32 hex>` bound to {user_id, project_id, workspace_id, action,
  payload_hash}; Morpheus Wire asks `POST {SA}/internal/verify_press` and proceeds only on `{valid:true}`. No press or
  an invalid one is 403 and a raised flag, nothing paid. The widget press route remains private. Explicit contextual saved-wave chat/voice approval uses the separate Story Atom model-visible confirmation operation and /internal/confirm_wave verification, never a fabricated press. A retry of the same press answers from `mwcp_presses`.
- **The job queue** (`src/core/queue.js`): approved jobs are submitted and collected; results are verified, stored
  (clean + tagged copies), linked and handed to Story Atom. Newest request wins per output.
- **Compositors** (`src/core/compose/`): shot layout sheet (2×2, 2016×1134), cast/location/prop reference sheets
  (priority-drop, cast cap 9), dissect at known lines (turnaround crops, prop grid cells, storyboard frames trimmed
  40/41 px), the 5040×2160 director board, style transfer requests and assembly (FFmpeg: clips in cut order, A1 under,
  voiceover over).
- **Handoffs with Story Atom** (`src/core/story-atom.js`, `src/core/internal.js`): `required_media`, `stale_set`,
  `link_media`, `raise_flag`, `frame_flag`, `rebase_choices`, `verify_token`, `verify_press`, over the shared `SERVICE_TOKEN` and the
  person's user id (`X-User-Id`, `user_<name>`). While Story Atom is unreachable, handoffs are held in `mwcp_outbox`.
- **Editor rebuild**: a verified REBASE press (`POST /internal/rebase_choices`) creates the ordered rebuild of everything
  stale (references → storyboards → video/comic → audio), approved as it is made and paid as it runs. Its key is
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

### Local dev server (no sign-in, this machine only)

```bash
npm run build   # once, or use npm run dev:local which builds first
node --env-file=<path to .env with OPENAI_API_KEY, HIGGSFIELD_API_KEY> scripts/dev-local.mjs
```

`scripts/dev-local.mjs` serves `http://127.0.0.1:3217/mcp` (`PORT`, loopback only; it refuses any other `DEV_HOST`).
Every MCP request, with or without a bearer token, acts as `user_ejdev` (`DEV_USER`). Data lives in `.dev-local/`
(PGlite in `pg/`, media bytes in `storage/`, signed URLs `http://localhost:<PORT>/dev-storage/<object path>`; PUT to the
signed upload URL stores the bytes). The queue runner is on. `GET /dev/status` shows the provider and Story Atom state.

Higgsfield: a stored OAuth grant (open `http://127.0.0.1:<PORT>/dev/providers/higgsfield/connect` once) or
`HIGGSFIELD_MCP_ACCESS_TOKEN` uses Higgsfield's MCP server, as in production. Without either, `HIGGSFIELD_API_KEY` (the
platform key, which that MCP server rejects) runs the **dev-only platform path** (`scripts/dev-higgsfield-platform.mjs`):
Higgsfield's image tools (`media_import_url`, `generate_image`, `jobs_wait`) served at `/dev/higgsfield-platform/mcp` on
the platform REST API the Studio uses (`files/generate-upload-url`, `marketing-studio/image/flare`,
`requests/{id}/status`). Every image route runs as GPT Image 2.5 Flare there (route model substituted and logged;
`DEV_HF_FLARE_QUALITY=medium|high`, default medium; resolution 2k, or 1k when asked); video and audio routes are refused
at prepare. Nothing is submitted before an approved job reaches the queue. `DEV_HIGGSFIELD_PLATFORM=0` turns it off.
Result URLs must be on an allowlisted host (`PROVIDER_OUTPUT_HOSTS_JSON` adds hosts; an unknown one is logged as
`dev_hf_platform_output_host_not_allowed`).

Story Atom link (waves need it: required media, graph fields, presses): start this with
`DEV_SERVICE_TOKEN_FILE=.dev-local/story-atom-link.token` (created with a random token on first start) and Story Atom in
dev mode with `SA_DEV_INTERNAL_TOKEN_FILE=<the same file>` and `MW_INTERNAL_URL=http://127.0.0.1:3217`. Without it the
link is offline (handoffs held in the outbox) and waves answer `story_atom_not_configured`.

```powershell
$env:DEV_SERVICE_TOKEN_FILE = '.dev-local/story-atom-link.token'
node --env-file=<path to .env> scripts/dev-local.mjs
```


## Conversation approval

The person approves a frozen saved wave by default, with the existing APPROVE button or by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech or widget proof. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Widget approval remains available; single-job chat confirmation is unsupported—use a properly prepared saved wave where applicable. If the person told you in chat that you may approve on their behalf, you may call action `approve` with delegated_in_chat:true yourself for that frozen wave; nothing about the delegation is stored, and every approval returns the price and items. The person can withdraw this any time in chat; then go back to present and confirm.
