---
permalink: luna-portal/repos/morpheus-media/docs/plans/cloud-story-atom-vault
title: cloud-story-atom-vault
type: note
---

# Cloud Story Atom vault — developer handoff

Status: **ready to implement**. Decisions below are locked. Do not reopen them in the same pass.

Owner repo: `morpheus-cloud-mcp`.
Sibling repos: `morpheuswire-cloud-sdk` (inspector + sync), `morpheuswire-local-electron` (read-only pin source).
Do not write Electron files. Do not apply the new migration to the live production Supabase project. Do not deploy to the production Railway services. Steps 0–6 test on PGlite. Step 7 (ChatGPT) needs a dev database and a reachable dev server; see §11 — get the owner's go before creating either. `scripts/sync-core.mjs` runs only after the shared core is committed; it copies core into the SDK, it does not deploy.

ChatGPT is the reasoning engine. It reads the source, talks with the person, and writes the notes. The MCP does not author notes and does not call a model of its own. It stores each accepted note, recalls what a later step depends on, and delivers that context. The check on a write is structural: level, time, and `depends_on`.

```mermaid
flowchart LR
  chatgpt[ChatGPT builds the notes]
  store[Supabase stores them]
  context[MCP recalls and delivers context]
  media[Media tools after the L6 pass]
  context --> chatgpt
  chatgpt --> store
  store --> context
  context --> media
```

---

## Locked decisions

These close the holes in the earlier draft. Implement them as written.

1. **New kinds are stored as `mwcp_story_nodes.type`.** `character_ren` has `type = 'character'`. Old rows stay `cast` / `chr` / `syn`. No rewrite on open. No second table of aliases.
2. **Gates dual-read through `mwcp_atom_class(type)`.** A vault project and a leftover v1.5 project both complete `story` / `set_cut` / references. See the map.
3. **`create_project` sets `graph_skeleton = 'vault-v1'`.** Existing projects stay `'v1.5'`. The story gate is stricter only for `vault-v1` (L1–L6 passes). Old projects keep today’s `syn` + `cast` + `chr` rule.
4. **Public ids are `{kind}_{slug}`.** `character_ren`, `point_0007`, `span_journey`. Electron prefixes appear only in the boundary export, so the chat surface does not use `chr_*` ids. `get_time_window` is an alias of `get_chr_window_graph`.
5. **`depends_on` may point at the same level or an earlier one, except level 6.** Level 6 may depend only on levels 1–5. Two level-6 notes use `relates_to` if they share time.
6. **Wardrobe is the one state that stays a note,** because it is the outfit plate. Age, sublocation, prop mode, body, crowd, condition, speech tag, and choreography are not notes on a vault project. Age, place, mode, and condition become media roles on the parent (`association_meta.plate` + `slug`). Update `mwcp_input_hash` to hash those roles. Do not mint projection nodes at write time.
7. **Root span body is the synopsis.** There is no `synopsis` kind. For `vault-v1`, a root span with a non-empty body satisfies the old `syn` requirement. Electron export mints `syn_*` from that body.
8. **Story stage = the six-level pass.** `complete_stage('story')` on a vault project requires confirmed passes 1–6. Media style still requires `story`. So media starts after L6 is stored, shown, and confirmed — and the eight desktop stage ids do not change. `plan_plate` / `plan_board` / `plan_clip` / `plan_page` also refuse until those six passes exist.
9. **`write_story_node` is an alias of `graph_node`.** Do not delete `graph_node`. `run_graph_batch` accepts a `notes` array for one level confirmation.
10. **One confirmation per level, not per note.** ChatGPT may batch the level’s notes, say what it will write, wait for one yes, then write, then show the graphic. Server instructions say this. The MCP records the pass with `complete_level`.
11. **First vault tools:** `vault_pack`, `vault_at_time`, `vault_search`, `vault_node`, `vault_neighbors`, `vault_path`, `vault_subgraph`, `vault_communities`, `vault_export`. Path / subgraph / communities are budgeted JS walks, not a new graph engine. Communities group by span (and by narrative that depends on that span).
12. **Vault rules are enforced in SQL, not only in JS.** On a `vault-v1` project, `mwcp_node_put` accepts a new row only if its type is a vault kind (§1.2) or a production type (`scene`, `page`, `cut`, `beat`, `evt`, `panel`, `frame`, `media`, `image`, `sound`, `video`, `comic_page`). That covers `graph_node`, `run_graph_batch`, `write_story_node` and `save_graph` alike, so the old shape and old pinned doctrine cannot write `cast_ren` or `age_*` onto a vault project. `src/core/vault/` still validates first, to return friendly errors.
13. **Staleness flows along `depends_on` only.** `mwcp_mark_stale` adds `belongs_to` edges derived from `during`, `participates_in` edges derived from `at`, and `relates_to` to its skip list. Editing the root span (the synopsis) does not mark the points under it stale.
14. **Widen the pin before porting audio or clip edit.** Current pin commit `49b5ca9` is already HEAD of the local Electron checkout. `git pull --ff-only` first; stop if it is not a fast-forward. Then re-pin and `--add` the files listed in §8. The Electron working tree is not written.

---

## 1. Kind map

This is the contract. Put a copy at `docs/contracts/vault-skeleton.md` when the migration lands, and link it from `docs/contracts/README.md`.

### 1.1 How to read a row

