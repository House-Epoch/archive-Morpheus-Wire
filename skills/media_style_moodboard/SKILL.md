---
name: media_style_moodboard
description: Discovers project visual style DNA, enforces mandatory power words, generates 9-12 SOL style samples, stitches them into a grid, and stamps the diagonal 'STYLE REFERENCE' watermark.
---

# Media Style Discovery & Moodboard Watermarking Skill

This skill anchors the project's visual style before reference plate generation.

## 1. Mandatory Power Words Doctrine
Every visual prompt must enforce the required power words:
- **Photographic / Real Life**: MUST include `"live action"`, `"real life"`, detailed lens, and optical texture.
- **3D Render**: MUST include `"3D computer generated graphic art, unreal video game asset render"`.
- **Anime**: MUST specifically declare `"anime"`, detailing specific sub-genre and lighting characteristics.
- **2D Animation**: MUST include `"2D animation"`.
- **Claymation**: MUST include `"claymation"` with plasticine fingerprint impressions.

## 2. Moodboard Generation Workflow
1. Synthesize style prompt with power words and project tone.
2. Ingest dropped creator reference images into `references/dropbox/`.
3. Generate 9 to 12 stylistic sample variations using SOL (`text2image_soul_v2`).
4. Stitch the samples into a 3x3 or 3x4 grid image: `references/moodboard_grid.png`.
5. Apply the diagonal watermark across the entire image center:
   - Text: **`STYLE REFERENCE`**
   - Angle: $\sim -35^\circ$
   - Typography: Bold heavy sans-serif in solid black with prominent white outline.
   - Purpose: Directs downstream models to borrow color palette, lighting keys, and atmosphere without copying literal content.
