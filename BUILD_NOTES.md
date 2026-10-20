# BUILD NOTES — JOB SA-1 (Story Atom core)

Branch: `samo_build_sa1`. Spec: `docs/samo/` only, with file 12 as the master (READING RULE: the newest Oct 19 decisions win).
Nothing was deployed. No live Supabase or Railway was touched. Nothing was merged or pushed to `samo` or `main`.

## What was built

| # | Item | Where |
|---|---|---|
| 1 | Supabase migration **files** for `sa_users, sa_projects, sa_sources, sa_time_points, sa_nodes, sa_edges (born_from), sa_node_versions, sa_workspaces, sa_flags, sa_runs` and `sh_observations` (30-day prune function). Repeatable (`if not exists`), RLS on, id format checked in SQL. Not applied anywhere. | `supabase/migrations/` |
| 2 | Storage layer: one async store interface (`insert / get / list / update(with match) / remove`) with an **in-memory** store (tests, local) and a **Supabase** store (PostgREST over `fetch`, no new dependency). `createStore()` picks Supabase when `SUPABASE_URL` + `SUPABASE_SECRET_KEY` are set. | `service/sa/store/` |
| 3 | One shared LEVEL DAG config: 40 kinds, levels, id prefixes, glossary lines, and `born_from` = every LEVEL DAG arrow on the board. A test parses file 12 and compares it edge for edge. | `config/level_dag.json`, `service/sa/level_dag.mjs` |
| 4 | Node form builder: one form per kind = LEVEL FORM fields + the contract's kind fields (CAST, LOCATION, PROP, FACTION, WARDROBE, RELATIONSHIP). Enums for fixed values, a glossary line on every field, option lists for every reference. **Code builds every id**; an entry that sends `id` is rejected. Batched, one node per entry. | `service/sa/forms.mjs`, `service/sa/ids.mjs` |
| 5 | Validator: rejects disallowed `born_from`, cycles, and missing time point links (genre and theme are exempt). `born_from` may be pending until the living stage and is enforced after it. First write wins on the node version (compare-and-set). Every rejection raises a flag. An empty optional field raises a flag and the write still goes through. | `service/sa/validator.mjs`, `nodes.mjs`, `flags.mjs` |
| 6 | Stale propagation along `born_from` only, from the changed node to everything born from it, transitively. It runs on every successful update. Also `staleSet(workspace)` scoped to a workspace's time points (`media_id` is null; Morpheus Wire joins media). | `service/sa/stale.mjs` |
| 7 | Upload to plain text for PDF, DOCX, TXT and MD, stored as `sa_sources` (format, sha256, word count), then cut into 25-word `time_point_NNNN` with source spans. DOCX support is new and has no dependency (`service/docx.mjs`). | `service/sa/sources.mjs`, `service/upload.mjs` |
| 8 | Background runs: a long tool returns `{run, status:'running'}` at once and the work runs in the background. Callers poll `readRun` (`run, job, jobs, done, result/error`) and get events on `runEvents`. This ports the pregraph-loop pattern, with state moved from `runs/*/state.json` to `sa_runs`. A failure marks the run `failed` with an error code (never raw text) and raises a flag. `startIngest` = upload → source → time points as one run. | `service/sa/runs.mjs` |

Entry point: `service/sa/index.mjs`.

## Tests run + results

`npm test` (= `node --test "test/**/*.test.mjs"`, Node 24.22.0): **66 tests, 66 pass, 0 fail.** This includes the 13 tests that were already there.

- `test/sa/store.test.mjs` runs the same contract suite against the memory store and against the Supabase store backed by a fake PostgREST. It also checks auth headers, error mapping, filter encoding, and that the migration tables match the store tables.
- `test/sa/level_dag.test.mjs` checks the config against the board arrows (parsed from file 12), that the DAG is acyclic, and the prefix lookup.
- `test/sa/validator.test.mjs`, `forms.test.mjs`, `stale.test.mjs`, `sources.test.mjs`, `runs.test.mjs` cover each rule above.
- `test/sa/supabase_flow.test.mjs` runs the whole flow through the Supabase adapter: ingest → forms → pending → resolve → conflict → stale → living-stage enforcement → flags.