| Column | Meaning |
| :--- | :--- |
| **Kind** | What ChatGPT writes. Stored in `type` for new rows. Id is `{kind}_{slug}`. |
| **Level** | Vault level 1–6. Stored in `fields.level` (integer). `graph.js` `WAVE_OF` for new kinds uses this number. |
| **Atom class** | Return value of `mwcp_atom_class(type)`. Gates, derive, input hash, and the SDK band use this, never a raw prefix list. |
| **Old types that classify here** | Leftover v1.5 `type` values that `mwcp_atom_class` maps to the same class. |
| **Electron export** | Boundary file for the untouched local app. Prefix rewrite is export-only. Live cloud cids do not change. |
| **SDK band** | Inspector category. Same six bands as today. |

`mwcp_atom_class` is total. Every type in §1.2 returns that row’s atom class, including the old types (`lane` → `span`, `chr` → `point`, `dlg` and `dlgx` → `dialogue`, `state` → `wardrobe`, and the rest of the old-type column). Unknown types return themselves, so wave-4 media nodes (`scene`, `page`, `cut`, `beat`, `evt`, `panel`, `frame`) and leftovers that are not vault notes (`age`, `subloc`, `mode`, `xtr`, `crd`, `cho`, `speech_tag`, `state_trigger`) keep working on old projects. `syn` returns itself; a v1.5 story gate still checks `type = 'syn'`.

### 1.2 New kinds (the only kinds a vault emit may contain)

| Kind | Level | Atom class | Old types that classify here | Electron export `type` / cid | SDK band | Time | Notes |
| :--- | :---: | :--- | :--- | :--- | :--- | :--- | :--- |
| `span` | 1 | `span` | `lane` | `lane` / `lane_{slug}` | Story | self (it is time) | One root span per story (`fields.root = true`, `fields.clock = 'world'`). Parallel timeline: `relates_to` the span it runs beside; `fields.clock` is `world`, `imagined`, or `remembered`. Points belong to one span. |
| `point` | 1 | `point` | `chr` | `chr` / `chr_{NNNN}` | Story | belongs to one span via `during` | Ordinal slugs `point_0007`. Window order: `point_NNNN` then leftover `chr_NNNN`, then any other point cid. |
| `genre` | 1 | `genre` | — | field on exported `syn` | World | may omit | Untimed allowed. |
| `theme` | 1 | `theme` | `thm` | `thm` / `thm_{slug}` | World | may omit | Untimed allowed. |
| `setting` | 2 | `setting` | `vis` | `vis` / `vis_{slug}` | World | `at` or `during` | World look / place-time, not a location plate. |
| `era` | 2 | `era` | — | field on exported `aes` | World | `at` or `during` | |
| `principles` | 2 | `principles` | `aes` | `aes` / `aes_{slug}` | World | `at` or `during` | Revising an existing principles note requires `approved_by_user: true`. |
| `tone` | 2 | `tone` | — | field on exported `aes` | World | `at` or `during` | |
| `world` | 3 | `world` | `lore` | `lore` / `lore_{slug}` | World | `at` or `during` | |
| `culture` | 3 | `culture` | `cul` | `cul` / `cul_{slug}` | World | `at` or `during` | |
| `existence` | 3 | `existence` | `spc` | `spc` / `spc_{slug}` | World | `at` or `during` | What exists (species, beings). |
| `advancement` | 3 | `advancement` | — | field on exported `lore` | World | `at` or `during` | Tech / magic level. |
| `event` | 3 | `event` | `ke` | `ke` / `ke_{slug}` | Story | `at` or `during` | World event, not a telling beat. |
| `ambience` | 3 | `ambience` | — | field on exported `vis` | World | `at` or `during` | |
| `character` | 4 | `character` | `cast` | `cast` / `cast_{slug}` | Characters | `at` or `during` | Identity. Age is a field. Base plate lives on this node. |
| `location` | 4 | `location` | `loc` | `loc` / `loc_{slug}` | Places | `at` or `during` | Establishing place. Sublocations are fields. |
| `prop` | 4 | `prop` | `prop` | `prop` / `prop_{slug}` | Props | `at` or `during` | Modes are fields. |
| `faction` | 4 | `faction` | `fac` | `fac` / `fac_{slug}` | World | `at` or `during` | |
| `narrative` | 4 | `narrative` | `nar` | `nar` / `nar_{slug}` | Story | `depends_on` a span; `during` that span | Does not sit above time. Two narratives may share one span. A divergent telling gets its own related span. |
| `goal` | 5 | `goal` | — | field on exported `nar` | Story | `depends_on` the narrative | |
| `conflict` | 5 | `conflict` | `cfl` | `cfl` / `cfl_{slug}` | Story | `depends_on` the narrative | |
| `arc` | 5 | `arc` | `arc` | `arc` / `arc_{slug}` | Characters | `depends_on` the narrative | |
| `plot` | 5 | `plot` | — | not a desktop node; export `fields.beats` as telling order into `story/cut.json` only if the person then calls `set_cut` | Story | `depends_on` the narrative | `fields.steps[]`: `{ point, mark? }` where `mark` is `flashback` \| `flashforward` \| `simultaneous` \| `return` \| omitted. Plot order is telling order. Span order is when it happened. A loop cites the same point again. It does not mint a second point. |
| `perspective` | 5 | `perspective` | `vw` | `vw` / `vw_{slug}` | Story | `depends_on` the narrative; `at` the points it covers | Viewer classes live on the **point** (`fields.knowledge`). A perspective note names whose eyes and which class set. |
| `wardrobe` | 5 | `wardrobe` | `state` | `state` / `state_{owner}_{slug}` | Characters | `at` the points where it is true; `depends_on` the character and, when it belongs to a thread, the narrative | Outfit plate. Condition is a field on this note, edited from this plate, never a new text image. |
| `relationship` | 5 | `relationship` | `rel` | `rel` / `rel_{slug}` | Story | `at` the points where it is true; `depends_on` the narrative when it belongs to that thread | |
| `color` | 6 | `color` | — | field on exported `vis` | Story | `at` or `during` | |
| `media_style` | 6 | `media_style` | — | project `mediaStyle` / media style input, not a desktop node | Story | `at` or `during` | Expression. Not a plate. `fields.style_id` must be one of the 11 `MEDIA_STYLE_PREFIX` ids. The project manifest `mediaStyle` stays the one source `composeGenerationPrompt` reads; writing a root-span `media_style` note with a different `style_id` updates the manifest in the same transaction. A `media_style` note on a narrower span or point is prose direction only and never changes the prefix. |
| `sound` | 6 | `sound` | — | not a desktop node | Story | `at` or `during` | |
| `progression` | 6 | `progression` | — | not a desktop node; **do not** export as `beat` or `chr` | Story | `at` or `during` | How expression moves. Not time. |
| `movement` | 6 | `movement` | `mov` | `mov` / `mov_{slug}` | Story | `at` or `during` | |
| `dialogue` | 6 | `dialogue` | `dlg`, `dlgx` | `dlgx` / `dlgx_{slug}` | Dialogue | `at` | May depend on character, relationship, point. May not depend on another level-6 note. |

