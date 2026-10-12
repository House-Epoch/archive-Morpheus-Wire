---
name: generate_storyboard
description: Generates inexpensive blocking stills for planned scenes and compiles a rolling 8-up storyboard PDF to ground video diffusion and align with the creator.
---

# Storyboard Pre-Visualization Skill (Light Media First)

Establishes camera framing, staging, character positions, and lighting keys using cheap image generation before committing to video diffusion.

## Workflow
1. **Blocking Still Generation (`build_blocking_shot`)**:
   - Compiles scene intent, active characters, location, and style DNA into an image prompt.
   - Dispatches image generation targeting `gpt_image_2_5` or `z_image`.
   - Stills land in `<project_dir>/frames/composed/frame_<id>.png`.
2. **Storyboard PDF Assembly (`storyboard.pdf`)**:
   - Compiles all blocking stills into a rolling 8-up PDF: `<project_dir>/frames/storyboard.pdf`.
   - Each cell carries:
     - Still image thumbnail
     - Shot identifier & timestamp range
     - Frame-relative blocking notes (left, center, right, eyelines)
     - Spoken dialogue lines verbatim
3. **Interactive Review**:
   - Showcase blocking stills to the creator in chat.
   - Steer composition, camera movement, or character poses before generating video.
4. **Grounding Downstream Video**:
   - ByteDance Seed Dance 2.5 consumes the approved blocking still (`storyboard_frame`), anchoring horizon line, eyelines, and character appearance.

## CLI Invocation
`python -m cli.morpheus_cli run <project_dir> --stage frames`
