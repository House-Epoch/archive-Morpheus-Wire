---
name: story_atom_intake
description: Ingest story source text or pitches and execute Story Atom Waves 0.5 through 3.5 to graph the narrative world into store.db and project_manifest.md.
---

# Story Atom Intake & World Extraction Skill

This skill extracts and graphs the narrative world from source screenplays, pitches, or conversation notes using Story Atom Waves 0.5 through 3.5.

## Operational Workflow
1. **Source Ingestion**:
   - The creator provides a script or story prompt (in `source/source_script.txt` or `source/raw_prompt.txt`).
   - If planning assistance is needed, collaborate with the creator to refine the source text BEFORE running Story Atom.
2. **Waves 0.5 – 3.5 Execution**:
   - Wave 0.5: Concept & pitch expansion (`expand_prompt_agent`).
   - Wave 1: Synopsis, visual aesthetics, cultures, species (`synopsis_agent`, `aesthetic_agent`, `visuals_agent`, `cultures_agent`, `species_agent`).
   - Wave 2 & 2.2: Cast, locations, props, and body roster (`cast_agent`, `location_agent`, `prop_agent`, `body_roster_agent`).
   - Wave 2.5: Dialogue extraction (`dialogue_agent`).
   - Wave 2.7: Thematic motifs and choreography (`thematic_agent`, `choreography_agent`).
   - Wave 3 – 3.5: Chronology, relations, factions, lore, dialogue expansion, character arcs, viewer alignment, movement, entity states, and scene presence.
3. **Graph Materialization**:
   - Writes the 72-column coordinate grid to `source/source_grid.json` and updates `store.db`.
   - Populates `story_context.json` with cast, locations, props, and story events.
   - Emits `project_manifest.md` to establish the authoritative roster for downstream reference generation.

## Command Invocations
- Run world authoring via CLI:
  `python -m cli.morpheus_cli run <project_dir> --stage world`
- Check status:
  `python -m cli.morpheus_cli status <project_dir>`