### 1.3 Folded facts (never their own notes on a vault project)

Do not accept these as `kind` on a `vault-v1` create. Old projects may still hold them as leftover types.

| Fact | Lives on | Field | Plate role (see §6) | Leftover type (read-only) |
| :--- | :--- | :--- | :--- | :--- |
| Age | `character` | `fields.ages[]`: `{ at, age, slug }` | `reference` on the character, `association_meta.plate = 'age'`, `association_meta.slug` | `age` |
| Sublocation / place-within-place | `location` | `fields.places[]`: `{ at, title, slug, parent? }` | `reference` on the location, `plate = 'place'`, `slug` | `subloc` |
| Prop mode | `prop` | `fields.modes[]`: `{ at, title, slug }` | `reference` on the prop, `plate = 'mode'`, `slug` | `mode` |
| Body | `character` | `fields.body` (prose) | none | — |
| Crowd / extras | `point` or `character` | `fields.crowd` / `fields.extras[]` | none | `crd`, `xtr` |
| Condition (wet, muddy, wounded) | `wardrobe` | `fields.conditions[]`: `{ at, label, slug }` | `reference` on the wardrobe, `plate = 'condition'`, `slug` | — |
| Speech tag | `dialogue` | `fields.speech_tag` | none | `speech_tag` |
| Choreography | `movement` | `fields.choreography` | none | `cho` |
| State trigger | `wardrobe` | `fields.trigger` (prose or point id) | none | `state_trigger` |

Frame, board, clip, and comic-page prompts stay on the media steps after level 6. They are not a story emit. Wave-4 production nodes (`scene`, `page`, `cut`, `beat`, `evt`, `panel`, `frame`) remain legal for leftover projects and for cut/board bookkeeping. A vault emit must not create them.

### 1.4 Gate projection (what existing SQL must accept)

Implement `public.mwcp_atom_class(t text)` in the new migration and switch the listed functions to it. Do not keep a second hardcoded prefix list in JS.

