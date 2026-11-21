# Morpheus Wire v2 Architecture & Operational Guide

## Overview

Morpheus Wire v2 is a chat-driven local studio. One running conversation per project drives the **Story Atom v1.5** knowledge graph (`store.db`), the 72-column coordinate grid, and the authoritative Story Bible deliverables (`bible_cast.json`, `bible_locations.json`, `bible_props.json`, `bible_summary.json`, `atom_outline.md`). The studio's tabs (Project, World, Media, Video) only showcase what the conversation has produced.

---

## The Director Chat (the driver)

- **One conversation per project**: `pipeline/llm/director_chat.py` keeps the transcript in `<project>/chat/transcript.jsonl` and rebuilds a context package on every turn (brief, stage status, source excerpt, cast/locations/props, reference files, media counts, recent turns). Switching CLI or model keeps the conversation.
- **Local CLIs, user subscriptions**: turns run through the CLI chosen in the top bar — Claude Code (`claude`), Codex (`codex`), Gemini/Antigravity (`agy`), Grok (`grok`), Kimi Code (`kimi`) — with an effort level (Low/Med/High/Max mapped to what each CLI accepts). Claude Code also gets the Morpheus MCP tools (`--mcp-config`, `--strict-mcp-config`).
- **Persistent Context Priming & Terminal Access**:
  - The CLI launches the LLM into the project root (`cd <project_dir>`). The LLM has terminal access, but is primed on each launch with active context:
    1. `agent.md`: Co-Director persona, skill contracts, `emit.md` output shapes, and ChatRight video directing rules.
    2. `project_manifest.md`: Story Atom entities, current stage status, timeline cut, and settings.
    3. `chat/transcript.jsonl`: The running conversation history.
    4. `reference_catalog.pdf`: Hydrated 6-up / 9-up image grid of all approved references.
    5. `storyboard.pdf`: Rolling 8-up storyboard PDF with current blocking frames.
- **Actions, not claims**: the director ends a reply with a fenced `morpheus-actions` block:
  - `update_brief` — name, premise, scope, style id, free-text look, aspect ratio (applied immediately).
  - `run_stage` — free authoring stages `world`, `scenes`, `shots`, `stitch`; the app runs them with live progress and hands the result back for the next turn.
  - `generate_cover` — proposes cover art on a paid approval card (`pipeline/media/cover_art.py`).
  - `set_master_audio` — designates an ingested track as Master Track A1 to drive pacing and cut rhythm.
  - `set_cut` — authoritative moment sequencing before shot framing.
  - `request_approval` — paid media stages `references`, `frames`, `video`, `voiceover`; the creator sees a card and clicks **Render**. Paid generation never starts without that click (`--authorize-media`).
- **CLI surface**: `python -m cli.morpheus_cli chat models|history|attach|cover|cover-request|record|send`.
- **Desktop/browser bridge**: `apps/morpheus-studio/electron/director-chat.cjs` is shared by the Electron main process and the Vite local-dev bridge (`/local-dev-ipc`), so the browser build exercises the same path.

## Core Operational Doctrines

### 1. Conversational Intake, Co-Director Persona & Cover Generation
- The onboarding scope wizard is retired. The AI operates as a **Free Co-Director** who converses with the creator to understand intent, helps write and refine source files (`source/source_script.txt`, `source/grid.txt`), and dynamically updates scope (`film`, `short_story`, `comic`, `trailer`).
- **Wave 0–3.5 Continuity**: Story Atom Waves 0 through 3.5 run identically regardless of scope; only Wave 4 branches by deliverable.
- **Cover art**: the Media tab's Cover art view uploads or prompts the 2:3 cover (`project_cover.png`, receipt beside it); the director proposes one with `generate_cover`, and the first Director Boards or clips of a project with no cover render one from its lead plates with the style reference last (`pipeline/media/cover_art.py`). Until then the shelf shows a seeded, animated stand-in.

### 2. Mood Board Style Grid & Media Style Power Words
- **Early Intake Mood Board**: If references are dropped during intake, Soul 2 (`text2image_soul_v2` / `SOL`) generates 9-12 matching stylistic sample images arranged in a grid with a large, slanted diagonal watermark across the center: **`STYLE REFERENCE`** (bold black lettering with white outline). This conditions diffusion models to borrow lighting and mood without copying content literally.
- **Media Style Power Words**: Visual prompts strictly enforce required power words:
  - Real / Photographic: `"live action"`, `"real life"`, detailed camera/lens/texturing.
  - 3D: `"3D computer generated graphic art, unreal video game asset render"`.
  - Anime: `"anime"` followed by specific tonal qualities.
  - 2D: `"2D animation"`.
  - Claymation: `"claymation"`.
- **Media Style Prefix**: Every frame and video prompt leads verbatim with `pipeline/media_style.py::resolve_media_style_prefix` across 11 canonical styles, scrubbed of scene-content leakages.

### 3. DropBox Intake & Deterministic Reference Skills (SHA 69853a1)
- Files dropped in chat land in `<project>/references/dropbox/` and are listed in every turn's context.
- **Deterministic Reference Generation**: Resurrecting operations from commit `69853a1ce87b7fb48fe081c3bcb5ce0b521deb54`, reference generation (`skills/generate_references`) is deterministic—if a valid, decodable image of size >10 KB exists on disk, it is preserved and skipped.
- **Name Tagging Doctrine**: `core.visual_references.render_name_label` uses FFmpeg to burn `'<CharacterName>'` top-right onto a `.tag-<slug>.png` copy. Generated cast sheets append: `, top right corner, black text, written in apostrophes, '<Name>', with white background label`.
- `core.visual_references.ingest_user_reference` binds user references to Story Atom nodes with `bypass_generation: True`.

