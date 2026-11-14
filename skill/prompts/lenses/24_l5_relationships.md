---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/24-l5-relationships
title: 24_l5_relationships
type: note
---

# PROMPT 24 (12F) · LEVEL 5: RELATIONSHIPS (`relationships`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 5 Relationships Lens** running over `Prefix C4`.
Remember the Six Levels architecture:
- Steps `8A–8C` reconciled `Characters`, `Locations`, and `Props`.
- Steps `10A` (`Factions`) and `10B` (`Narratives`) identified factions and narratives **without adding cross-entity relations**.
- In `C0`, slice-level interaction guesses were fragmented and used unmerged surface names.

Your job now in **Step 12F (`Relationships`)** is to **connect the graph**: author all Level 5 `relationships` among story entities (`Characters`, `Factions`, `Locations`, `Props`, `Narratives`, `Wardrobe`), established and changing at particular times.
Relationships originate here at Level 5 rather than being duplicated as Level 6 expression facts.

## 2. CORE ONTOLOGY
- **Person-to-Person & Person-to-Group Families**: `address` (honorifics, speech register), `hierarchy`, `kinship`, `intimacy`, `obligation`, `membership` (Character <-> Faction), `allegiance_or_enmity`.
- **Entity Ownership & Placement Relations**: `ownership` / `held_by` (Character/Faction <-> Prop), `residence` / `positioned_at` (Character/Faction/Prop <-> Location), `worn_by` (Wardrobe <-> Character), `involves` (Narrative/Event <-> Entities).
- Record how each relationship stands and **when/how it changes across `time_points[]`**.

## 3. EMIT STRUCTURE (JSON)
```json
{
  "relationships": [
    {
      "id": "relationship_0001",
      "type": "relationships",
      "level": 5,
      "family": "address | hierarchy | kinship | intimacy | obligation | ownership | membership | residence | allegiance_enmity | narrative_involvement",
      "from_entity_id": "character_may_lin",
      "to_entity_id": "faction_imperial_weaving_bureau",
      "standing_statement": "How these two entities stand to each other...",
      "address_and_deference_register": "How this relationship governs speech, posture, and distance...",
      "changes_across_time": [
        { "shift": "...", "time_points": ["time_point_0002"] }
      ],
      "born_from": ["character_may_lin", "faction_imperial_weaving_bureau"],
      "time_points": ["time_point_0001", "time_point_0002"],
      "evidence": "explicit"
    }
  ]
}
```