| Consumer | Today | After |
| :--- | :--- | :--- |
| `mwcp_stage_unmet` story | exists `type='syn'`, `'cast'`, `'chr'` | **v1.5 projects:** unchanged. **vault-v1:** root span (`atom_class='span'` and `fields.root is true`) with `length(trim(body)) > 0`; at least one `character`; at least one `point`; `mwcp_level_pass` rows 1–6 with `status='confirmed'`; no stale shared node. |
| `mwcp_stage_unmet` references | `cast`/`loc`/`subloc`/`prop` that `participates_in` a `chr` | A node whose atom class is `character`, `location`, or `prop` that `participates_in` a point. Leftover `cast` / `loc` / `prop` count through `mwcp_atom_class`. Leftover `subloc` does not. |
| `set_cut` / `mwcp_cut_set` | moments must be `type='chr'` | moments must be `atom_class = point` (`point_0007` or leftover `chr_0007`). |
| `mwcp_chr_window` / `get_time_window` | `type='chr'`, order `chr_NNNN` | Same read as `set_cut`: `atom_class = point` (`point_0007` or leftover `chr_0007`). `get_time_window` is an alias of `get_chr_window_graph`. Order: `point_NNNN` numeric, then leftover `chr_NNNN` numeric, then any other point cid. Response kind `morpheus.time_window/v1` with `points` (and `chr_events` as a duplicate array so today’s SDK keeps working until it ships). |
| `mwcp_derive` | `chr.participants` → `participates_in`, etc. | Same rules on atom class. Plus vault bindings: each `at[]` point id → `participates_in` from character/location/prop/wardrobe to that point; `during` span → `belongs_to` that span; `depends_on[]` → derived edge `depends_on`; `relates_to[]` → derived edge `relates_to`. All envelope edges are **derived** (`derived = true`, `derived_from` = the note), because `mwcp_derive` deletes and rebuilds a note's derived edges on every write; removing an id from `depends_on` then removes the edge. `mwcp_story_write` only ever inserts authored edges, so envelope edges must not go through `edges[]`. Dialogue `fields.speaker` → `spoken_by`. Keep the old field-key derive (`cast_id`, `loc_id`, …) so leftover rows still link. |
| `mwcp_mark_stale` | walks incoming edges 4 hops, skips `participates_in` / `appears_in` / `spoken_by` | Also skip `belongs_to` and `relates_to` when `derived_from` is a vault note, so time bindings and peer links never carry staleness. Staleness flows along `depends_on` (verdict `possibly_wrong`) and the old `cites` / `depicts` / `delivers` (verdict `stale`). Editing the root span body marks only notes that `depends_on` it. |
| `mwcp_node_put` | any type accepted | When the project's `graph_skeleton = 'vault-v1'`, a **new** row's type must be a §1.2 kind or a production type; anything else raises `KIND_NOT_IN_VAULT`. Existing rows keep their type (`TYPE_IMMUTABLE`). Applies to every write path, including `save_graph`. Add `KIND_NOT_IN_VAULT: 400` to `DOMAIN_CODES` in `src/core/db.js` and a message in `surfaces.js`. |
| `mwcp_input_hash` for boards/clips | one-hop `cast`/`loc`/`subloc`/`prop`/`age`/`state`/`mode` primary `reference` | Reference roles on one-hop `character`, `location`, `prop`, and `wardrobe`, plus leftover `age` / `state` / `mode`. Hash `association_meta.plate` + `slug` (base, age, place, mode, condition), ordered by `(plate, slug, asset_id)`, plus `style_guide`. Do not hash leftover `subloc`. Thumbnails and `audio_track` stay unhashed. |
| `mwcp_wave` / `graph.js` `WAVES` | old prefix lists | Keep old mappings. Add the new kinds at levels 1–6 as in §1.2. Scope rule unchanged: levels 1–6 are shared (`scope` null). Wave-4+ media types still require a medium scope. |
| `get_project_state` | counts `chr` | counts `point` (class) as `chr` as well, so the chip does not go to zero on a vault project. |
| Electron export | n/a | Walk every vault note, emit the desktop `type` and rewritten cid from §1.2, copy body, map `depends_on`/`relates_to` to desktop edges, mint `syn_*` from the root span body, expand folded `ages` / `places` / `modes` into leftover `age` / `subloc` / `mode` nodes **only in the export file**. `point_0007` exports as `chr_0007`. `principles_*` exports as `aes_{slug}`. `world_*` exports as `lore_{slug}`. `tone` is a field on that exported `aes` note, not its own desktop node. |

### 1.5 Inspector projection

`morpheuswire-cloud-sdk/src/ui/data.js` drops `TYPE_LABEL` as the source of truth. Kind, level, and time come from the payload. Do not fill a missing level from `WAVE_OF`.

- `kind` from the payload (`n.kind` or `n.type`)
- `level` from the payload (`n.fields.level`)
- time from the payload (`at`, `during`, and the window’s `points`)
- band from `atomClass` using the table in §1.2

The inspector shows `Level n` for vault notes (the `wave` column holds the level number for new kinds, so it must not be labelled "Wave"). Leftover v1.5 nodes keep `Wave n`.

A fixture `character_ren` at level 4 renders as Character. Leftover `cast_ren` still renders as Character via atom class. Tests that create `cast_ren` stay; add `character_ren` cases beside them. Do not rename existing fixtures in this pass.

Timeline: `get_time_window` / `points`. If the payload still has `chr_events` and no `points`, use `chr_events`. Axis labels are the point title, not `CHR 07`, unless the cid is a leftover `chr_*` (then keep `CHR 07` so old projects look the same).

---

## 2. Note envelope

Every note in every level emit is one object. A level emit is `{ "notes": [ ... ] }` and nothing else.

```json
{
  "id": "character_ren",
  "level": 4,
  "kind": "character",
  "title": "Ren",
  "body": "…",
  "at": ["point_0007"],
  "during": [],
  "depends_on": ["span_journey"],
  "relates_to": ["character_kade"]
}
```

| Field | Rule |
| :--- | :--- |
| `id` | `{kind}_{slug}`, matches `cid`. Create rejects a cid whose prefix is not the kind. Leftover updates keep their old cid. |
| `level`, `kind` | Must match §1.2. A kind not in that level is rejected. |
| `title`, `body` | Required strings. Title syncs to `fields.name` as today. |
| `at` | Point ids. |
| `during` | Span ids. A `point` must have exactly one `during` (its span). A `narrative` must `depends_on` a span and `during` that span. |
| Time | `genre` and `theme` may omit both `at` and `during`. Every other kind without either is stored with `fields.unresolved = true`. A later note cannot `depends_on` an unresolved note. |
| `depends_on` | Ids at the same level or an earlier one. Level 6: earlier levels only. Target must exist in the same batch or already be stored. A write that would close a `depends_on` cycle is rejected (`DEPENDENCY_CYCLE`). |
| `relates_to` | Ids that share a point or an overlapping span and are not a dependency. |

Supabase stores the envelope in `fields` (`level`, `at`, `during`, `depends_on`, `relates_to`, plus kind-specific fields) and keeps `type = kind`, `cid = id`, `body`, versioning as in `docs/contracts/node-identity.md`. `TYPE_IMMUTABLE` still applies: `character_ren` cannot become `cast_ren`.

Retrieval uses `kind` (`type`), `level`, `at`, `during`, and `depends_on`. `vault_pack` delivers the matching notes.

Viewer knowledge sits on the point. A perspective note names whose eyes and which class set. It does not store the ledger.

```json
"fields": {
  "knowledge": {
    "audience": { "fact_id": ["Background"] },
    "character_ren": { "fact_id": ["Unknowing"] }
  }
}
```

