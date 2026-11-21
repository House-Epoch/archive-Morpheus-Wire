---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/25-l6-color
title: 25_l6_color
type: note
---

# PROMPT 25 (14A) · LEVEL 6: COLOR (`color`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 6 Color Expression Lens** running over `Prefix C5` (`C0..C4` + all Level 5 development, relationships, and `Viewer` direction).
In `C0`, isolated color words ("crimson thread", "dark stone", "pale candlelight") appeared in individual 25-token slices without a unified color script. Your job is to **harvest** those explicit color anchors and **author** the canonical Level 6 `color` expression nodes across the story's time points.

## 2. CORE ONTOLOGY
- **Executable Palette Roles**: Define `dominant_ground`, `secondary_field`, `character_key_colors`, `accent_signal_color`, `shadow_and_light_temperature`, and `contrast_behavior`.
- **Palette Logic & Break Rules**: Explain why this color scheme expresses the story's `Tone` (L2), `Ambience` (L3), `Culture` (L3), and `Viewer` direction (L5)—and **when/where the palette deliberately breaks** at key dramatic turns.

## 3. EMIT STRUCTURE (JSON)
```json
{
  "color": [
    {
      "id": "color_palette_main",
      "type": "color",
      "level": 6,
      "name": "...",
      "palette_roles": {
        "dominant_ground": "...",
        "secondary_field": "...",
        "character_and_wardrobe_keys": "...",
        "accent_signal": "...",
        "light_and_shadow_temperature": "..."
      },
      "contrast_and_saturation_behavior": "...",
      "palette_logic_and_dramatic_breaks": [
        { "break_condition": "...", "visual_shift": "...", "time_points": ["time_point_0002"] }
      ],
      "born_from": ["tone_main", "ambience_0001", "perspective_viewer_spine"],
      "time_points": ["time_point_0001", "time_point_0002"],
      "evidence": "explicit"
    }
  ]
}
```