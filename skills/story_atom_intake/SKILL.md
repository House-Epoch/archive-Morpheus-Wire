---
name: story_atom_intake
description: Turn the agreed story source into the Story Atom world (waves up to 3.5): cast, places, props, their variants, dialogue and the chronology of moments.
---

# Story Atom intake

**When:** the creator and you have agreed the story source. Never before: the conversation and the source come first.

## The source
- `source_files/pitch.md` is always read. Write the story you planned together there.
- A separate script is read only when listed in `sourceFiles` in `source_files/onboarding_config.json`. Never put the
  same text in two files: the world stage refuses duplicate authoritative sources.

## Run
1. `run_stage` `world`: Story Atom waves 0.5 to 3.5 author the graph in `story_atom/proj_*/store.db` and write
   `story_context.json`.
2. `run_stage` `scenes`, then `shots`: the chronology becomes the directors' handoff
   (`morpheus_director_handoff.json`).

Free and read-only at any time: `python -m cli.morpheus_cli status <project> --json`.

## Runtime ownership status

The prompt packs in this skill are Morpheus-owned instruction inputs. The
current `run_stage` implementation still executes the bundled Story Atom v1.5
engine for graph authoring, validation, resumable calls, SQLite writes, and
generation-package compilation. It is not yet an independent Morpheus CLI
orchestrator. Preserve the full role, thinking, emit, shared-context, and
philosophy files during that migration. Existing `story_atom/<project-id>`
SQLite stores and `graph/project_graph.json` files remain project data and must
stay readable throughout it.

## The full prompt packs

This skill carries Morpheus-owned prompt packs under `prompts/`: all 36 graph-agent folders in the local Story Atom source, with each agent's complete `1_role.md`, `2_emit.md` and `3_thinking.md`, plus `shared_context/` and `PHILOSOPHY.md`. The three agent documents were checked byte-for-byte against their source copies. **Read the agent's three documents before you author in its namespace**; the summaries below are only the map. The prompt loader prefers these Morpheus copies. The bundled engine still provides graph scheduling, validation, resumable calls, SQLite writes, and package compilation.

| Wave | Agents (`prompts/agents/<name>/`) | Authors |
|---|---|---|
| 0.5 | `expand_prompt_agent` | `exp_` — the source, expanded |
| 1 | `synopsis_agent`, `aesthetic_agent`, `visuals_agent`, `cultures_agent`, `species_agent` | `syn_`, `aes_`, `vis_`, `cul_`, `spc_` |
| 2 | `cast_agent`, `location_agent`, `prop_agent` | `cast_` + `age_`, `loc_` + `subloc_`, `prop_` + `mode_` |
| 2.2 | `body_roster_agent` | `xtr_`, `crd_` — extras and crowds |
| 2.5 | `dialogue_agent` | `dlg_` — extracted per source chunk |
| 2.7 | `thematic_agent`, `choreography_agent` | `nar_`/`ke_`/`cfl_`/`thm_`, `cho_` |
| 3 | `chrono_agent`, `relation_agent`, `faction_agent`, `lore_agent` | `chr_` + `lane_`, `rel_`, `fac_`, `lore_` |
| 3.2 | `dlgx_agent` | `dlgx_` — expanded dialogue (creative-freedom gate) |
| 3.4 | `arc_agent` | `arc_` |
| 3.5 | `viewer_agent`, `movement_action_agent`, `states_agent`, `presence_agent` | `vw_`, `mov_`, `state_` + `state_trigger_`, presence `applies` patches |
| 4 | `scene_agent`, `cuts_agent`, `page_agent` | `scene_` for film, `cut_` for trailer, `page_` for comic |
| 5 | `beat_agent`, `panel_agent` | `beat_`/`evt_` for film, `panel_` for comic |
| 6 | `frame_agent` | `frame_` |
| 7 | `blocking_agent`, `atmosphere_agent`, `sfx_agent` | `position`/`bearing`, `light`/`weather`, `sound` patches |
| 9–11 | `clip_planner_agent`, `video_acting_agent`, `video_motion_agent` | Layered plans on the video mailbox |

`assistant_agent` is retained as a full source prompt pack but is not scheduled in the current v1.5 agent roster. Downstream graph roles run only when their stage schedules them; having their prompt packs here does not mean the world stage invokes them. The storyboard and video director skills remain separate Morpheus-local operations and do not replace these graph roles. Existing authored handoff JSON remains readable by Morpheus.

## What the world holds
- cast (`cast_*`), places (`loc_*`), props (`prop_*`), and the moments in order (`chr_*`);
- variants the references and boards use: wardrobe states (`state_*`), ages (`age_*`), prop modes (`mode_*`),
  places inside places (`subloc_*`), each with the moments it `applies` to;
- dialogue (`dlg_*`): speaker, line, delivery, tone, and whether it is spoken on screen or narration.