Classes: `Background`, `Unknowing`, `Knowing`, `Subjective`. A fact may have more than one. Audience knowledge is read along the plot’s telling order. Character knowledge is read on the world span. The host may read the whole vault. A pack for expression includes only what that viewer knows at the telling step being shown.

Dissection:

- From a point: every note `at` that point, then walk `depends_on` toward earlier levels.
- From a span: its points, narratives that depend on it, then goals, conflicts, arcs, plots, perspectives that depend on those narratives. Notes on a related span are the events happening at the same time on another timeline.

The vault grows by adding notes. It does not grow by adding node types.

---

## 3. One prompt and one emit per level

Add six files in the cloud repo, not inside the Electron pin:

`prompts/levels/1.md` … `prompts/levels/6.md`

Each file is one prompt: what this level recognizes (condensed from the old role notes where they still apply) and the emit contract for the kinds in §1.2. The host does not read the thirty-odd agent `2_emit.md` files. `get_stage_doctrine` for `story` should prefer these six files (add their prefix to the story stage in `src/core/tools/doctrine.js`) and keep the pinned Story Atom tree as reference-only.

`vault_pack` for an open level returns:

- that level’s prompt file
- the allowed kinds
- stored notes this step may depend on (same level and earlier, time-bound, not unresolved)
- the current graphic payload the chat surface already draws

ChatGPT is the co-director. It walks the open level in conversation, offers design choices as options, names the tool it will call, and names what it will not do yet. A write waits for confirmation. After the notes land it shows the graph (workspace + inline graphic) and asks whether that picture is right. Then `complete_level`.

The harness rule lives in `instructions()` in `src/core/app.js`, not in tool descriptions. Descriptions stay descriptive so ChatGPT does not flag them.

After all six passes are confirmed, later turns may write any level. The MCP still refuses a write that depends on a later level, that omits time (except genre and theme), that revises principles without approval, or that plans media before the L6 pass is confirmed and the current graph has been returned.

---

## 4. Level passes and production order

New table `mwcp_level_pass`:

| Column | Type |
| :--- | :--- |
| `project_id` | uuid |
| `level` | smallint 1–6 |
| `status` | `open` \| `confirmed` |
| `version` | int |
| `confirmed_at` | timestamptz |
| `graph_revision` | int (project revision at confirm) |

Unique `(project_id, level)`. `complete_level` requires `approved_by_user: true` and at least one stored note of that level that is not unresolved (level 1: root span + at least one point; genre/theme alone are not enough).

Eight production stages stay as they are in `src/core/tools/doctrine.js` and `docs/contracts/stage-envelope.md`:

brief → **story (L1–L6 on vault-v1)** → media style → references → cut → frames → video → assembly

`REQUIRES` does not change. Media style already requires story, so it cannot complete before L6 on a vault project. That is the cloud equivalent of the desktop “finish the graph, then media style” order. The earlier claim that desktop references need “synopsis + character + moment” was wrong; desktop references are media-style-gated. Do not repeat that claim.

`plan_plate`, `plan_board`, `plan_clip`, and `plan_page` check the six confirmed passes before they compile a provider request. A request made earlier returns the missing levels and does not prepare a job.

`PROVIDER_DISPATCH_ENABLED` stays off. No paid provider call in tests. Six-cell boards, approval, and provider dispatch stay as they are in `doctrine.js` and `docs/contracts/cloud-execution.md`.

---

## 5. Vault tools

Wire in `src/core/tools/index.js` for both autonomous and batched hosts. Add `vault_pack`, `get_time_window`, `complete_level`, and `write_story_node` to the `BATCHED` set. Descriptions stay descriptive. The behaviour rule stays in server instructions: read `vault_pack` before writing a level.

| Tool | Role |
| :--- | :--- |
| `write_story_node` | Alias of `graph_node`. One note. |
| `graph_node` | The handler both names call (`mwcp_story_write` → `mwcp_node_put`). Accepts the vault envelope or today’s `{ cid, type, fields, body }`. |
| `run_graph_batch` | Accepts `notes[]` for one level. One transaction, one confirmation. |
| `complete_level` | Marks a level pass confirmed. One confirmation per level, not per note. |
| `get_time_window` | Alias of `get_chr_window_graph`. Points in order with the notes at those points. Dual-read `atom_class = point` (`point_0007` or leftover `chr_0007`). |
| `get_chr_window_graph` | The handler `get_time_window` aliases. |
| `vault_search` | Budgeted ilike on cid, title, body. Filter `kind`, `level`, `at`, `during`. |
| `vault_node` | One note + edges + associations. Can call through `get_story_node`. |
| `vault_neighbors` | One hop, `depends_on` / `relates_to` / derived. |
| `vault_path` | BFS, max depth 8, token budget default 2000. |
| `vault_subgraph` | Seed ids + one hop, budgeted. |
| `vault_communities` | Partition by span, then by narrative that depends on that span. |
| `vault_at_time` | A point or span, optional entity id. Point dissection as in §2. |
| `vault_pack` | One level step: prompt, allowed kinds, dependable notes, viewer filter when `viewer` is set. |
| `vault_export` | Obsidian vault: one Markdown note per node, frontmatter `level`, `kind`, `at`, `during`; wikilinks only for `depends_on` and `relates_to`; a time index of spans and points. Optional `format: 'electron'` writes the desktop file shape from §1.4. |

Edge provenance labels on read-only vault tools stay `EXTRACTED`, `INFERRED`, `AMBIGUOUS` (from the Electron pack). Each read is logged on the project (reuse the query log shape in `reference/electron/skills/story_atom/engine/storyatom/context/query.py`: operation, budget, hit count).

