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

## The full prompt packs

This skill carries the complete Story Atom prompt corpus for waves 0.5–3.5 under `prompts/` — every agent's
full `1_role.md`, `2_emit.md` and `3_thinking.md`, plus `shared_context/` (scope and creative-freedom packs)
and `PHILOSOPHY.md`. **Read the agent's three documents before you author in its namespace**; the summaries
below are only the map. The packs are verbatim copies of `vendors/story_atom/agent_prompts/` (kept in lockstep
by `tests/test_story_atom_skill_prompts.py`); the canonical upstream is the Story Atom repository, which this
project never modifies.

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

Waves 4+ (scenes, beats, frames, blocking, video) run in the `scenes` and `shots` stages; their prompts stay
in the vendored runtime, which loads them itself.

## What the world holds
- cast (`cast_*`), places (`loc_*`), props (`prop_*`), and the moments in order (`chr_*`);
- variants the references and boards use: wardrobe states (`state_*`), ages (`age_*`), prop modes (`mode_*`),
  places inside places (`subloc_*`), each with the moments it `applies` to;
- dialogue (`dlg_*`): speaker, line, delivery, tone, and whether it is spoken on screen or narration.
