---
permalink: luna-portal/repos/morpheus-media/docs/samo/01-shared-contract
title: 01-shared-contract
type: note
---

# 01 · SHARED CONTRACT v0.3 — Story Atom ⇄ Morpheus Wire

## 1 Glossary (never rename one side alone)
- **ids** - every id, title, node and storage key is full-word lowercase snake_case (character_evan_mercer, time_point_0001). Canonical. No short ids anywhere.
- **project** — container: one core, many workspaces. Has a 2:3 project cover.
- **core** — graph + all references + all media; the only place truth lives.
- **workspace** — ordered time point IDs + output type + media style + style ref + media pointers; scopes generate, cost, stale. Deleting it removes nothing from core.
- **time point** (`time_point_0001`) — one 25-word moment = one frame = 8 s.
- **board** — 6 consecutive time points (workspace order). User word: "storyboard". Code word: director board (internal only).
- **identity** — base look of a cast member; age variant = new identity edited from base.
- **state** — differences only, pinned to time point IDs; edited from its own identity/base, never state-from-state.
- **cast · location · sublocation · prop** — entity kinds; field `appearance` (not `details`).
- **reference / reference sheet** — 16:9 stitched sheet, cast cap 9, priority-drop.
- **media style** — L6, per workspace; core keeps a default. **genre** — L1.
- **required media** — a slot the workspace needs and lacks.
- **stale** — base changed, must rebuild. **rebase** — `rebase=true` link = new base.
- **flag** — `open | resolved | dismissed` (NO = dismissed, never returns).
- **approval** — the person (APPROVE button, or present then confirm in chat/voice through story_atom_approval), or the agent's own approve when the person delegated it in chat; regenerate button gates remain.
- **wardrobe** (`wardrobe_<name>`) — own node kind, emitted in first pass, `worn_by` linked in cleanup.
- **faction** (`faction_<name>`) — own node kind.

## 2 Ownership
**Story Atom:** graph · core · workspaces · node forms · validator · flags + flag bucket · stale/rebase logic · flag form · rebase form · download widget · project navigator · Supabase `sa_*` schema · widget SDK service.
**Morpheus Wire:** route table · providers (Higgsfield, Runway) · OAuth server · jobs · compositors (shot layout sheet, reference sheets, director board, style transfer) · assembly/stitch + render · approve widget logic · frame review logic · editor execution.

## 3 Handoffs (SERVICE_TOKEN + user id over *.railway.internal)
```
SA → MW  required_media(workspace_id) → [{node, slot, kind}]
SA → MW  stale_set(workspace_id)      → [{node, media_id, reason}]
MW → SA  link_media {node, media_id, role, workspace_id, time_point, rebase}
MW → SA  raise_flag {project_id, source:"system", kind, node, message}
SA → MW  rebase_choices {"rebase":[{node, choice: rebase|edit_only|keep_old}]}
MW → SA  frame_flag {time_point, value: regenerate|edit|keep}
```
Verified 2026-10-18: link_media EXISTS (`link_node_media`, `run_link_media` → add workspace_id, time_point, rebase). required_media = CHANGE `estimate_wave` / `request_wave_approval` / `read_wave` to scope by workspace. `raise_flag`, `stale_set`, `rebase_choices`, `frame_flag` = MISSING → build. No service token exists in either repo → build.

## 4 Rules
1. Truth only in core; workspaces never edit core truth.
2. Snap-back: every frame/clip also links to its original time point.
3. Every failure raises a flag.
4. Nothing paid without the person's approval: APPROVE button, contextual saved-wave chat/voice confirmation, or the agent's own approve when the person delegated it in chat (regenerate/editor widget gates remain).
5. NO BUDGET CEILING (decided with Nik). Every paid job still needs APPROVE.
6. Contract change = version bump + both repo copies.
7. NODE WRITES ARE FORMS: forms generated from this contract; flat fields, enums for kinds, one-line glossary description per field, one node per entry, batched; code validates + rejects mismatches; empty optional field = flag, never a failed write; prompts say what to capture, not how to format.
8. Editor stitches + renders only; no full editing / motion graphics; materials downloadable anytime.
9. LEVEL DAG: every kind has a form with `born_from[]` + time point links. Roots = time points.
10. VALIDATOR rejects DAG-disallowed born_from edges, cycles, missing time point links; rejection = flag.
11. STALE follows born_from only, upward from the changed node.
12. NO CREDIT TRACKING (decided with Nik): no ledger, no ceiling, no savings banner. Only the provider route-table cost estimate shown at APPROVE.
13. CONCURRENCY: first write wins (node version); loser rejected + flag. Running generation finishes on old base → marked stale → offered for rebuild.
14. USURPER: newest request for the same item becomes current; earlier results drop into version history in request order; nothing cancelled or flagged.
    RESOLVED with Nik (13 vs 14): FIRST WRITE WINS applies to graph nodes (a second write against a stale version is rejected + flag). NEWEST REQUEST WINS applies to media jobs only: a newer request for the same output cancels the older one if still queued (a job already running finishes and is kept as a version).

