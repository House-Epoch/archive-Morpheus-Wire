> **Historical reference (before graph authority v2).** Viewer protocols described here are retired and do not govern current execution. Current authority is `storyatom/contracts/graph_authority.py`; optional text context is `storyatom/context/audience.py`.

---
aliases: [agent roster, roster v1.5, lens roster, the agents]
tags: [type/index, project/story-atom, plan/v1.5]
created: 2026-08-08
updated: 2026-08-15
---
# Agent Roster v1.5 — current executable architecture

This document mirrors `storyatom/waves/spec.py`. The machine roster is scheduling truth; role prompts own semantic judgment.

## Wave 0.5 — optional prompt expansion

| Agent | Kind | Owns | Reads | Model |
|---|---|---|---|---|
| `expand_prompt_agent` | compose | `exp_` | source | OpenAI `gpt-5.6-sol`, high reasoning |

This is the only agent-specific model and reasoning override. It runs only when
prompt expansion is enabled and freedom is not STRICT.

## Authority rule

> One agent owns one semantic namespace. Deterministic runtime may schedule, join, validate, patch declared fields, and compile packages. It never invents story meaning.

## Wave 1 — shared ground

| Agent | Kind | Owns | Reads |
|---|---|---|---|
| `synopsis_agent` | interpret | `syn_` | source |
| `aesthetic_agent` | interpret | `aes_` | source |
| `visuals_agent` | interpret | `vis_` | source |
| `cultures_agent` | interpret | `cul_` | source |
| `species_agent` | declare | `spc_` | source |

## Wave 2 — shared entities/body roster

| Agent | Kind | Owns | Reads |
|---|---|---|---|
| `cast_agent` | declare | `cast_`, `age_` | source + culture/aesthetic/species |
| `body_roster_agent` | declare | `xtr_`, `crd_` | source + cast exclusion + species/culture/look |
| `location_agent` | declare | `loc_`, `subloc_` | source + culture/aesthetic/visuals |
| `prop_agent` | declare | `prop_`, `mode_` | source + culture/aesthetic |

`body_roster_agent` declares only **source-established** non-cast identities/populations. It cannot cite `chr_`, because Chrono does not exist yet. This makes those bodies available to Choreography without causal time travel.

## Wave 2.5 — exact dialogue

| Agent | Kind | Owns | Reads |
|---|---|---|---|
| `dialogue_agent` | extract | `dlg_` | source + canonical cast/non-cast speakers |

## Wave 2.7 — independent pre-Chrono readings

| Agent | Kind | Owns | Reads |
|---|---|---|---|
| `thematic_agent` | interpret | `nar_`, `ke_`, `cfl_`, `thm_` | source, entities, exact dialogue |
| `choreography_agent` | extract | `cho_` | source, bodies, places, props, exact dialogue |

They are siblings. Neither reads the other or `chr_`. Thematic answers semantic story structure; Choreography answers continuous physical story-space.

## Wave 3 — index and shared structural lenses

| Agent | Kind | Owns | Key intake |
|---|---|---|---|
| `chrono_agent` | index | `chr_`, `lane_` | semantic map + `cho_` + entities/body roster + scope |
| `relation_agent` | extract | `rel_` | source, cast, dialogue |
| `faction_agent` | declare | `fac_` | source, cast, culture |
| `lore_agent` | interpret | `lore_` | source, places, props, culture, dialogue |

Chrono is the **sole event-grain authority**.

## Wave 3.2 — authored dialogue

| Agent | Kind | Owns |
|---|---|---|
| `dlgx_agent` | compose | `dlgx_` |

Freedom-gated. No call under STRICT.

## Wave 3.4 — character continuity

| Agent | Kind | Owns | Reads |
|---|---|---|---|
| `arc_agent` | interpret | `arc_` | canonical `chr_`, relations, cast, dialogue, faction |

Arc owns character continuity/progression across `chr_` ranges. It does not author event-local gestures.

## Wave 3.5 — post-index readings/performance

| Agent | Kind | Owns/patches | Reads |
|---|---|---|---|
| `viewer_agent` | interpret | `vw_` | `chr_`, narrative, dialogue, lore |
| `movement_action_agent` | compose | `mov_` | `chr_`, active `arc_`, bodies, places, props, relations, dialogue |
| `states_agent` | compose | `state_`, `state_trigger_` | cast/age, lanes/events, culture/faction, props, source |
| `presence_agent` | compose mapping | patches `xtr_.applies` / `crd_.applies` only | indexed events + existing body roster |

Movement **does not read raw `cho_`**. Choreography has already constrained Chrono. A macro continuity gap found here is upstream, not permission to reconstruct it.

Presence owns no identity namespace and mints nothing. `applies[]` means factual event presence, not visual visibility.

## Wave 4 — scope containers

Exactly one branch per scope:

- `scene_agent` → `scene_` for film;
- `cuts_agent` → `cut_` for trailer;
- `page_agent` → `page_` for comic.

All consume canonical events plus relevant narrative/Arc/viewer context.

## Wave 5 — picture/event atoms

- `beat_agent` → `beat_`, `evt_` for film;
- `panel_agent` → `panel_` for comic.

Panel receives `chr_`, direct `mov_`, active `arc_`, exact dialogue, and event-applicable `xtr_/crd_`. It does not consume raw Theme or Choreography.

## Wave 6 — film/trailer frames

`frame_agent` → `frame_`.

Frame receives concrete indexed/performed truth: event/beat, `chr_`, `mov_`, active `arc_`, locations, canonical state, exact dialogue, applicable presence, and visual register. Frame chooses the authored visual instant/composition; it does not re-author acting.

Comic uses `panel_` as its picture unit and skips Wave 6.

## Wave 7 — renderer-facing picture patches

Three agents only:

| Agent | Patches |
|---|---|
| `blocking_agent` | `position`, `bearing` |
| `atmosphere_agent` | `light`, `weather` |
| `sfx_agent` | `sound` |

`state_tracker_agent` is retired. Appearance continuity is canonical `state_`/`state_trigger_` authored by `states_agent` and mechanically resolved by `package.surface`.

## Wave 8 — mechanical media projection

`package_agent` owns legacy `media_`, `image_`, `sound_`, `video_` projections but is **not LLM-dispatched**.

Generation handoff compilation is deterministic and separate from semantic waves:

- cast checkpoint: `cast_base` + age/state variants when entity/state truth is ready;
- final manifest: Frame, Cast, Clip and Comic package families.

## Waves 9–11 — layered Video directing

`clip_planner_agent` (9) and `video_performance_agent` (10; both performance fields in one call, wave 11 reserved and empty) each patch one field on the container's opening `video_` mailbox: `video_clip_plan_v2`, `video_acting_plan_v2`, `video_motion_plan_v2`.

Direct grounding includes ordered Frame anchors, `mov_`, active `arc_`, exact dialogue, canonical cast/age voice, state/reference bindings, frame-manifested `xtr_/crd_`, atmosphere and sound. They do **not** consume raw `cho_` or raw Theme.

Clip Planner owns generation-unit partitioning, duration envelopes, speech placement, and references. Acting owns spoken timing and delivery. Motion owns visible performance and camera between approved anchors. Runtime validates the authored plans only.

## Deterministic handoff to Morpheuse Wire

Story Atom emits provider-ready packages plus explicit gaps. Package metadata is the canonical binding manifest. Morpheuse Wire resolves those ids to real production assets, gates/spends/queues provider work, and stores artifacts. It does not reconstruct Story Atom meaning.

See `docs/authored_handoff_alignment.md` and `docs/generation_package_contracts.md`.
