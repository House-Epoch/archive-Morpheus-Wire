---
permalink: luna-portal/repos/story-atom/build-notes
title: BUILD_NOTES
type: note
---

# BUILD NOTES — JOB SA-3 (shared press contract, location slots, real two-service test)

Branch: `samo_build_sa1` (pushed to origin after every commit). Spec: `docs/samo/` only; file 12 is the master (READING RULE: the newest Oct 19 decisions win), plus the SHARED PRESS CONTRACT in the job prompt.
Inputs read: `astra/LATEST.md` and `mw1` (read only; nothing under `mw1` was edited). Morpheus' half of the press contract (MW-3) was **uncommitted work in progress** in the mw1 working tree during this round (`src/core/press.js`, migration v17); the integration test runs against whatever mw1 has on disk.
Nothing was deployed. No live Supabase or Railway was touched. Nothing was merged or pushed to `samo` or `main`. The remote branch had one new commit from another contributor (`402fbde`, Dockerfile); my first commit was rebased on top of it (no force push).

## What was built this round

| # | Item | Where |
|---|---|---|
| 1 | **Shared press contract, Story Atom side** (astra critical 1). Model-callable tools only PREVIEW or RECORD: `story_atom_rebase` (form + records suggested answers in `sa_workspaces.press_drafts`), new `story_atom_approve` and `story_atom_frame_review`. Their results carry a **widget ticket in `_meta` only** (HOST CONTRACT §5: `_meta` is widget-only), never in content or structuredContent. The person's press arrives through **`story_atom_press`**: app-only (`_meta.ui.visibility: ['app']`, `openai/visibility: 'private'`, widget-accessible), needs the person's token **and** the ticket (HMAC, bound to user, project, workspace, action; 1 h). On that press only, Story Atom mints `press_<32 hex>` bound to `{user_id, project_id, workspace_id, action, payload_hash}`, single use, 10 minutes, in **`sa_presses`** (migration `…000700`), and forwards to Morpheus with `press_id` (approve / frame_flag / rebase_choices). **`POST /internal/verify_press`** (SERVICE_TOKEN + X-User-Id) answers `{valid:true}` once and marks it used (compare-and-set on `used_at`, so a race has one winner), else `{valid:false, reason: unknown | used | expired | mismatch}`. The Morpheus client refuses to forward anything without a press (`PRESS_REQUIRED`). A failed hand-over raises `press_failed`. | `service/sa/{presses,widgets,morpheus,internal,tools}.mjs`, `service/app.mjs`, `supabase/migrations/…000700_sa_presses.sql`, `test/sa/presses.test.mjs` |
| 2 | **Location slots stay distinct** (astra warning 2). `link_media` takes an optional `slot` and stores it on the link. `currentLinks` keys on role + slot, a rebase supersedes only the same role + slot, workspace pointers are `node:slot`, and `required_media` fills a location step only from a link of that slot. Morpheus does not send `slot` yet, so for a top-level location Story Atom reads it from the chain: an icon is `location_icon`; a reference/sheet refills the earliest **stale** step first (draft before final), else it is `location_final` once the icon exists, else `location_draft`. The slot also keeps a turnaround's crops apart. | `service/sa/{media,stale}.mjs`, `test/sa/location_chain.test.mjs` |
| 3 | **Rebase forward carries its snapshots** (astra warning 3, Story Atom half). Every REBASE press forwards `base_version_snapshot` ({node: version} of every answered node) and `stale_set_snapshot` (the workspace stale_set as sorted `{node, media_id}`). `idempotency_key = rebase_ + sha256(canonical [project_id, workspace_id, choices, base_version_snapshot, stale_set_snapshot])[0..48]`. The same press retried gives the same key (new press token); a new edit gives a new key. `payload_hash` binds the snapshots too. | `service/sa/widgets.mjs` (`rebaseBody`) |
| 4 | **Real two-service integration test** (astra gap 5). It runs Morpheus' own `createApp` from mw1 in-process over in-memory PGlite (mw1's `tests/stack.js`), with mw1's fake Higgsfield, against the real Story Atom server. Everything is on localhost, signed in with a Story Atom-issued token that Morpheus verifies at Story Atom. The loop: `request_wave_approval` (Morpheus reads our `required_media`), then APPROVE press (Morpheus calls verify_press, and the press is used), then three real provider jobs that come back as `link_media`, one per location step, then a frame link, then the frame regenerate press (the job is approved, runs, and the new frame is current), then an editor change (the Bar's assets and its frame go stale), then the REBASE press, then the stale rebuild. Negative cases: model tools record only, and Morpheus answers a missing or forged press with 403 and raises `press_refused` in our bucket, and nothing is paid. | `test/sa/two_service.test.mjs`, `test/helpers/sa_server.mjs` |