Port operations from `query.py` and the pack shape from `pack.py` onto the cloud tables. Do not import Python.

---

## 6. Generation parameters

Leave six-cell boards, approval, and provider dispatch as they are. The chat agent’s media order starts only after the L6 pass:

1. Style grid, then ingredients. The STYLE REFERENCE is the style every later image carries, so it is rendered first, still only after L6. Ingredients are the reference plates. A base image is text-only. Ages, wardrobe, prop conditions, and places-within-places are edits of that base.
2. Director boards, from those ingredients, one board per stretch of the cut.
3. Last render follows the medium: clips for film/short/trailer, comic pages for a comic. Same boards and ingredients.

`plan_plate`, `plan_board`, `plan_clip`, and `plan_page` compile a provider request. They do not dispatch. They feed `prepare_provider_job`. Do not invent model ids, aspect ratios, qualities, preset text, or ingredient order. Port from the pinned Electron program.

Prompt shape stays three lines, joined by the existing `composeGenerationPrompt` in `src/core/execution/media-style.js`: media-style sentence, role preset, authored details. Detail keys stay the ones in `reference/electron/pipeline/media/reference_prompts.py`. Director notes append last. Labels are stamped after the render. The model is never asked to draw them.

### 6.1 Locked routes

Taken from `reference_plates.py`, `media_style.py`, `higgsfield_routes.py`, and the skill files. Director board is Flare + 4k + 16:9. There is no `--quality high` on that job.

| Job | Model | Fallback | Size / aspect | Notes |
| :--- | :--- | :--- | :--- | :--- |
| Media style samples | `text2image_soul_v2` | `z_image` | 2k, 16:9 | Text only. Six scenes, then the stamped STYLE REFERENCE grid. |
| Person base | `text2image_soul_v2` | `z_image` | 2k, 3:4 | Text only. Lead: full body, safe undergarments, neutral pose, grey gradient. Identity. Wardrobe is not on it. Role `reference`, `plate=base` on the character. |
| Person age | `gpt_image_2_5` variant `flare` quality `medium` | `nano_banana_2_1` | 3:4 | Edit of the base. Age-change preset. Role `reference`, `plate=age`, `slug` from `fields.ages[]`. |
| Wardrobe state | same GPT edit | Nano Banana 2.1 | 3:4 | Edit of the **age plate if that age is set, else the base**. Outfit-change preset plus flattened garments and carried props. Role `reference`, `plate=base` on the **wardrobe** note. |
| Condition | same GPT edit | Nano Banana 2.1 | 3:4 | Edit of the wardrobe plate it cites. Not a new text image. Role `reference`, `plate=condition` on the wardrobe. |
| Prop base | `z_image` 1:1 | Soul 2, 1:1, 2k | 1:1 | Text only. `plate=base` on the prop. |
| Prop mode | GPT 2.5 Flare medium | Nano Banana 2.1 | 1:1 | Edit of the prop base. `plate=mode`. |
| Place base | Soul 2, 16:9, 2k | Z Image | 16:9 | Empty establishing view. `plate=base` on the location. |
| Sublocation | GPT 2.5 Flare medium | Nano Banana 2.1 | 16:9 | Edit of the place plate so the landmark stays. `plate=place`. |
| Place tour | GPT 2.5 edit of the place plate | — | 21:9 | Six authored 60° views on a 2×3 sheet, then cut into named views. |
| Director board | `gpt_image_2_5` Flare, `resolution: 4k`, `aspect_ratio: 16:9` | `nano_banana_2_1` | 4k 16:9 | Preset is `director_board_preset.md` verbatim. |
| Clip | `seedance_2_5`, `omni_reference`, 480p, standard bitrate, native audio on | — | 480p | Rendered board is image 1. Ingredient sheets follow. STYLE REFERENCE last, style only. |
| Clip edit | `seedance_2_5` `video_edit` (`bytedance/seedance-2.5/video-edit`) | Kling video edit | 480p | See §7. |
| Comic page | same board ingredients; page template from `R_templates/comic_page.md` | — | — | |

Ingredient rule: the first image of a person, place, or prop is text-only. Every later image of that same thing takes the base asset as an input. A board sends at most four images: cast sheet, prop sheet, location sheet, and the STYLE REFERENCE. Each person goes on the sheet in the state that moment calls for. A missing base, a missing style reference, or an over-budget ingredient set stops the job before anything is priced.

The host does not choose a different model or size for a state plate. `plan_plate` expands `fields.ages`, wardrobe notes, `fields.modes`, `fields.places`, and wardrobe `fields.conditions` into the plate ids above. A state plate with no base is refused before dispatch.

---

## 7. Clip edits and audio

A clip that is mostly right is not regenerated. Port `reference/electron/pipeline/media/clip_edit.py` and the `clip_edit` approval in `skills/AGENT.md`. The host names the window and the change. The service computes the crop, the prompt, the model route, and the splice. It does not widen the window.

- Locate the window (`start_sec`, `end_sec`). A missing line from dialogue review uses that line’s window.
- Crop only `[start − 0.5s, end + 0.5s]` (`EDIT_HANDLE_SEC`). The cut is H.264/AAC. The rest of the clip stays untouched.
- Edit prompt, frame-relative inside that crop: `From {fix_start}s to {fix_end}s in this {duration}s video segment: {instruction}.` Names replacement plates as identity and the STYLE REFERENCE as style only. Keep camera, place, light, and motion outside the edited subject.
- Dispatch the cropped clip as the video reference, plus replacement plates, through Seedance 2.5 `video_edit` at 480p, standard bitrate, native audio on. Kling video edit is the fallback. STYLE REFERENCE last.
- Splice on the same frame boundaries. Master track A1 and dialogue outside the window are not regenerated.
- A request that covers the whole clip is refused toward a video redo. `clip_edit` is only for a scoped window.

