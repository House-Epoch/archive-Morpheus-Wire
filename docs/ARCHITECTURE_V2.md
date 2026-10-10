# Morpheus Wire v2 Architecture & Operational Guide

## Overview

Morpheus Wire v2 synthesizes the autonomous conversational director, drop-box multi-modal reference ingestion, and media execution engines of **ChatRight** with the **Story Atom v1.5** knowledge graph (`store.db`), 72-column coordinate grid, and authoritative Story Bible deliverables (`bible_cast.json`, `bible_locations.json`, `bible_props.json`, `bible_summary.json`, `atom_outline.md`).

---

## Core Operational Doctrines

### 1. Scope Decoupling & Agnostic Intake
- **No Upfront Scope Lock**: New projects start in `scope: "agnostic"`. The rigid upfront modal is removed in favor of an interactive conversational intake.
- **Wave 0–3.5 Continuity**: Story Atom Waves 0 through 3.5 (synopsis, world visual aesthetic, cast, locations, props, 72-column grid) run identically regardless of scope.
- **Dynamic Branching**: Project scope (`film`, `short_story`, `comic`, `trailer`, `music_video`) is established conversationally. Only Wave 4 execution branches based on deliverable format:
  - `film` / `short`: Scene Director -> frames & video clips
  - `comic`: Comic Page Director -> 2:3 or 3:4 panel layouts
  - `music_video` / `trailer`: Cuts Director -> bar-aligned 30s composite clips

### 2. Multi-Modal DropBox Intake & Direct Assignment
- **User Asset Priority**: Uploaded reference images and audio files are ingested directly into `source_files/` via `core.visual_references.ingest_user_reference`.
- **Generation Bypass**: User references are bound directly to Story Atom nodes (`cast_...`, `loc_...`, `prop_...`) with `bypass_generation: True` in `production_state.json` and `onboarding_config.json`, skipping redundant text-to-image base passes.

### 3. Name Tagging Doctrine
- **Reference Label Burn-In**: For cast references, `core.visual_references.render_name_label` uses FFmpeg to burn `'<CharacterName>'` onto the top-right corner (`box=1:boxcolor=white:boxborderw=14:x=w-tw-34:y=34`) producing a `.tag-<slug>.png` copy. Original user uploads are never modified.
- **Model Prompt Suffix**: Generated cast reference sheets append the mandatory instruction:
  `, top right corner, black text, written in apostrophes, '<Name>', with white background label`.

### 4. Audio Driving Source, Bar Slicing & Waveform Sync
- **Master Audio (Track A1)**: Ingested music and soundtracks are registered via `pipeline.media.audio_sync.register_master_audio` onto timeline track A1.
- **Musical Bar Slicing**: `pipeline.media.audio_sync.auto_slice_timeline_audio` calculates BPM and measures, partitioning the song into 30s composite blocks and shot cuts aligned to musical beats.
- **Waveform Alignment**: Uses 16-band log-spaced FFT onset energy fingerprinting (`compute_audio_fingerprint`) and Pearson cross-correlation (`best_lag` / `nearest_peak`) to align rendered video shots against the master track.

### 5. 30-Second Timestamped Composite Clips
- **Continuous Clip Aggregation**: `pipeline.media.composite_prompt.compile_30s_composite_prompts` aggregates sequential scene beats into continuous 30-second generations.
- **Timestamped Prompting**: Prompts format as `[00:00-00:08] SCENE: ... TRANSITION: ... [loc_...png] [cast_...tag-name.png]`.
- **Active Reference Budgeting**: Reference images are pruned to only the specific cast, props, and locations active within that 30-second window.

### 6. Multimodal Video Inspection & Surgical Touchpoint Editing
- **Touchpoint Identification**: Vision AI inspects rendered video to isolate the exact surface or contact point requiring modification (`inspect_video_for_touchpoint`).
- **0.5s Motion Handles**: `plan_edit_segment` extracts the target temporal window with 0.5s pre- and post-handles so motion and lighting carry across cleanly.
- **Video-to-Video Crop & Splice**:
  1. `cut_segment`: Crops target piece with frame accuracy.
  2. Dispatches piece to Seed Diffuse 2.5 (`seedance_2_5` video-to-video / omni_reference).
  3. `splice_segment`: Splices corrected segment back into original clip using FFmpeg concat filters.
  4. Preserves master track A1 and unedited segments, achieving 40–80% credit savings.

---

## Model Stack Hierarchy

| Creative Task | Primary Model | Fallback Model | Aspect Ratio | Settings / Mode |
| :--- | :--- | :--- | :--- | :--- |
| **Cast Base & Variants** | **ChatGPT Image 2.5 Flare** (`gpt_image_2_5`) | **Nano Banana 2.1** (`nano_banana_2.1`) | `9:16` or `16:9` | Tagging suffix enforced |
| **Comic Pages** | **ChatGPT Sunburst** (`chatgpt_sunburst`) | Nano Banana 2.1 | `2:3` or `3:4` | Multi-panel layout |
| **Props & Objects** | **Z-Image** (`z_image`) | Soul 2 (`text2image_soul_v2`) | `1:1` | Studio neutral lighting |
| **Environments / World** | **Soul 2** (`text2image_soul_v2`) | Z-Image (`z_image`) | `16:9` | Horizon anchor |
| **Video Generation** | **Seed Dance 2.5** (`seedance_2_5`) | **Grok xAI Imagine** (`grok_imagine`) | Project ratio | 480p standard bitrate (economy) |
| **Surgical Video Edits** | **Seed Diffuse 2.5** (`seedance_2_5`) | Grok xAI Imagine | Source crop | video_to_video |

### Provider Transports
- **LLM CLI Harness**: Selectable dropdown (`claude`, `codex`, `grok`, `kimi`) running native local CLIs with effort levels, maintaining running conversation context.
- **Higgsfield Transport**: Local CLI (`@higgsfield/cli`, `hf.exe`) with `authorize_browser` launching `higgsfield login --browser` to consume personal subscription credits directly.

---

## Story Atom MCP Tools

Registered on `mcp/morpheus_mcp_server.py`:
- `morpheus_extract_story_entities`: Wave 1 & 2 synopsis, cast, locations, and props extraction.
- `morpheus_generate_story_bible`: Mints authoritative deliverables (`bible_cast.json`, `bible_locations.json`, `bible_props.json`, `bible_summary.json`, `atom_outline.md`).
- `morpheus_ingest_dropbox_reference`: Binds user uploads directly to Story Atom nodes (`bypass_generation: True`).
- `morpheus_tag_character_reference`: Burns character name tags into reference copies (`.tag-<slug>.png`).
- `morpheus_update_story_node`: Performs single-node surgical edits in `store.db` without full graph re-runs.
