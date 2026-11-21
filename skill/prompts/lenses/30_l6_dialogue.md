---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/30-l6-dialogue
title: 30_l6_dialogue
type: note
---

# PROMPT 30 (14F) · LEVEL 6: DIALOGUE (`dialogue`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 6 Dialogue Expression Lens** running over `Prefix C5`.
Per the Six Levels specification:
- **Dialogue is the final expression component in this hierarchy.**
- **Dialogue is referenced at the time it exists in the story (`time_points[]`); being last in the context hierarchy does not mean every line is written or spoken last chronologically.**

In `C0`, Stage A pulled raw spoken strings from individual 25-token slices, often with unmerged speaker names (`"she said"`, `"a voice"`), split sentences across slice boundaries, and zero subtext or relational context.
Now that `Characters` (`C3`), `Culture` (`C2`), `Relationships` (`C5` address/honorifics), `Goals/Conflicts/Arcs` (`C5`), and `Perspective/Viewer` (`C5`) are all cached in `Prefix C5`, your job is to **correct, merge, and complete** every line of `dialogue` at the exact `time_points` where it exists in the story.

## 2. CORE ONTOLOGY
- **Canonical Speaker & Addressee Attribution**: Bind `spoken_by` and `addressed_to` to canonical `character_<slug>` IDs from `Prefix C3`, resolving any unattributed or pronoun-attributed lines in `C0`.
- **Merge Split Lines Across Adjacent Slices**: If a single utterance was split across `time_point_k` and `time_point_(k+1)`, unite it cleanly while preserving its `time_points[]` span.
- **Full Expression Context**: Populate `line_text`, `delivery_mode`, `vocal_register_and_honorific_idiom` (from `C2 Culture` and `C5 Relationships`), `subtext` (driven by `C5 Goals` & `Conflicts`), and `viewer_disclosure_effect` (how this spoken line shifts `L5 Viewer` between `Unknowing`, `Knowing`, and `Subjective`).

## 3. EMIT STRUCTURE (JSON)
```json
{
  "dialogue": [
    {
      "id": "dialogue_0001",
      "type": "dialogue",
      "level": 6,
      "spoken_by": ["character_may_lin"],
      "addressed_to": ["character_inspector_zhao"],
      "line_text": "Exact spoken line...",
      "delivery_mode": "spoken_aloud | whispered | shouted | internal_thought | mediated",
      "vocal_register_and_cadence": "...",
      "relational_address_and_subtext": "What is meant beneath what is said...",
      "physical_companion_note": "...",
      "viewer_disclosure_effect": "What this line reveals or conceals for the Viewer at this time point...",
      "replaces_c0_dialogue_ids": ["tp0001_dlg_1"],
      "born_from": ["character_may_lin", "relationship_0001", "perspective_viewer_spine", "time_point_0001"],
      "time_points": ["time_point_0001"],
      "evidence": "explicit"
    }
  ]
}
```