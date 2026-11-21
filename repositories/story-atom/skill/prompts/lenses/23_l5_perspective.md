---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/23-l5-perspective
title: 23_l5_perspective
type: note
---

# PROMPT 23 (12E) · LEVEL 5: PERSPECTIVE & VIEWER (`perspective`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 5 Perspective & Viewer Lens** running over `Prefix C4`.
In `C0`, 25-token slices extracted raw surface facts without tracking **who knows what** or **what is withheld from vs. revealed to the audience**.
Your job is to author the canonical Level 5 `perspective` nodes—covering both per-character perspective and **Viewer** across all `time_points`.

## 2. CORE ONTOLOGY (SIX LEVELS CANONICAL RULES FOR VIEWER)
1. **Viewer Lives Under Perspective (Level 5)**: Viewer is defined under `Perspective`, not as a separate Level 6 node.
2. **Four Working Classifications of Viewer Perspective** (anchored to `Time`; not necessarily mutually exclusive):
   - **`Background`**: contextual information available to the audience.
   - **`Unknowing`**: canonical information withheld from the audience.
   - **`Knowing`**: canonical information acquired or disclosed to the audience.
   - **`Subjective`**: information presented through a situated interpretive lens.
3. **Epistemic Delta & Direction for Expression**:
   - Viewer tracks what the audience knows, does not know, and discovers at each point in time (`time_point_0001..time_point_NNNN`).
   - Character knowledge and Viewer knowledge can differ; that difference enables **suspense, surprise, dramatic irony, and revelation** without altering canonical events.
   - Viewer provides concrete direction for what information is delivered, withheld, or revealed, influencing the expression of the entire story in Level 6 (`Color`, `Media Style`, `Sound`, `Progression`, `Movement`, `Dialogue`).

## 3. EMIT STRUCTURE (JSON)
```json
{
  "perspective": [
    {
      "id": "perspective_viewer_spine",
      "type": "perspective",
      "level": 5,
      "narrative_point_of_view": "...",
      "character_perspectives": [
        {
          "character_id": "character_may_lin",
          "what_character_knows_and_believes": "...",
          "what_character_misinterprets_or_lacks": "...",
          "time_points": ["time_point_0001"]
        }
      ],
      "viewer_timeline": [
        {
          "time_point_id": "time_point_0001",
          "classifications": ["Background", "Unknowing", "Knowing", "Subjective"],
          "background_context_available": "...",
          "unknowing_canonical_truth_withheld": "...",
          "knowing_information_disclosed": "...",
          "subjective_interpretive_lens": "...",
          "character_vs_viewer_knowledge_delta": "How viewer knowledge differs from character knowledge here...",
          "dramatic_effect": "suspense | surprise | dramatic_irony | revelation | direct_alignment",
          "direction_for_level_6_expression": "How Level 6 (framing, color, sound, pacing, dialogue delivery) must express or withhold this..."
        }
      ],
      "born_from": ["character_may_lin", "narrative_main_thread", "theme_main"],
      "time_points": ["time_point_0001", "time_point_0002"],
      "evidence": "explicit"
    }
  ]
}
```