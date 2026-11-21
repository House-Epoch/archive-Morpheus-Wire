---
permalink: luna-portal/repos/story-atom/docs/story-atom-spec
title: STORY_ATOM_SPEC
type: note
---

# STORY ATOM — BUILD SPEC (toward contract v0.2)
Derived from the Master Plan board + `STORYHOUSE_CONTRACT.md`. Board wins on conflict. Status: [KEEP] [CHANGE] [BUILD] [DELETE].

## A. Role
Memory, database, primary UI. Owns graph, core, workspaces, forms, validator, flags, stale/rebase, flag form, rebase form, download, navigator. Never calls a media provider.

## B. Today (audited)
[KEEP] 25-word time points, form-based job loop (`story_atom_start / submit / next / runs / skill`), living-stage tools (`find / node / window / source / change / add_source`), windows of 30.
[CHANGE] `details` freeform; wardrobe as a kind; billing; loose time-of-day/style nodes.
[BUILD] everything below.

## C. Schema
1. [CHANGE] `details` → `appearance {age, hair, clothing, face, condition, mark}`, verbatim only. Update every reader (Stage B, living stage, tools).
2. [BUILD] wardrobe nodes (`ward_`, `worn_by[]`, many wearers allowed); factions (`fac_`, members, basis); relationships.
3. [BUILD] location `interior|exterior`, `contents[]`, `parent`; prop `owner`, `condition`.
4. [BUILD] identities + states (differences only, pinned to time points, confidence).
5. [BUILD] all level kinds as nodes with `born_from[]` + time point links (Level DAG, contract §6).
6. [BUILD] media fields on every node + time point; version history (old kept); downstream links.
7. [BUILD] workspace tier + snap-back + style library; L6 media style per workspace, core default.
8. [BUILD] node version for concurrency (rule 13); usurper ordering (rule 14).

## D. Forms + validator
[CHANGE] extend `story_atom_skill` forms to every kind in contract §5. [BUILD] validator: allowed `born_from` per DAG, no cycles, time point link required; reject = flag. `story_atom_change` writes go through the same forms.

## E. Ingest prompts (registry slots; italic inserts on the board)
[CHANGE] 2 EXTRACT (window 1): + wardrobe, forms only, no born_from.
[CHANGE] 3 CLEANUP (window 30): wardrobe `worn_by`; L2–L4 easy reaches (setting, era, principles, tone, story time, genre/theme candidates, world, culture, existence, advancements, events, information, factions); born_from.
[BUILD] 3B L5 PASS (same window): goals, conflicts, arcs, plot, perspective, narrator, relationships, motifs, character interior.
[CHANGE] 4 LIVING STAGE: join candidates, one theme + genre, Progression; L6 expression as talking points.
[CHANGE] 5 REHYDRATE: same passes on new time points; rebase flag where media exists.
[CHANGE] 1 AGENT.md: workspaces, seams, flag bucket every turn, reinforcement appended by code.

## F. Stores + logic
[BUILD] flag bucket (kinds incl. provider_failed, ceiling_hit, rebase, workspace_rebase, validator_reject, write_conflict, state_evidence). [BUILD] stale along `born_from` + downstream media; `stale_set`. [BUILD] `required_media(workspace)`. [BUILD] receive `link_media`, `raise_flag`, `frame_flag`, `rebase_choices`. [BUILD] service token auth.
No credit ledger (rule 12).

## G. UI
[CHANGE] project navigator (states + open flags). [BUILD] flag form, workspace picker, rebase form, download.

## H. Build order
1 appearance rename + migration · 2 forms for all kinds + validator · 3 wardrobe/faction/relationship + level kinds + born_from · 4 ingest prompts 2/3/3B/4/5 · 5 media fields + versions + downstream links · 6 workspaces + snap-back · 7 flags + forms UI · 8 stale/rebase + concurrency · 9 contract endpoints + service token · 10 acceptance test on Julie.

## I. Deployment (see DEPLOYMENT_PLAN.md)
[BUILD] storage adapter: replace fs JSON (core.mjs, living.mjs, SA_DATA_DIR) with Supabase sa_* tables keyed to mwcp_projects.id.
[BUILD] accept SERVICE_TOKEN + user id; private service only (no public domain).
[CHANGE] merge test/cloud-pregraph-loop into main; fix the failing storyatom-cloud-mcp deploy; delete storyatom-pregraph-test service.
[BUILD] new repo storyatom-cloud-sdk: Story Atom widgets (graph navigator, source view, APPROVE, frame review, flag/rebase forms, download), Story Atom branding; deployed on the renamed SDK Railway service (was morpheus-cloud-sdk).