Commits this round: `58035fe` (press contract) · `7987524` (location slots) · `65306d1` (rebuild-order inference, press error messages, `press_refused`) · `101b9a2` (two-service test) · this notes commit.

## Tests run + results

`npm test` (= `node --test "test/**/*.test.mjs"`, Node 24.22.0) ran before every push. **Last run: 128 tests, 126 pass, 0 fail, 0 skipped, 2 todo.**

- **New:**
  - `presses` (9): mint and verify, every refusal reason, the single-use race, the negative "no model tool call can produce a valid press" (tools/list visibility, previews mint nothing and send nothing, no / forged / tampered / other-person tickets), the REBASE snapshots and keys, the frame press, an unreachable Morpheus and a refusing Morpheus.
  - `location_chain` (4): the interrupted 3-step chain with re-delivery and a failure flag, inference without a slot, rebuild order after an edit, and turnaround crops.
  - `two_service` (1 + 1 subtest).
- **The 2 todos are one open contract question (Q1 below), not failures I am hiding:**
  - `two_service` › *editor REBASE press → all stale rebuilt*
  - `mw_adapter` › *what Story Atom hands to Morpheus on a press…*

  Both check Morpheus' rebase schema at run time. They turn into normal tests by themselves once Morpheus takes the snapshot fields.
- **Diagnostic, not committed:** I ran the full test once more with a throwaway shim that renamed the two snapshot fields to Morpheus' WIP `base_version` (and mapped the hash). Under the shim the whole REBASE phase passed against the real Morpheus: the press was verified, the rebuild wave was approved, the same press retried reused the same wave, and the Bar's three assets were rebuilt. So only the field names block it.
- **Not run:** the SQL migrations against a real Postgres (`…000300`–`…000700`). There is no local database, and live Supabase is forbidden.

## Choices made where the spec is silent

- **Action names:** `approve`, `frame_regenerate`, `rebase`. Morpheus' WIP uses the same three.
- **payload_hash:** sha256 hex of the canonical JSON of the exact forwarded body without `press_id`. Keys are sorted at every depth, there is no whitespace, and undefined members are dropped. Morpheus' WIP `press.js` does the same.
- **How "hidden from the model" is enforced.** Host metadata (MCP Apps `visibility: ['app']`, ChatGPT `private`) hides the tool. Server-side, the widget ticket enforces it: it rides in `_meta` only, so even a host that ignored visibility gives the model nothing usable. The ticket secret is `SA_PRESS_SECRET`; if that is unset it is derived from `SERVICE_TOKEN`, and in local dev it is per process.
- **verify_press:**
  - It answers 200 with `{valid:false, reason}`; it does not answer 403. Morpheus answers its caller with the 403.
  - A mismatching verify does **not** burn the press.
  - `X-User-Id` must equal `user_id`.
- **The press id is never shown back** to the widget or the model. Only Story Atom and Morpheus see it.
- **FRAME REVIEW:** every CONFIRM DECISIONS press mints a `frame_regenerate` press. Morpheus needs it only when a decision regenerates a prepared job; otherwise the press expires unused.
- **Model-recorded choices** go in `sa_workspaces.press_drafts` (`{rebase:{choices}, frame_regenerate:{decisions}}`) for the widget to prefill. They are never a press.
- **Flags:**
  - `press_failed`: Story Atom could not hand a press over.
  - `press_refused`: Morpheus refused a paid call with no valid press. It is the kind Morpheus raises, so it maps 1:1.
- **REBASE snapshot shapes:**
  - `base_version_snapshot`: `{node_id: version}` of the answered nodes.
  - `stale_set_snapshot`: `[{node, media_id}]`, sorted. `reason` is left out because it is display text.
  - Morpheus' strict schema currently rejects both (Q1).
- **`slot` on link_media:** optional, snake_case, ≤ 60 characters. A location slot that contradicts the role (`reference` + `location_icon`) is refused with `slot_role_mismatch`. Links stored before SA-3 have no slot. For a location, they no longer fill any step: nothing is live yet.

## Open questions