### 4. Visual Memory Grids & Anchor-First Stills
- **Multi-Up PDF Gridding**: 6-up Reference Catalog and rolling 8-up Storyboard PDFs feed vision LLMs complete visual memory across the timeline without hitting single-image API limits.
- **Anchor-First Tuning Loop**: Creators lock composition and lighting on cheap blocking stills (`tune_frame_still`) before video generation; the approved still conditions video as `frame_image_path`.

### 5. Audio Driving Source, Bar Slicing & Waveform Sync
- `pipeline/media/audio_sync.py`: `register_master_audio` (track A1), `auto_slice_timeline_audio` (BPM and bar slicing into 30s blocks), and FFT onset fingerprinting with cross-correlation (`compute_audio_fingerprint`, `best_lag`, `nearest_peak`).

### 6. 30-Second Timestamped Composite Clips
- `pipeline/media/composite_prompt.py` (`compile_30s_composite_prompts`) aggregates beats into 30-second blocks formatted as `[00:00-00:08] SCENE: ... TRANSITION: ... [loc_...png] [cast_...tag-name.png]` with per-window reference budgets.

### 7. Video Inspection, Surgical Edits & Dialogue Review
- **Inspection**: `pipeline/media/video_review.py::inspect_video_for_edit` samples timestamped stills under `review/` so the multimodal director can pick exact seconds and the surface to change.
- **Surgical edit**: `pipeline/media/clip_edit.py` — `plan_edit_segment` adds 0.5s handles, `cut_segment` crops, Seedance 2.5 (`seedance_2_5`, video-to-video) re-renders only the piece, `splice_segment` reinserts it and preserves track A1. From the chat, edits are planned (dry run) until the creator approves spending.
- **Dialogue**: `video_review.review_dialogue` transcribes with a local Whisper model (`faster-whisper` or `openai-whisper`) and checks each scripted line word for word. Without Whisper installed it reports that instead of passing.

---

## Model Routes (source of truth: `pipeline/media/higgsfield_routes.py`)

The Settings › Media page reads this table directly, so the UI shows what actually runs.

| Route | Primary | Fallback | Notes |
| :--- | :--- | :--- | :--- |
| `base_image_edit` — every image made from an input image (variants, edits) | GPT Image 2.5, Flare variant (`gpt_image_2_5`, variant `flare`) | Nano Banana 2.1 (`nano_banana_2_1`) | Image references required; tagging suffix enforced |
| `initial_image` — first images of cast, locations, props; style-reference samples | Soul 2 (`text2image_soul_v2`) | Z Image (`z_image`) | Text only; props lead with Z Image |
| `director_board` — full shot-planning boards | GPT Image 2.5, Flare variant, 4K | Nano Banana 2.1, 4K | Image references required; never a text-only model |
| `video` | Seedance 2.5 (`seedance_2_5`) | Grok Video 1.5 (`grok_video_v15`) | 480p, standard bitrate |
| Comic pages | not wired | — | No comic-page route exists yet |

The two image families never mix: a text-only first image falls back only to Soul 2 / Z Image, and anything made
from input images falls back only to GPT Image 2.5 Flare / Nano Banana 2.1. Every GPT Image, Nano Banana and Seedance
job carries the project's stamped style reference (`references/style/moodboard.png`) as its **last** input image; the
adapter adds it if a caller left it out and refuses the job, before pricing, when the project has none yet.

### Provider Transports
- **Higgsfield**: the official CLI (`@higgsfield/cli`, `higgsfield`) consumes the creator's own credits. Sign-in is `higgsfield auth login` (browser).
- **One-click setup** (`electron/cli-setup.cjs`): Settings installs or updates a CLI with its vendor's command, then starts its browser sign-in in a visible terminal — Claude Code (`claude.ai/install.ps1`, `claude auth login`), Codex (`npm i -g @openai/codex`, `codex login`), Higgsfield (`npm i -g @higgsfield/cli`, `higgsfield auth login`), and update + sign-in for Grok (`grok update`, `grok login`), Kimi (`kimi upgrade`, `kimi login`) and Gemini (`agy update`).

---

## Story Atom MCP Tools

Registered on `mcp/morpheus_mcp_server.py`:
- `morpheus_questionnaire`, `morpheus_get_project_context` (local projects; unknown ids are errors, never placeholders)
- `morpheus_extract_story_entities`, `morpheus_generate_story_bible`, `morpheus_update_story_node`, `morpheus_propose_story_delta`, `morpheus_direct_framing`
- `morpheus_ingest_dropbox_reference`, `morpheus_tag_character_reference`
- `morpheus_audio_sync_timeline`, `morpheus_compile_30s_composite`
- `morpheus_inspect_video_for_edit`, `morpheus_surgical_video_edit`, `morpheus_review_dialogue`
- `morpheus_dispatch_pipeline_stage`, `morpheus_stream_realization` — inside the studio chat, stages go through chat actions instead so the creator sees progress and approves paid media.