Audio, desktop set, stored as project documents / media roles (not Electron `production_state.json` paths):

| Tool | Behaviour |
| :--- | :--- |
| `set_master_audio` | Registers a song as track A1 (`role=audio_track`, `association_meta.track='A1'`). Slices bar-aligned blocks, at most 30 seconds a board. |
| `set_clip_audio` | Mute list. Empty list unmutes all. On-screen speech is written into the clip so Seedance lip-syncs it. Off-screen narration and instrumentals are marked so mouths stay closed. |
| `plan_voiceover` | ElevenLabs v4 (`elevenlabs_v4`), Turbo if that fails, track VO, from an approved script. |
| stitch | Existing assembly path: current clips in order with A1 and VO under them. Muted clips play silent. |

A drifted director-board cell still uses desktop `board_tune` before the board is promoted. Swapping a face or prop still goes through `swap_reference_plate` first, then the new plate is the clip edit’s reference. These are tools on an existing render. They do not add a story level.

---

## 8. Pin and files to add

Local checkout: `D:\Developer Portal\Morpheuswire\morpheuswire-local-electron` (not `House-Epoch/…` as a folder name). The pin is already `49b5ca9d144d03674e7d73a6c379886c85d8e656`. Before porting audio, widen that pin with `pipeline/media/audio_tracks.py`, `pipeline/media/clip_audio.py`, and the Higgsfield adapter `pipeline/media/higgsfield_cli_adapter.py`. The adapter imports `pipeline/media/higgsfield_ratios.py`, so that path is on the `--add` list as well.

```
git -C <electron-repo> pull --ff-only
# stop if this fails
node scripts/pin-reference.mjs <electron-repo> --add pipeline/media/audio_tracks.py --add pipeline/media/clip_audio.py --add pipeline/media/higgsfield_cli_adapter.py --add pipeline/media/higgsfield_ratios.py
```

Already done, uncommitted, on branch `feat/six-level-story-vault`: `scripts/pin-reference.mjs` and 29 more pinned files (352 total; the 323 originals are byte-identical). They are `storyatom/context/*`, `canon.py`, `policy.py`, `graph/derive.py`, `media_style.py`, `local_runner.py`, `llm/director_chat.py`, `directing/{director_boards,director_runtime,story_context,cut}.py`, `ensemble/edit_presets.py`, and `media/{higgsfield_routes,reference_prompts,reference_plates,cover_art,clip_edit,voiceover}.py`. `tests/reference-git.test.js` now reads the count from the manifest. Step 0 only adds the four files above.

Add any further imports those files need; if `git cat-file` says a path is missing at the commit, stop and list it. `scripts/pin-reference.mjs` reads `git cat-file` and rewrites `reference/` only.

`src/core/execution/media-style.js` `EXECUTION_SOURCE` stays pinned to the same commit.

---

## 9. SDK and sync

After the shared core is committed in the MCP repo:

```
node scripts/sync-core.mjs ../morpheuswire-cloud-sdk
```

The UI change stays in the SDK repo: `src/ui/data.js`, `src/ui/layout.js`, project inspector. `SYNC.json` currently records backports on `app.js`, `surfaces.js`, `tools/reasoning.js`, `tools/index.js` against MCP `86fc2b0`. After a full sync, run the SDK tests. If a documented backport is still required, keep it and update `SYNC.json`. Do not silently drop chat-coherence backports.

Server instructions in `src/core/app.js` must name `write_story_node` / `vault_pack` / `complete_level` / `get_time_window` and say that media tools wait for the L6 pass.

---

## 10. Implementation order

Do these in this order. Each step is unblocked by the one above it.

### Step 0 — Pin

`git pull --ff-only` on the Electron checkout. Stop if not a fast-forward. Re-pin with the `--add` list in §8. No Electron writes.

### Step 1 — Contracts

Copy §1 into `docs/contracts/vault-skeleton.md`. Link it from `docs/contracts/README.md`. Patch:

- `node-identity.md` — vault kinds, envelope fields, `depends_on` / `relates_to`, `graph_skeleton`
- `stage-envelope.md` — vault-v1 story gate = six level passes
- `chr-window.md` — `get_time_window` / `morpheus.time_window/v1`, dual-read points
- `media-associations.md` — `association_meta.plate` / `slug`
- `llm-digest.md` — kind/level/time on the digest

Create the migration with the repo’s existing timestamp style (do not invent a Supabase CLI name that fights `20261016…`):

`migrations/20261016040000_mwcp_v07_vault_skeleton.sql`

Contents: `mwcp_atom_class`, `mwcp_projects.graph_skeleton` default `'v1.5'`, `create_project` path sets `'vault-v1'` for new rows, `mwcp_level_pass`, `mwcp_wave` entries for new kinds, derive/input_hash/stage_unmet/chr_window/cut_set/project_state updates from §1.4. Apply only in PGlite tests.

### Step 2 — Envelope and prompts

- `src/core/graph.js` — new kinds in `WAVES` / categories; `atomClass()` exported
- `src/core/vault/` — validate envelope, time, depends_on, principles approval, unresolved
- `prompts/levels/1.md`–`6.md`
- `src/core/tools/doctrine.js` — story stage prefixes include `prompts/levels/`
- `write_story_node` as an alias of `graph_node`; `get_time_window` as an alias of `get_chr_window_graph`; `run_graph_batch`; `complete_level`
- `instructions()` in `app.js`