1. **REBASE field names (contract mismatch).** This job's contract text says to send `base_version_snapshot` and `stale_set_snapshot`, and Story Atom does. Morpheus' MW-3 work in progress expects `base_version` (number or string) and a strict schema rejects the two snapshot fields. Its wave key hashes `base_version` plus its own read of stale_set. Pick one set of names and put it in both repo copies (rule 6). Until then, the real REBASE press is refused (400 → `press_failed` flag, nothing paid).
2. **Send `slot` on link_media.** Morpheus stores the slot locally but does not send it. Story Atom now accepts it. Inference covers the location chain, but only an explicit slot is exact: for example, a draft redone while no step is stale and the icon exists would read as the final. This is a contract change (rule 6).
3. **Morpheus gap: a regenerated frame cannot be rebuilt.** In the real run, the frame made by `frame_regenerate` came back from the editor rebuild as `unrouted: no_route`, so it stays in Story Atom's stale_set. The test asserts that the leftover stale items are exactly what Morpheus reports as unrouted. Morpheus needs a route for it.
4. **Widget HTML is still not served** (astra gap 4). The tickets ride in `_meta`, but no `ui://storyhouse/<widget>@<version>` resource renders APPROVE / FRAME REVIEW / REBASE yet. Figma mockups must be agreed first (06).
5. **Morpheus masks its press errors.** It answers `press_required` / `press_invalid` with "Operation failed; retry or reconnect." because they are not in its public error list. Story Atom shows its own message either way.
6. **The migrations need a real Postgres run** (`…000300`–`…000700`).
7. **Still open from SA-2:** Q1 (cleanup/extract fields), Q2 (REBASE `keep_old` on the Story Atom side), Q3 (atomicity of multi-call writes), Q4 (time point versions), Q6 (automatic REBASE flag on new source), Q7 (who confirms states) and Q9 (rejected handoffs in Morpheus' outbox).

---

# BUILD NOTES — JOB SA-2 (Story Atom integration + review fixes) — previous round

Branch: `samo_build_sa1` (pushed to origin after every commit). Spec: `docs/samo/` only; file 12 is the master (READING RULE: the newest Oct 19 decisions win).
Inputs read: `review_sa1.md`, `astra/LATEST.md`, and `mw1/src/core/story-atom.js` (read only; nothing under `mw1` was edited).
Nothing was deployed. No live Supabase or Railway was touched. Nothing was merged or pushed to `samo` or `main`.
**Ruling applied (Nik, 2026-10-19):** the drawn LEVEL DAG arrows are the source of truth. The L3 → World edges (culture, existence, advancements, events → world) stay. "No same-level parents" applies to every pair not drawn. No code change was needed: `config/level_dag.json` already matched the board, and a test pins it.

## What was built this round

| # | Item | Where |
|---|---|---|
| 1 | **Served MCP tools on the store-backed core.** The tools are `story_atom_start / next / submit`, `change`, `find / node / window / source`, `add_source` and `skill`, plus `run`, `projects` (the navigator), `workspace`, `flags` and `rebase`. All of them go through the store, the node forms and the validator. Every project-scoped call checks ownership; someone else's project reads as `NO_SUCH_PROJECT`. The job loop runs over the store: EXTRACT per time point → CLEANUP per 30 → L5 PASS on the same window → LIVING STAGE (validator over the whole graph) → SATISFIED. New source goes back through the stages and ends in REHYDRATE. The frozen prompts from file 10 are in `skill/prompts/`. **The filesystem run store is retired from the served path:** `server.mjs` → `app.mjs` over `createStore()`. | `service/app.mjs`, `service/server.mjs`, `service/sa/{tools,pass,reads}.mjs`, `skill/SKILL.md` |
| 2 | **Story Atom owns users and the shared token.** User ids are `user_<name>`. `findOrCreateUser` maps one web-home sign-in subject to one user. Issuance for web-home's OAuth code exchange gives an access token and a rotating refresh token. Revoking an access token also ends its refresh token. `verify_token` returns `{active, user_id, scopes, …}`, the shape Morpheus reads. Claude fallback: an API key, shown once, that its owner can revoke. Only a sha256 of each secret is stored. `/mcp` needs the token for `tools/call`; without it the reply is `401` with `WWW-Authenticate: Bearer resource_metadata=…`, and `/.well-known/oauth-protected-resource` names web-home as the authorization server. A read-only token cannot use the write tools. | `service/sa/auth.mjs`, `supabase/migrations/…000500_sa_tokens.sql` |
| 3 | **Every handoff Morpheus calls**, matching `story-atom.js`: `GET /internal/health`, and POST `verify_token`, `required_media`, `stale_set`, `link_media` (with `workspace_id`, `time_point`, `rebase` and snap-back), `raise_flag` and `frame_flag`. Every call needs `Authorization: Bearer SERVICE_TOKEN`, plus `X-User-Id` when it is made for a person. For web-home: `users`, `issue_token`, `refresh_token`, `revoke_token` and `api_keys`. SA → MW client: `rebase_choices` (the idempotency key is derived from the answers), plus forwarding of frame-review and approve presses. Contract tests use the same payload shapes. **A cross-repo test drives Morpheus' real adapter against this server** and checks our SA→MW payloads against Morpheus' own zod schemas. | `service/sa/{internal,morpheus,media}.mjs`, `test/sa/{handoff_contract,mw_adapter}.test.mjs` |
| 4 | **review_sa1 fix list 1–9.** (1) Marking the living stage complete re-validates every node and raises one flag per problem, without duplicates. (2) Ids are unambiguous: code inserts `named_` (`character_named_interior_bob`, `time_named_point_3`), and a `time_point_*` id in `born_from` is always rejected. (3) The flag field is `node`: a migration renames `sa_flags.target`, and raise_flag maps 1:1. (4) A store failure inside a background run is never left as an unhandled rejection. A startup sweep marks leftover `running` rows `RUN_INTERRUPTED` and flags them. (5) `segmentSource` is idempotent per source and all-or-nothing. It runs one at a time per project, retries on CONFLICT, and a unique index backs it in SQL. (6) The TIME POINT, STATE, WORKSPACE and FLAG forms are built, `time_of_day` is an enum, and CAST billing is counted by code. (7) The location field is `interior_exterior`, and `worn_by` is a list (see below). (8) The ruling is applied (above). (9) A DOCX numeric entity outside Unicode now gives `DOCX_PARSE_FAILED`. | `service/sa/*`, `service/docx.mjs`, migrations `…000300`, `…000400`, `test/sa/{review_fixes,contract_forms}.test.mjs` |
| 5 | **Workspace lifecycle.** Create (default = all time points in story order), select, reorder (any subset, in its own running order), set media style + style ref, delete (removes nothing from core). The first workspace is selected automatically, and the first media style picked becomes the core default. `required_media` is scoped to the workspace's time points and emits Morpheus route slots. `link_media` keeps the truth in core: frames, boards, clips and comic pages also link back to their original time point (snap-back), and the workspace keeps pointers only. `stale_set` returns the stale current links per workspace. A board is 6 time points, split at a location change; sublocations stay on the parent board. | `service/sa/{workspaces,media,stale,time_points,states}.mjs`, `test/sa/workspaces.test.mjs` |

Commits this round: `b6cffde` (core fixes) · `7b3e390` (TIME POINT / STATE forms, billing) · `43ac03a` (workspaces + media handoffs) · `5b152cc` (shared token) · `48bdca9` (served tools + internal API) · `4012caf` (real Morpheus adapter test) · `a955a96` (Supabase-adapter served test) · this notes commit.

## Tests run + results

`npm test` (= `node --test "test/**/*.test.mjs"`, Node 24.22.0) ran before every push. **Last run: 115 tests, 115 pass, 0 fail, 0 skipped, 0 todo.**

- **New this round:** `review_fixes` (12), `contract_forms` (5), `workspaces` (8), `auth` (5), `handoff_contract` (10), `served_tools` (6), and `mw_adapter` (3). `mw_adapter` uses the real `mw1` adapter and skips itself when `../mw1` (or `MW1_DIR`) is absent. One more test runs the served loop and the handoffs through the Supabase adapter over the fake PostgREST.
- **Changed:**
  - `test/cloud-loop.test.mjs` now boots `service/server.mjs` as its own process (memory store, `SA_DEV_USER`) and completes the loop over HTTP.
  - `test/source-path.test.mjs` and `test/upload.test.mjs` were ported to the served tools.
  - `test/living-stage.test.mjs` was removed: it tested the retired filesystem-served loop, and `served_tools` covers it.
- **Not run:** the SQL migrations against a real Postgres. There is no local database, and live Supabase is forbidden. Run `supabase db reset` locally, or apply them to a branch database, before trusting `…000300`–`…000600`.

## Choices made where the spec is silent (simplest option consistent with it)

- **Unambiguous ids.** If `<prefix>_<slug>`, or its numbered copy `_2`, would read as another kind or as a time point, code builds `<prefix>_named_<slug>` instead. `kindFromId` returns null for `time_point_*`.
- **WARDROBE `worn_by` is a list** of character ids. File 10 says "same outfit on two people = two links, one node"; file 12 says `worn_by(character id …)`. A list holds one or many.
- **Flags.**
  - The field is `node`.
  - The FLAG FORM `kind` is an enum (`service/sa/flags.mjs`). It includes Morpheus' system kinds (`provider_failure, link_failed, tagging_failed, story_atom_unreachable, dialogue_incomplete`) and `review_finding`.
  - Morpheus may send any snake_case kind. An unknown one is stored as `other`, with `[original_kind] ` at the start of the message.
  - A run's flag has the run id as its `node`.
  - Re-validation never raises the same open flag (kind + node + message) twice.
- **TIME POINT FORM.**
  - `id`, `order` and `source_span` are code-owned, and an entry that sends one is rejected by name. The same goes for `id` and `billing` on the other forms.
  - A field left out of the entry is flagged as "not yet captured". An explicit `[]` or `''` means "none here" and is not flagged.
  - `time_of_day` is never flagged, because empty means "carries over from the last stated one".
  - **time_of_day enum:** `dawn, morning, midday, afternoon, late_afternoon, dusk, evening, night`, taken from the spec's examples.
- **Billing.** A cast member's billing weight is the number of distinct time points they appear in: their node's `time_points` plus every TIME POINT whose `cast` lists them. Ties go to the earlier first appearance, then to the id. `castFor(time points, cap 9)` gives a board's cast in billing order.
- **STATE FORM.**
  - Stored in `sa_nodes` as kind `state`, with id `state_<of_node>_<n>`.
  - Its level is the base's level, and `born_from = [of_node]`: exactly one base, which is a character, location, prop or wardrobe node.
  - It goes stale when its base changes, and it is versioned with first write wins.
  - It can be written only through `story_atom_change`. Code does not check that the write comes from the CONFIRM STATES step.
- **Media links.**
  - A link is stored on the core row it belongs to: `sa_nodes.media`, `sa_time_points.media`, the project cover in `cover_media_id`, and workspace audio as a workspace pointer.
  - Links are idempotent on `link_id`.
  - "Current" means the newest link per role / workspace / time point; older ones are version history.
  - A **rebase link** supersedes the node's older links of that role. It marks the node's other media, and every node born from it, stale, and it clears the node's own stale state.
  - A **form edit** marks the node's own media, and the frames it is in, stale.
  - A rebuild link on the current base clears the node's stale state once none of its current links are stale.
- **stale_set.** One item per stale current link in scope (core links, or links of that workspace), with no duplicate node + media pairs. A stale node with nothing linked gives one item with `media_id: null`.
- **required_media slots** use Morpheus route names:
  - Per node: characters → `cast_turnaround`; props → `prop_grid`; wardrobe → `wardrobe`; a top-level location → `location_draft`, `location_icon` and `location_final`; a sublocation → `sublocation`; a state → `cast_state`, `location_state`, `prop_mode` or `wardrobe`, by its base's kind.
  - Per board: `storyboard`, filled when every time point of the board has a frame or board link. Then `clip` (film, trailer, social, music_video) or `comic_page` (comic). Both are keyed on the board's first time point and list the board's `time_points`.
  - Any current link with a matching role fills a slot, so uploads and promoted media count.
- **frame_flag.** Records `{value, at}` per workspace on the time point. `regenerate` and `edit` raise a `frame_review` flag on that time point; `keep` resolves it.
- **Tokens.**
  - Stored in a new table, `sa_tokens`. It is not in DEPLOYMENT v0.2's table list, but Story Atom issues the token, so it holds the records.
  - Lifetimes: access tokens 1 h; refresh tokens 30 d, rotated on use; API keys until revoked.
  - Secret prefixes: `story_atom_token_`, `story_atom_refresh_`, `story_atom_key_`. Scopes are Morpheus' four.
  - The web-home side of OAuth (DCR, PKCE codes, consent) belongs to web-home. It calls `/internal/users` and `/internal/issue_token` at the code exchange.
- **Graph pass.**
  - Progress lives in `sa_projects.graph_pass`: the highest time point order each stage has covered.
  - Rejected entries do not hold up the loop. Each one is a flag and is listed in the reply, and the agent fixes it with `story_atom_change`.
  - A submit for a job that is not the current one is refused, and the current job comes back.
  - The EXTRACT window is 1 time point; `SA_EXTRACT_WINDOW` overrides it.
  - New source after the living stage re-opens it (`living_stage_completed_at = null`, so born_from may be pending again, rule 15). The closing job is then REHYDRATE.
- **Served extras.**
  - The ROLE + SOUL reinforcement is appended as a second text item on every tool result.
  - One `sh_observations` row is written per tool call: tool, user, project, host, args size, latency, ok / error code. The arguments themselves are never stored.
  - Error logs go to stderr as JSON with code, stage and correlation id, never arguments or paths.
  - `/events` and `/api/runs` (the old fs UI endpoints) are gone; widgets poll `story_atom_run` / `story_atom_next`.
  - `SA_DEV_USER` lets local runs skip the token, and only when no `SERVICE_TOKEN` is set.
- **Legacy modules kept but off the served path:** `service/{core,living,schema_mode,file-start,tool-contract}.mjs`. The `package.json` exports still point at two of them. Delete them once nothing outside this repo imports them.

## Open questions

1. **The frozen cleanup and extract prompts ask for structures the forms do not carry.** These are MERGE / SPLIT, `inside` (the location `parent` field covers this one), dialogue `spoken_by`, action `done_by` / `involves`, prop `held_by` and `positioned_at`. None of them is a field on the contract forms (file 12 § NODE FORM SCHEMAS). Adding them is a contract change (rule 6: version bump + both repo copies). What are the exact fields?
2. **REBASE `keep_old` on the Story Atom side.** Morpheus restores the previous media. Should Story Atom also make the previous node version current again, or only clear the stale marks? This is not built.
3. **Atomicity** (SA-1 Q5, still open). A node write or a link write is several PostgREST calls. The version compare-and-set protects the node itself, but a crash mid-write can leave a version or edge row behind. If that matters, move these writes into SQL functions (RPC).
4. **Time points have no version.** The TIME POINT FORM has no first-write-wins check (rule 13 names graph nodes only). Should time points carry a version?
5. **Widgets** (astra gap 7). The `ui://storyhouse/<widget>@<version>` resources (navigator, flag / rebase forms, download) are not served yet. The tools already return structuredContent the widgets can use.
6. **REBASE flag on new source.** Slot 5 says a REBASE flag is raised when new material changes a node that already has media. Today the agent raises it through the FLAG FORM; code does not raise it automatically.
7. **Who confirms states.** The STATE FORM is open to `story_atom_change`. Should code limit it to the CONFIRM STATES step (skill 13)?
8. **The migrations need a real Postgres run** (`…000300`–`…000600`). This includes the `sa_flags.target → node` rename and the `sa_nodes` kind check that adds `state`.
9. **Rejected handoffs on the Morpheus side.** Morpheus was updated in parallel (mw1 `82e1eb1`) to accept `user_<name>`, which closes the identity mismatch in astra critical item 3; `mw_adapter.test.mjs` pins it. Still open: when Story Atom rejects a link or flag with a 4xx, the item stays `failed` in Morpheus' outbox. Should the person see those?

---

# BUILD NOTES — JOB SA-1 (Story Atom core) — previous round

SA-2 status of SA-1's open questions: Q1 is settled by Nik's ruling (arrows win). Q3 and Q4 are built: the served tools now run on the store-backed core. Q6 is built: the TIME POINT and STATE forms exist. Q7 is resolved: the branch is pushed. Q5 is still open (see SA-2 Q3).

Branch: `samo_build_sa1`. Spec: `docs/samo/` only, with file 12 as the master (READING RULE: the newest Oct 19 decisions win).
Nothing was deployed. No live Supabase or Railway was touched. Nothing was merged or pushed to `samo` or `main`.

## What was built

| # | Item | Where |
|---|---|---|
| 1 | Supabase migration **files** for `sa_users, sa_projects, sa_sources, sa_time_points, sa_nodes, sa_edges (born_from), sa_node_versions, sa_workspaces, sa_flags, sa_runs` and `sh_observations` (30-day prune function). They are repeatable (`if not exists`), have RLS on, and check the id format in SQL. Not applied anywhere. | `supabase/migrations/` |
| 2 | Storage layer: one async store interface (`insert / get / list / update(with match) / remove`). It has an **in-memory** store (tests, local) and a **Supabase** store (PostgREST over `fetch`, no new dependency). `createStore()` picks Supabase when `SUPABASE_URL` + `SUPABASE_SECRET_KEY` are set. | `service/sa/store/` |
| 3 | One shared LEVEL DAG config: 40 kinds, levels, id prefixes, glossary lines, and `born_from` = every LEVEL DAG arrow on the board. A test parses file 12 and compares it edge for edge. | `config/level_dag.json`, `service/sa/level_dag.mjs` |
| 4 | Node form builder: one form per kind = the LEVEL FORM fields + the contract's kind fields (CAST, LOCATION, PROP, FACTION, WARDROBE, RELATIONSHIP). Enums for fixed values, a glossary line on every field, option lists for every reference. **Code builds every id**; an entry that sends `id` is rejected. Batched, one node per entry. | `service/sa/forms.mjs`, `service/sa/ids.mjs` |
| 5 | Validator: rejects disallowed `born_from`, cycles, and missing time point links (genre and theme are exempt). `born_from` may be pending until the living stage and is enforced after it. First write wins on the node version (compare-and-set). Every rejection raises a flag. An empty optional field raises a flag, and the write still goes through. | `service/sa/validator.mjs`, `nodes.mjs`, `flags.mjs` |
| 6 | Stale propagation along `born_from` only, from the changed node to everything born from it, transitively. It runs on every successful update. Also `staleSet(workspace)`, scoped to a workspace's time points (SA-2 adds the media ids). | `service/sa/stale.mjs` |
| 7 | Upload to plain text for PDF, DOCX, TXT and MD, stored as `sa_sources` (format, sha256, word count), then cut into 25-word `time_point_NNNN` with source spans. DOCX support is new and has no dependency (`service/docx.mjs`). | `service/sa/sources.mjs`, `service/upload.mjs` |
| 8 | Background runs: a long tool returns `{run, status:'running'}` at once, and the work runs in the background. Callers poll `readRun` (`run, job, jobs, done, result/error`) and get events on `runEvents`. This ports the pregraph-loop pattern, with the state moved from `runs/*/state.json` to `sa_runs`. A failure marks the run `failed` with an error code (never raw text) and raises a flag. `startIngest` = upload → source → time points as one run. | `service/sa/runs.mjs` |

Entry point: `service/sa/index.mjs`.

## Tests run + results (SA-1)

`npm test`: **66 tests, 66 pass, 0 fail** (13 of them existed before SA-1).

## Choices made where the spec is silent (SA-1; still in force unless SA-2 above says otherwise)

- **Kind keys** are the board labels in snake_case (`characters`, `time_of_day`, `character_interior`). **Node ids** use the contract prefixes (`character_`, `location_`, `prop_`, `wardrobe_`, `faction_`). Other kinds use a singular or same-name prefix (`goal_`, `event_`, `arc_`, `tone_`, …), listed in the config.
- **Same name twice** in one project gives a numbered id (`character_evan_mercer_2`) instead of merging; cleanup decides merges. To change a known node, the agent picks it from `known_nodes` and sends `node` + `expected_version`.
- **Pending `born_from`**: before the living stage, `born_from` may be empty, or may name a parent id that does not exist yet. The parent's kind is read from its id prefix, and the edge must still be allowed by the DAG. The edge becomes `resolved` when that node is written. After `sa_projects.living_stage_completed_at` is set, a non-root kind needs at least one existing parent and no pending ones.
- **L1 kinds** (time, space, genre, theme) have no `born_from`. Their root link is `time_points[]`, matching the board arrows into TIME POINTS.
- **Empty optional field flag**: one flag per written node, listing the empty fields. `born_from` is not counted: before the living stage it is "pending", not "empty".
- **Ids**: flags are `flag_NNNNNN` per project; runs are `run_YYYYMMDD_HHMMSS_NNNNNN`; sources are `source_NNNN`.
- **Time of Day** follows its only arrow (Time of Day → Time); `time_of_day → setting` is rejected.
- `sa_*` is keyed to `sa_projects`, never to `mwcp_projects` (Story Atom owns projects and users, Oct 19).
- ~~Location interior/exterior field named `setting`~~ → renamed `interior_exterior` in SA-2.