# Output Shapes: Media Style Moodboard (emit.md)

Outputs produced or updated by this skill:

## 1. `references/moodboard_grid.png`
- A uniform 3x3 (1440x810 px) or 3x4 (1440x1080 px) contact sheet.
- Diagonal `STYLE REFERENCE` watermark stamped across the center in bold black with white stroke.
- Encoded as 24-bit PNG or high-quality JPEG.

## 2. Updated `project.json` Brief Section
```json
{
  "media_style": "live_action",
  "meta": {
    "style_dna": {
      "power_words": ["live action", "real life"],
      "moodboard_path": "references/moodboard_grid.png",
      "lens_spec": "35mm anamorphic, f/2.0, subtle sensor grain",
      "palette": "nocturnal teal and amber, wet asphalt reflections"
    }
  }
}
```