### Step 3 — Vault tools

New module `src/core/tools/vault.js` + schemas. Register in `index.js`. Log reads.

### Step 4 — Planner

New module `src/core/execution/plates.js` (and board/clip/page) ported from the pin. `plan_*` tools compile into `prepare_provider_job` arguments. L6-pass gate. No provider calls in tests.

### Step 5 — Clip edit and audio

`plan_clip_edit`, `set_master_audio`, `set_clip_audio`, `plan_voiceover`. Crop, prompt, route, splice tests. Whole-clip refuse.

### Step 6 — SDK

Inspector from payload. Time window. Fixtures for `character_ren`. Then `sync-core` after the MCP commit.

### Step 7 — Prove it

PGlite, then a dev stack, then ChatGPT. See §11.

---

## 11. Tests

PGlite (`tests/stack.js`, `tests/helpers.js`). Add `tests/vault.test.js` and `tests/plates.test.js` (names may match repo style). Cover:

**Rules**

- A note that depends on a later level is rejected
- Level-6 depending on level-6 is rejected
- Genre and theme may omit time
- Every other kind without a time binding is unresolved; a later note cannot depend on it
- Principles need `approved_by_user` to change
- A vault create is rejected for age, sublocation, prop mode, body, crowd, condition, speech tag, and choreography. Wardrobe is accepted; it is the outfit plate.
- On a `vault-v1` project, `graph_node` with the old shape `{ cid: 'cast_ren', type: 'cast' }` and a `save_graph` holding a `cast` node are both rejected with `KIND_NOT_IN_VAULT` (enforced in `mwcp_node_put`, not only in JS)
- A `depends_on` cycle is rejected
- Removing an id from a note's `depends_on` removes that edge on the next write

**Staleness**

- Editing the root span body does not mark its points stale; a note that `depends_on` the span is marked `possibly_wrong`
- After a root-span edit, the vault story gate still passes once the dependent notes are rewritten

**Projection**

- `character_ren` satisfies the vault story character requirement; leftover `cast_ren` still satisfies a v1.5 project
- Root span body satisfies synopsis on vault-v1; a v1.5 project still needs `type='syn'`
- `set_cut` accepts `point_0007`
- `get_time_window` orders `point_0001` before `point_0010`, then leftover `chr_NNNN`
- Point dissection returns that point plus the upward `depends_on` chain
- `mwcp_input_hash` changes when a wardrobe reference changes
- Electron export of `character_ren` is `type=cast`, cid `cast_ren`. `principles_*` exports as `aes_{slug}`. `world_*` exports as `lore_{slug}`. `tone` is a field on the exported `aes` note, not its own desktop node.
- SDK reads kind, level, and time from the payload. Leftover `cast_ren` still renders via atom class. A `character` fixture at level 4 does not use a private type list.

**Packs**

- `vault_pack` viewer filter
- Obsidian note wikilinks are only `depends_on` and `relates_to`

**Generation parity**

Compile a fixture through the ported planner and assert model, fallback, aspect, quality, preset lead, detail lines, base asset, and ingredient order for: person base, age, wardrobe state, condition over that wardrobe, prop and its mode, place, sublocation, tour, media style sample, director board, clip, comic page. A state plate with no base is refused. A plate/board/clip/page planned before L6 is complete is refused with the missing expression notes, and no provider job is prepared.

**Clip edit and audio**

0.5s handles, frame-relative prompt, `video_edit` at 480p, cropped clip as the video reference, splice leaves the rest of the master in place, whole-clip refused toward a video redo. A1 registration, mute list, voiceover route `elevenlabs_v4` with Turbo fallback.

**ChatGPT validation** (after those tests pass)

ChatGPT can only reach a public HTTPS MCP backed by a real database, never PGlite. So this step needs, with the owner's explicit go for each:

1. **Dev database.** A Supabase branch or a separate dev project with migrations v01–v07 applied. Never the production project.
2. **Reachable dev server.** Either a Railway dev environment of `morpheus-cloud-sdk` (the ChatGPT-facing service), or the local server behind a tunnel, pointed at the dev database. Logs go to `01-Central-Docs\<project-label>\logs\<stamp>_<process>.log`.
3. **Connector.** Adding the dev URL as a ChatGPT connector changes the owner's ChatGPT settings, so it needs their OK at that moment.

Browser: drive ChatGPT through the browser tools available in the session — in the Claude desktop app, its built-in browser or Claude in Chrome; in Cursor, Cursor's browser. Computer use cannot click or type in Opera (browsers are read-only there). If ChatGPT is not signed in, stop and ask for one sign-in.

Verified means: each ChatGPT action is matched to dev-database rows (`mwcp_story_nodes`, `mwcp_level_pass`, stage state) and server log lines by project id. Write `<stamp>_verify-summary.md` under the project logs.

Walk one short story L1 through L6 (one confirmation per level, graphic after each), then one later organic edit, and check that `get_project_state` still offers the same next production stage the desktop app would (media style after story).

---

## 12. Out of scope

- Applying the migration to the production Supabase project
- Deploying the production MCP or SDK services (a dev environment for §11 is in scope, with the owner's go)
- Proving that the Electron export opens in the desktop app (no import path exists; the export is checked by shape only)
- Rewriting existing project rows
- Running the Story Atom wave engine
- Adding Graphify-scale community detection beyond span/narrative groups
- Changing Electron
- Inventing model ids or plate order
- Per-note confirmation
- Serving the old per-agent `2_emit.md` files as the vault contract