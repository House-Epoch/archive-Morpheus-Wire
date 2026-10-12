---
name: generate_references
description: Deterministically generates entity visual reference plates (cast, locations, props) based on commit 69853a1c, modernized with Higgsfield routes, name-tagging, and 6-up catalog PDF hydration.
---

# Deterministic Reference Generation Skill

Resurrects the reference media operations from commit `69853a1ce87b7fb48fe081c3bcb5ce0b521deb54`, modernized with current local Higgsfield model routes.

## Core Rules

### 1. Strict File-First Determinism
- Before calling any provider or spending compute, inspect `<project_dir>/references/<kind>/<cid>.png`:
  - If the file exists on disk, has file size > 10 KB, and is validly decodable by Pillow, **IT IS SKIPPED**.
  - Generation occurs strictly for missing, incomplete, or corrupted plates.
  - To force re-render, pass `--force` or specify the exact entity with `--only <cid>`.

### 2. Model Routing Stack
Configured in `pipeline/media/higgsfield_routes.py`:
- **New Images / Stills**: Higgsfield Soul 2.0 (`text2image_soul_v2`). Fallback: Z Image (`z_image`).
- **Variants & Image-to-Image**: GPT Image 2.5 Flare (`gpt_image_2_5`, variant `flare`). Fallback: Nano Banana 2.1 (`nano_banana_2_1`).
- **Minor Props & Background Extras**: Z Image (`z_image`).

### 3. Character Name Tagging Suffix
Every cast generation prompt concludes with the mandatory tagging suffix:
`, top right corner, black text, written in apostrophes, '<CharacterName>', with white background label`
A secondary copy is burned with text via `core.visual_references.render_name_label` to `<name>.tag-<slug>.png` so vision models unequivocally identify actors.

### 4. Reference Catalog PDF Hydration
- Once reference images land in `references/cast/`, `references/locations/`, `references/props/`, hydrate `references/catalog.pdf` (6-up / 9-up contact sheet).
- Re-run `morpheus prime <project_dir>` to refresh the active cache context.

## CLI Invocation
`python -m cli.morpheus_cli run <project_dir> --stage references`
To re-render a specific entity:
`python -m cli.morpheus_cli run <project_dir> --stage references --redo <entity_cid>`