## 5 Node forms
- CAST: `character_<name>` · name · appearance · marks[] · identity_of(cast|null) — billing counted by code
- WARDROBE: `wardrobe_<name>` · name · appearance · worn_by(cast) · time_points[]
- STATE: id · of_node · differences · time_points[] · confidence(0–1)
- LOCATION: `location_<name>` · name · interior|exterior · appearance · contents[] · parent(location|null)
- PROP: `prop_<name>` · name · appearance · owner(cast|null)
- TIME POINT: `time_point_0001` · order · location · cast[] · props[] · action · dialogue[] · time_of_day(enum) · source_span
- WORKSPACE: `workspace_<name>` · name · output(film|trailer|social|comic|music_video) · time_points[] · media_style · style_ref
- FLAG: id · source(system|user) · kind(enum) · target · message · created · status(open|resolved|dismissed)
- LEVEL (40 kinds — canonical list in 02-level-dag.md): id · kind(enum) · name · description · born_from[] · time_points[] · confidence(0–1)
- FACTION: `faction_<name>` · name · members[cast] · basis(workplace|uniform|allegiance|family|other)
- RELATIONSHIP: id · from(cast) · to(cast) · type · time_points[]

Story Atom writes are ALREADY form-based (`story_atom_start → submit → next`, `story_atom_skill`); extend with every level kind + born_from; route `story_atom_change` through the same forms. Raw document tools are dropped; source lives in Story Atom (`story_atom_source`, `story_atom_add_source`).

## 6 Delete from Morpheus
`graph_node, save_graph, run_graph_batch, read_graph, query_graph, get_chr_window_graph, get_time_window, get_story_node, write/update_story_node, vault_*, list/read/write_document, *_agent_task, plan_board director preset`. Background agent tasks dropped. `compose_ingredient_sheet` / `prepare_board_ingredients` → sheet-stitch code. KEEP `set_master_audio`, `set_clip_audio`, provider job loop, waves.

## 7 Migration
Supabase is pre-approved for wipe-and-rebuild (test data only). Repeatable migrations, multi-project, multi-user. Renames: reference-plates → generate-references · media-style · `media_style_sample`.

## 8 Acceptance test (definition of done) — on "Julie"
1 source → extract → cleanup → L5 → living stage via forms; validator 0 rejects · 2 open workspace (trailer, 6 time points, style trial) · 3 APPROVE → references + sheet stitch · 4 storyboard one-shot → frame review → one regenerate · 5 video clip → link_media with snap-back · 6 editor hair change (rebase) → rebase form → all stale rebuilt · 7 download widget appears · 8 forced provider failure → flag in bucket · 9 reset script deletes the test project (nodes, media, runs, flags). PASS = every step leaves graph and flags consistent; run live in ChatGPT with both connectors installed.

## 9 Additive cloud operation contract — v0.3 (2026-10-20)

This section records the implemented additions. Earlier implementation-status paragraphs are historical snapshots; it does not change graph/media ownership or paid approval requirements.

### Graph reasoning and correction
- Graph job results expose `completion_scope: "graph_workflow"`, `done`, `graph_done`, `blocked`, a saved `resume` point and `next_action` (`kind`, `tool`, `arguments`). Accepted submission returns the next job. A worker's final summary is not evidence of completion; its parent verifies canonical state and resumes incomplete actionable work.
- Ingest-run reads use `completion_scope: "ingestion"` and `graph_status: "not_checked"`; ingest completion does not assert graph completion.
- `semantic_relation` form: `node`, `expected_version`, `operation: add|remove`, `relation: done_by|spoken_by|involves|held_by|positioned_at`, `target`, `time_points[]`, optional source-worded `position` for positioned_at. Source/target kinds and project-local active references are validated. Facts are time-scoped, versioned and separate from born_from/DAG edges.
- `node_retire` form: `node`, `expected_version`, `reason`, source evidence `time_points[]`, optional existing `replacement` for provenance. Correct references through their existing forms first. Retirement refuses incoming references and linked media; it writes a versioned tombstone and preserves history. Active reads, validation and production planning exclude retired nodes; historical IDs are never reused.
- Generic atomic merge, split and retype are not exposed. Retirement requires one active project writer and does not claim a cross-node transaction.
- Structural SATISFIED, source completeness, open review findings and media readiness are distinct acceptance checks. Supplied dangling/wrong-kind references are invalid; unknown optional source facts are not fabricated.

### Native media handoff through the connected SDK
- Public Story Atom and Morpheus endpoints remain separate. Story Atom owns canonical graph state; Morpheus owns schemas, routes, provider execution, receipts, compositors and approval enforcement.
- Authenticated private handoff: `POST /internal/native_media` on Morpheus, with shared service authentication and the verified acting user. `action: catalog` returns an allowlisted native schema catalog; `action: call` dispatches the original allowlisted handler under its original scopes and input validation.
- The Story Atom SDK presents this catalog under `morpheus_<native_tool>`. Native names in workflow doctrine map to this prefix; provider-specific tool names passed as arguments are not renamed. Graph/admin/approval handlers are not part of this proxy.
- Owned project/workspace context is verified before forwarding. Real frozen approval bindings return `next_action.kind: "await_approval"` pointing to `story_atom_approve`; this only displays the real widget. The separate story_atom_approval confirmation operation accepts an exact current person chat/voice response for a previously presented frozen wave.
- Host catalogs may need refresh after new descriptors deploy. Neither instructions nor tool annotations force a native host to continue reasoning.
- Navigator recovery is a visible, user-triggered request to resume the saved project using a supported host follow-up capability. It never auto-sends on graph refresh and never approves paid work.


## Current conversation approval revision

The person approves a frozen saved wave by default, with the existing APPROVE button or by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech or widget proof. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Widget approval remains available; single-job chat confirmation is unsupported—use a properly prepared saved wave where applicable. If the person told you in chat that you may approve on their behalf, you may call action `approve` with delegated_in_chat:true yourself for that frozen wave; nothing about the delegation is stored, and every approval returns the price and items. The person can withdraw this any time in chat; then go back to present and confirm.