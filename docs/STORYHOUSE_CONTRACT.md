---
permalink: luna-portal/repos/morpheus-media/docs/storyhouse-contract
title: STORYHOUSE_CONTRACT
type: note
---

# STORYHOUSE SHARED CONTRACT — v0.2
Generated from the FigJam **Story House → "Story Atom + Morpheus Master Plan" → SHARED CONTRACT** section, the source of truth. If this file and the board disagree, the board wins. Identical copy in `morpheus-cloud-mcp/docs/`.

## 1. Glossary (never rename one side alone)
- **project**: container; one core, many workspaces.
- **core**: graph + all references + all media; the only place truth lives.
- **workspace**: ordered time point IDs + output type + media style + style ref + media pointers; scopes generate, cost, stale.
- **time point** (`chr_NNNN`): one moment = one frame = 8 s. Roots of the DAG.
- **board**: 6 consecutive time points. User says "storyboard"; code says `director-boards`.
- **identity**: base look of a cast member; age variant = new identity.
- **state**: differences only, pinned to time point IDs.
- **cast · location · sublocation · prop · wardrobe · faction**: entity kinds; field `appearance` (never `details`).
- **wardrobe**: own node kind; emitted in extract, linked to cast (`worn_by`) in cleanup. One outfit can be worn by many (uniforms).
- **faction**: group sharing a workplace, uniform, allegiance or family.
- **reference / reference sheet** (16:9, cap 9).
- **media style** (L6, per workspace; core default) · **genre**.
- **required media**: a slot the workspace needs and lacks.
- **stale**: base changed, must rebuild · **rebase**: `rebase=true`, new base.
- **flag**: `open | resolved | dismissed` (NO = dismissed).
- **approval**: the person (APPROVE button, or present then confirm in chat/voice through story_atom_approval), or the agent's own approve when the person delegated it in chat; regenerate button gates remain.
- **born_from[]**: a node's specific parents per the LEVEL DAG.

## 2. Ownership
- **Story Atom**: graph · core · workspaces · node forms · validator · flags + bucket · stale/rebase logic · flag form · rebase form · download widget · project navigator.
- **Morpheus Wire**: route table · providers (Higgsfield, Runway) · jobs · compositors (shot layout sheet, reference sheets, director board, style transfer) · assembly (stitch + render) · approve widget · frame review widget · editor execution.

## 3. Handoffs (verified against code 2026-10-18)
| Dir | Call | Payload | Status |
|---|---|---|---|
| SA→MW | `required_media(workspace_id)` | `[{node, slot, kind}]` | CHANGE from `estimate_wave` / `request_wave_approval` / `read_wave` |
| SA→MW | `stale_set(workspace_id)` | `[{node, media_id, reason}]` | MISSING |
| MW→SA | `link_media` | `{node, media_id, role, workspace_id, time_point, rebase}` | EXISTS as `link_node_media` / `run_link_media`; add fields |
| MW→SA | `raise_flag` | `{project_id, source:"system", kind, node, message}` | MISSING |
| SA→MW | `rebase_choices` | `{"rebase":[{node, choice: rebase\|edit_only\|keep_old}]}` | MISSING |
| MW→SA | `frame_flag` | `{time_point, value: regenerate\|edit\|keep}` | MISSING |
| agent→SA | node writes | forms via `story_atom_start → story_atom_submit → story_atom_next`; living stage `story_atom_change` | EXISTS (form-based); extend to all kinds |
- DELETE in MW: `graph_node, save_graph, run_graph_batch, read_graph, query_graph, get_chr_window_graph, vault_*, list_documents, read_document, write_document` (MW reads via `story_atom_*`).
- `compose_ingredient_sheet / prepare_board_ingredients` become sheet-stitch code. KEEP `set_master_audio / set_clip_audio`.
- **Service auth:** none exists; BUILD a shared service token (Railway env), with user scope passed through.