Not run: the SQL migrations against a real Postgres. There is no local Postgres, and the job forbids live Supabase. Run `supabase db reset` locally, or apply to a branch database, before trusting them.

## Choices made where the spec is silent (simplest option consistent with it)

- **Kind keys** are the board labels in snake_case (`characters`, `time_of_day`, `character_interior`). **Node ids** use the contract prefixes (`character_`, `location_`, `prop_`, `wardrobe_`, `faction_`). Other kinds use a singular or same-name prefix (`goal_`, `event_`, `arc_`, `tone_`, …), listed in the config.
- **Same name twice** in one project gives a numbered id (`character_evan_mercer_2`) instead of merging. Cleanup decides merges. To change a known node, the agent picks it from `known_nodes` and sends `node` + `expected_version`.
- **Pending `born_from`**: before the living stage, `born_from` may be empty, or may name a parent id that does not exist yet. The parent's kind is read from its id prefix (longest prefix wins), and the edge must still be allowed by the DAG. The edge becomes `resolved` when that node is written. After `sa_projects.living_stage_completed_at` is set, a non-root kind needs at least one existing parent and no pending ones.
- **L1 kinds** (time, space, genre, theme) have no `born_from`. Their root link is `time_points[]`, matching the board arrows into TIME POINTS.
- **Empty optional field flag**: one flag per written node listing the empty fields, not one per field. `born_from` is not counted, because it is "pending", not "empty".
- **Wardrobe `worn_by`** is a list ("same outfit on two people = two links, one node").
- **Flag ids** are `flag_NNNNNN` per project. **Run ids** are `run_YYYYMMDD_HHMMSS_NNNNNN`. **Source ids** are `source_NNNN`.
- **Flag kinds** (enum in `flags.mjs`): `invalid_form, empty_optional_field, disallowed_born_from, born_from_cycle, missing_time_point_link, missing_born_from, write_conflict, run_failed, source_rejected`.
- **Location interior/exterior** field is named `setting`, as in the frozen EXTRACT prompt.
- `sa_*` is keyed to `sa_projects`, never to `mwcp_projects`. This follows the Oct 19 decision that Story Atom owns projects and users, which supersedes 07's "keyed to mwcp_projects.id".

## Open questions

1. **Same-level parents.** The DAG rules say "no same-level parents", but the board's own arrows draw `culture→world`, `existence→world`, `advancements→world`, `events→world` (all L3). The job says to encode the arrows exactly, so these four edges are allowed. A test pins them. Confirm which wins.
2. **Time of Day.** The EXTRACT build notes say "linked to setting", but the only arrow is Time of Day → Time. The validator follows the arrow and rejects `time_of_day → setting`.
3. **The legacy pregraph loop is not ported yet.** `core.mjs`, `living.mjs` and `schema_mode.mjs` still keep their own state and graph in fs JSON. The new store-backed core sits beside them. Moving the ingest stages onto `sa_nodes` through the forms belongs with the ingest-stage prompts work (09: stages 2/3/3B/4/5), and is the remaining part of "fs → Supabase". Should SA-2 do it?
4. **The new core is not on the MCP tool surface.** `startIngest` / `readRun` / `submitForm` are library functions. The host contract's public tool list does not name a run-status tool, and project/user scoping needs the shared token (build step 7/10). Which tool names should be used?
5. **Atomicity.** A node write is several PostgREST calls (node, version, edges, pending resolution, stale). The version compare-and-set protects the node itself, but a crash mid-write can leave a version or edge row behind. If that matters, move the write into a SQL function (RPC).
6. **STATE and TIME POINT forms** are not in this job's list. Time points are created by segmentation; their fields (location, cast, …) and STATE writes (CONFIRM STATES only) are still to build.
7. **Push failed.** `git push` to `origin` returned 403 ("Write access to repository not granted") for the GitHub account on this machine. All commits are local on `samo_build_sa1` and need pushing by someone with write access.
