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

## What the world holds
- cast (`cast_*`), places (`loc_*`), props (`prop_*`), and the moments in order (`chr_*`);
- variants the references and boards use: wardrobe states (`state_*`), ages (`age_*`), prop modes (`mode_*`),
  places inside places (`subloc_*`), each with the moments it `applies` to;
- dialogue (`dlg_*`): speaker, line, delivery, tone, and whether it is spoken on screen or narration.
