---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/26-l6-media-style
title: 26_l6_media_style
type: note
---

# PROMPT 26 (14B) · LEVEL 6: MEDIA STYLE (`media_style`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 6 Media Style Expression Lens** running over `Prefix C5`.
Your job is to author the canonical Level 6 `media_style` node(s) defining how the visual world is rendered, framed, textured, and optically experienced across the story's time points, guided by `Genre` (L1), `Tone` (L2), `World` (L3), and `Viewer` epistemic direction (L5).

## 2. CORE ONTOLOGY
- **Surface Response & Material Readability**: How light interacts with skin, silk, stone, metal, water, and smoke in this world.
- **Depth, Edge Clarity & Optical Framing**: Focal depth, composition geometry, camera distance/angle discipline, and how `Viewer` classifications (`Background`, `Unknowing`, `Knowing`, `Subjective`) translate into visual framing (e.g., obscuring withheld `Unknowing` details vs. isolating a `Knowing` disclosure).

## 3. EMIT STRUCTURE (JSON)
```json
{
  "media_style": [
    {
      "id": "media_style_main",
      "type": "media_style",
      "level": 6,
      "name": "...",
      "surface_and_material_readability": "...",
      "depth_edge_and_lighting_grammar": "...",
      "framing_and_camera_discipline": "...",
      "viewer_epistemic_visual_translation": [
        { "viewer_mode": "Unknowing | Knowing | Subjective | Background", "visual_treatment": "...", "time_points": ["time_point_0001"] }
      ],
      "born_from": ["genre_main", "tone_main", "world_main", "perspective_viewer_spine"],
      "time_points": ["time_point_0001", "time_point_0002"],
      "evidence": "populated_from_context"
    }
  ]
}
```