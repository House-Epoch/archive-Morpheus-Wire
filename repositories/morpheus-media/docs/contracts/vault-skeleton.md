---
permalink: luna-portal/repos/morpheus-media/docs/contracts/vault-skeleton
title: vault-skeleton
type: note
---

# Vault skeleton

Status: **v0.7**. Kind map for `graph_skeleton = vault-v1`. Leftover projects stay `v1.5`.

`create_project` sets `graph_skeleton = vault-v1`. Existing rows stay `v1.5`. New kinds are stored in `mwcp_story_nodes.type` (`character_ren` has `type = character`). Old rows stay `cast` / `chr` / `syn`. Gates dual-read through `mwcp_atom_class(type)`. Electron prefixes appear only in the boundary export.

Public ids are `{kind}_{slug}`. `depends_on` may be the same level or earlier; level 6 is downward only. `write_story_node` aliases `graph_node`. `get_time_window` aliases `get_chr_window_graph`. One confirmation per level (`complete_level`), not per note.

There is no synopsis kind. The root span body is the synopsis. A vault story is complete with that body, a character, a point, and confirmed passes 1–6. A v1.5 story still needs `syn` + `cast` + `chr`.

Wardrobe stays a note (the outfit plate). Age, sublocation, prop mode, body, crowd, condition, speech tag and choreography are not notes on a vault project. Age, place, mode and condition are media roles on the parent (`association_meta.plate` + `slug`). The input hash covers character, location, prop, wardrobe, and leftover age/state/mode reference roles.

`set_cut` and the time window read `atom_class = point`. References are a character, location or prop that `participates_in` a point.

## Level 1 Time chronology semantics

Time supersedes the archived `chr_` chronology lens at the six-level interface. The Level-1 point remains the canonical happening; `fields.chronology` distinguishes `story_order`, `source_order`, optional `delivery_order`, and source `evidence` coordinates. Unlike story-time events, audience reveal order is adaptation-dependent and can be absent. Source coordinates distinguish occurrence `extent` from supporting `evidence`. Missing locators remain explicitly unresolved. Identity and participation relations must be authored or indexed from declared references, never inferred from prose. This metadata contract is instruction-level until storage round-trip, reverse-edge derivation and coverage audits are verified with tests; do not represent it as an already-enforced SQL invariant.

## Atom class

`mwcp_atom_class` is total. Unknown types return themselves. `syn` returns itself. Old types map with their kind: `lane` → `span`, `chr` → `point`, `cast` → `character`, `loc` → `location`, `state` → `wardrobe`, `dlg` and `dlgx` → `dialogue`, and the rest of the old-type column in the plan.

## Kinds

| Kind | Level | Atom class | Electron export |
| :--- | :---: | :--- | :--- |
| `span` | 1 | span | `lane` / `lane_{slug}` |
| `point` | 1 | point | `chr` / `chr_{NNNN}` |
| `genre` | 1 | genre | field on exported `syn` |
| `theme` | 1 | theme | `thm` |
| `setting` | 2 | setting | `vis` |
| `era` | 2 | era | field on exported `aes` |
| `principles` | 2 | principles | `aes` |
| `tone` | 2 | tone | field on exported `aes`, not its own node |
| `world` | 3 | world | `lore` |
| `culture` | 3 | culture | `cul` |
| `existence` | 3 | existence | `spc` |
| `advancement` | 3 | advancement | field on exported `lore` |
| `event` | 3 | event | `ke` |
| `ambience` | 3 | ambience | field on exported `vis` |
| `character` | 4 | character | `cast` |
| `location` | 4 | location | `loc` |
| `prop` | 4 | prop | `prop` |
| `faction` | 4 | faction | `fac` |
| `narrative` | 4 | narrative | `nar` |
| `goal` | 5 | goal | field on exported `nar` |
| `conflict` | 5 | conflict | `cfl` |
| `arc` | 5 | arc | `arc` |
| `plot` | 5 | plot | not a desktop node |
| `perspective` | 5 | perspective | `vw` |
| `wardrobe` | 5 | wardrobe | `state` |
| `relationship` | 5 | relationship | `rel` |
| `color` | 6 | color | field on exported `vis` |
| `media_style` | 6 | media_style | project `mediaStyle` when it is the root span; otherwise prose |
| `sound` | 6 | sound | not a desktop node |
| `progression` | 6 | progression | not a desktop node |
| `movement` | 6 | movement | `mov` |
| `dialogue` | 6 | dialogue | `dlgx` |

Level passes live in `mwcp_level_pass`. Media still uses the eight desktop stages and starts after the vault story gate (media style already requires story). `plan_*` compiles into `prepare_provider_job`. `PROVIDER_DISPATCH_ENABLED` stays off until a person turns it on.

## Deterministic story spine contract (approved)

The six levels are an extraction and contextual organization scheme, **not** six compulsory layers of dependency. The minimal deterministic spine is Time points, Cast identities, Dialogue records and Movement records.

1. **Time owns when.** Each happening has a stable point id, its actual story-time order, and source evidence where available. Source order and delivery/reveal order are distinct coordinates. No camera cut creates a new canonical happening by itself.
2. **Cast owns who.** A character has one stable identity with time-scoped age stages; an age variant, wardrobe or media reference never mints another person.
3. **Dialogue owns speech.** Each individually addressable dialogue record has exact source words or an explicit reported-speech designation, one `speaker` cast id and one `at` Time point. Multiple lines at the same point use an explicit local sequence when needed.
4. **Movement owns action.** Each individually addressable movement record has one `actor` cast id, one `at` Time point, and an action description. Participants, locations and props can be separately referenced. Camera/blocking is downstream production direction.
5. **Relationships resolve.** Mandatory actor/speaker and Time references must resolve to canonical nodes of the correct types; no inferred, duplicate or silently fabricated identities. Invalid writes should be rejected atomically.
6. **Evidence stays traceable.** Source-derived claims retain source identity and stable ranges when obtainable. Inferred interpretations and unresolved citations are explicitly marked, not represented as exact source facts.
7. **Contextual notes are optional.** World, culture, goals, conflicts, arcs, themes and other notes may reference canonical nodes, but are not mandatory prerequisites for spine navigation. Existing legacy note kinds remain readable pending any migration.
8. **Revisions are controlled.** Writes require ownership, appropriate authorization, idempotent mutation keys and stale-version protection; downstream views must not rewrite canonical facts.

**Acceptance query:** Given a Time point, retrieve all cast present, their speech, and their actions from stored links. Given a Cast member, retrieve their participation, dialogue and movement at Time points. Distinguish absent data from unknown/incomplete data. The read projection is deterministic and non-authoring. Period queries resolve ordered contained points without assuming a single linear clock.

**Implementation status:** This is the agreed contract. The existing `vault_at_time` spine projection covers some point reads. Actor/time write constraints, story-order-aware indexing, full time-period queries, bidirectional coverage, and source-coverage audits still require runtime tests and, where missing, implementation before release readiness is claimed.