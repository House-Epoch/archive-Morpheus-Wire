---
name: direct_video_clip
description: Directs cinematic video clip diffusion using ByteDance Seed Dance 2.5 via Higgsfield CLI, incorporating ChatRight's rhythm doctrine, surgical clip editing, audio sync, and dialogue review.
---

# ChatRight Cinematic Video Directing Skill

Directs autonomous video generation and surgical clip refinement using ByteDance Seed Dance 2.5 (`seedance_2_5`).

## Core Directorial Doctrines

### 1. Rhythm & Duration Doctrine (No Max-Length Default)
Video generation bills per second. **NEVER default to 30s or arbitrary large blocks.**
Tailor every shot's duration to the actual action:
- *Quick cut / glance / reaction / insert*: 1.5s – 2.5s (1500ms – 2500ms)
- *Dialogue beat / character gesture / standard action*: 2.5s – 4.5s (2500ms – 4500ms)
- *Establishing landscape / atmosphere*: 3.5s – 5.0s (3500ms – 5000ms)
- *Sustained choreography / complex action*: 5.0s – 8.0s (5000ms – 8000ms)
- *Extended takes (>8s)*: ONLY when continuous, unbroken movement is required.

### 2. Economy Tier Default: Seed Dance 2.5 @ 480p Standard Bitrate
- Always dispatch video targeting **Seed Dance 2.5 at 480p standard bitrate** (`resolution: "480p"`, `bitrate: "standard"`).
- This is the optimal price-to-quality economy tier, drastically reducing compute cost while maintaining character alignment and high motion coherence.
- Specify 720p or 1080p only upon explicit user request.

### 3. Anchor Everything in References
- Attach tagged character plates (`cast_<id>.tag-<name>.png`), environment plates, and key props to each shot.
- Attach the approved blocking still (`storyboard_frame`) to ground camera framing, horizon, and staging.

### 4. Surgical Video Clip Editing (Seed Dance 2.5)
- When reviewing shot outputs, if an error, defect, or glitch occurs, **DO NOT regenerate from scratch**.
- Call `edit_node_clip` targeting Seed Dance 2.5:
  - `edit_start_sec` and `edit_end_sec`: The exact timestamp range containing the defect.
  - Automatically slices that segment with 0.5s handles on either side.
  - Re-renders only the isolated slice with your correction prompt.
  - Splices the correction back into the timeline as a new take, preserving untouched video and Master Audio Track A1.

### 5. Songs on the Cut & Lip Sync Lock
- Put the master track on audio track A1 (`register_master_audio`).
- After video renders, run `sync_to_song` — matching clip audio waveforms to the master track and slipping shots into lockstep with lips and beats.

### 6. Verbatim Dialogue Review
- Every spoken line is placed in `dialogue: [{ "speaker": "<Name>", "line": "<exact words>" }]`.
- Local Whisper model transcribes the rendered video (`review_dialogue`). If lines are missing or distorted, trigger `fix_missing_dialogue`.

## CLI Invocations
- Render all planned video clips:
  `python -m cli.morpheus_cli run <project_dir> --stage video`
- Stitch into final master timeline:
  `python -m cli.morpheus_cli run <project_dir> --stage stitch`