## 4. Rules
1. Truth only in core; workspaces never edit core truth.
2. Every frame/clip links to its original time point (snap-back).
3. Every failure raises a flag.
4. Nothing paid without the person's approval: APPROVE button, contextual saved-wave chat/voice confirmation, or the agent's own approve when the person delegated it in chat (regenerate/editor widget gates remain).
5. Budget ceiling = hard stop + flag (from route-table estimates).
6. Contract change = version bump + both repo copies.
7. **Node writes are forms**: schema forms generated from this contract; flat fields, enums for kinds, one glossary line per field, one node per entry, batched; code validates and rejects mismatches; an empty optional field raises a flag, never a failed write; prompts say what to capture, not how to format.
8. Editor stitches and renders only; no full editing or motion graphics; materials downloadable anytime.
9. **Level DAG**: every level kind has a form with `born_from[]` + time point links; roots = time points.
10. Validator rejects any `born_from` edge the DAG doesn't allow, any cycle, any missing time point link; rejection = flag.
11. Stale follows `born_from` edges only, upward from the changed node.
12. **No credit tracking.** Providers track their own spend; we only show route-table estimates at APPROVE and in the savings banner.
13. **Concurrency**: first write to the core wins (node version); the loser is rejected + flagged. A running generation finishes on its old base, then goes stale and is offered for rebuild.
14. **Usurper**: a newer request for the same item becomes current; earlier results shift down into version history as they finish, in request order. No cancel, no flag.

## 5. Forms
- CAST: `id cast_NNNN · name · appearance · marks[] · identity_of` (billing counted by code)
- WARDROBE: `id ward_NNNN · name · appearance · worn_by[cast] · time_points[]`
- STATE: `id · of_node · differences · time_points[] · confidence`
- LOCATION: `id loc_NNNN · name · interior|exterior · appearance · contents[] · parent`
- PROP: `id prop_NNNN · name · appearance · owner`
- TIME POINT: `id chr_NNNN · order · location · cast[] · props[] · action · dialogue[] · time_of_day · source_span`
- FACTION: `id fac_NNNN · name · members[cast] · basis(workplace|uniform|allegiance|family|other)`
- RELATIONSHIP: `id · from · to · type · time_points[]`
- LEVEL (each of the level kinds): `id · kind · name · description · born_from[] · time_points[] · confidence`
- WORKSPACE: `id ws_NNNN · name · output(film|trailer|social|comic|music_video) · time_points[] · media_style · style_ref`
- FLAG: `id · kind · node · message · status`

## 6. Level DAG (child ← parents)
L1 Time, Space, Genre, Theme ← time points
L2 Setting ← Space, Time · Era ← Time · Principles ← Genre, Theme · Tone ← Genre, Theme · Story Time ← Time
L3 World ← Setting, Era, Principles · Culture ← World · Existence ← World, Principles · Advancements ← Era, World · Events ← Story Time, World
L4 Characters ← Culture, Events · Locations ← Setting, World · Props ← Advancements, Culture · Factions ← Culture, World · Narratives ← Story Time, Events · Information ← Events
L5 Goals ← Characters · Conflicts ← Characters, Factions · Arcs ← Characters, Narratives · Plot ← Narratives, Events · Perspective ← Characters, Narratives · Narrator ← Characters, Narratives · Relationships ← Characters, Factions · Motifs ← Theme, Narratives · Character Interior ← Characters, Information
L6 Color ← Genre, Tone · Media Style ← Genre · Sound ← Tone, Locations · Ambience ← Locations, Tone · Wardrobe ← Characters, Culture, Factions · Camera ← Perspective · Movement ← Characters, Locations · Dialogue ← Characters, Relationships · Narrative Voice ← Narrator, Tone · Progression ← Plot, Arcs, Conflicts, Relationships, Perspective

## 7. Migration
Snapshot → `details`→`appearance` → wardrobe kind → wardrobe nodes + `worn_by` → one default workspace per project (all time points, story order) → link existing media to time point + default workspace → remove MW vault after copy → run validator (mismatch = flag, never silent fix) → repo renames (reference-plates → generate references, media style, media_style_sample).

## 8. Acceptance test (Julie, end to end)
1 source → extract → cleanup → L5 pass → living stage via forms, 0 validator rejects · 2 open a trailer workspace, style trial · 3 APPROVE → references + sheet stitch · 4 storyboard one-shot → frame review → one regenerate · 5 clip → link_media with snap-back · 6 editor hair change → rebase form → all stale rebuilt · 7 savings banner + download · 8 forced provider failure → flag. PASS = graph and flags consistent at every step.


## Current conversation approval revision

The person approves a frozen saved wave by default, with the existing APPROVE button or by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech or widget proof. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Widget approval remains available; single-job chat confirmation is unsupported—use a properly prepared saved wave where applicable. If the person told you in chat that you may approve on their behalf, you may call action `approve` with delegated_in_chat:true yourself for that frozen wave; nothing about the delegation is stored, and every approval returns the price and items. The person can withdraw this any time in chat; then go back to present and confirm.