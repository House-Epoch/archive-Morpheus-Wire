# Morpheus Wire v2 Architecture & Operational Guide

## Overview

Morpheus Wire v2 is a chat-driven local studio. One running conversation per project drives the **Story Atom v1.5** knowledge graph (`store.db`), the 72-column coordinate grid, and the authoritative Story Bible deliverables (`bible_cast.json`, `bible_locations.json`, `bible_props.json`, `bible_summary.json`, `atom_outline.md`). The studio's tabs (Project, World, Media, Video) only showcase what the conversation has produced.

---

## The Director Chat (the driver)

- **One conversation per project**: `pipeline/llm/director_chat.py` keeps the transcript in `<project>/chat/transcript.jsonl` and rebuilds a context package on every turn (brief, stage status, source excerpt, cast/locations/props, reference files, media counts, recent turns). Switching CLI or model keeps the conversation.
- **Local CLIs, user subscriptions**: turns run through the CLI chosen in the top bar — Claude Code (`claude`), Codex (`codex`), Gemini/Antigravity (`agy`), Grok (`grok`), Kimi Code (`kimi`) — with an effort level (Low/Med/High/Max mapped to what each CLI accepts). Claude Code also gets the Morpheus MCP tools (`--mcp-config`, `--strict-mcp-config`).
- **Actions, not claims**: the director ends a reply with a fenced `morpheus-actions` block:
  - `update_brief` — name, premise, scope, style id, free-text look, aspect ratio (applied immediately).
  - `run_stage` — free authoring stages `world`, `scenes`, `shots`, `stitch`; the app runs them with live progress and hands the result back for the next turn.
  - `request_approval` — paid media stages `references`, `frames`, `video`; the creator sees a card and clicks **Render**. Paid generation never starts without that click (`--authorize-media`).
- **CLI surface**: `python -m cli.morpheus_cli chat models|history|attach|cover|record|send`.
- **Desktop/browser bridge**: `apps/morpheus-studio/electron/director-chat.cjs` is shared by the Electron main process and the Vite local-dev bridge (`/local-dev-ipc`), so the browser build exercises the same path.

## Core Operational Doctrines

### 1. Conversational Intake (no scope lock)
- The onboarding scope wizard is retired. New projects start as `film` and the director records the real scope (`film`, `short_story`, `comic`, `trailer`) through `update_brief` as the conversation settles it.
- **Wave 0–3.5 Continuity**: Story Atom Waves 0 through 3.5 run identically regardless of scope; only Wave 4 branches by deliverable.
- Music video is not yet a pipeline scope; it is described in the brief and produced through the trailer/film path.

### 2. DropBox Intake & Direct Assignment
- Files dropped or attached in the chat land in `<project>/references/dropbox/` (`director_chat.attach`) and are listed in every turn's context.
- `core.visual_references.ingest_user_reference` binds user references to Story Atom nodes with `bypass_generation: True`.

### 3. Name Tagging Doctrine
- `core.visual_references.render_name_label` uses FFmpeg to burn `'<CharacterName>'` top-right (`box=1:boxcolor=white:boxborderw=14:x=w-tw-34:y=34`) onto a `.tag-<slug>.png` copy. Original uploads are never modified.
- Generated cast sheets append: `, top right corner, black text, written in apostrophes, '<Name>', with white background label`.

### 4. Audio Driving Source, Bar Slicing & Waveform Sync
- `pipeline/media/audio_sync.py`: `register_master_audio` (track A1), `auto_slice_timeline_audio` (BPM and bar slicing into 30s blocks), and FFT onset fingerprinting with cross-correlation (`compute_audio_fingerprint`, `best_lag`, `nearest_peak`).

### 5. 30-Second Timestamped Composite Clips
- `pipeline/media/composite_prompt.py` (`compile_30s_composite_prompts`) aggregates beats into 30-second blocks formatted as `[00:00-00:08] SCENE: ... TRANSITION: ... [loc_...png] [cast_...tag-name.png]` with per-window reference budgets.

### 6. Video Inspection, Surgical Edits & Dialogue Review
- **Inspection**: `pipeline/media/video_review.py::inspect_video_for_edit` samples timestamped stills under `review/` so the multimodal director can pick exact seconds and the surface to change.
- **Surgical edit**: `pipeline/media/clip_edit.py` — `plan_edit_segment` adds 0.5s handles, `cut_segment` crops, Seedance 2.5 (`seedance_2_5`, video-to-video) re-renders only the piece, `splice_segment` reinserts it and preserves track A1. From the chat, edits are planned (dry run) until the creator approves spending.
- **Dialogue**: `video_review.review_dialogue` transcribes with a local Whisper model (`faster-whisper` or `openai-whisper`) and checks each scripted line word for word. Without Whisper installed it reports that instead of passing.

---

## Model Routes (source of truth: `pipeline/media/higgsfield_routes.py`)

The Settings › Media page reads this table directly, so the UI shows what actually runs.

| Route | Primary | Fallback | Notes |
| :--- | :--- | :--- | :--- |
| `base_image_edit` — cast portraits & variants | GPT Image 2.5, Flare variant (`gpt_image_2_5`, variant `flare`) | Nano Banana 2 Lite (`nano_banana_2_lite`) | Image references required; tagging suffix enforced |
| `initial_image` — props, locations, new images | Higgsfield Soul 2.0 (`text2image_soul_v2`) | Z Image (`z_image`) | |
| `video` | Seedance 2.5 (`seedance_2_5`) | Grok Video 1.5 (`grok_video_v15`) | 480p, standard bitrate |
| Comic pages | not wired | — | No comic-page route exists yet |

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
