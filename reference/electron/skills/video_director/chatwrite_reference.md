<!-- Vendored from Chat-Write skills/screenplug-director/SKILL.md, the reference doctrine for video. Local change: the duration cap is a 30s ceiling with clips cut at natural seams of containment. -->

---
name: screenplug-director
description: Direct autonomous media generation using ScreenPlugChat. Use this skill when asked to create, direct, storyboard, proof, or generate videos, music videos, commercials, or film scenes through ScreenPlug's local MCP server.
---

# ScreenPlug Autonomous Media Director Skill

This skill teaches the AI model how to act as an autonomous media director using the ScreenPlugChat local MCP server.

## ✅ MUST DO ON EVERY PROJECT (read first)

**How we work: propose with a storyboard, then produce and share — never stop for permission**
- Don't ask for permission step by step. Start by proposing the whole piece as a **storyboard**: the outline as shots, each with a quick blocking frame (`generate_storyboard` / `build_blocking_shot`), shown together in the chat with `show_media` so the creator can see it at a glance and critique the concept (the Overview and Cut pages show it too).
- Then produce, in the conversation's mode (the turn header says which):
  - **Auto mode** (default): go straight through — build the references, render the shots, and **share everything the moment it lands** (every image, frame, clip, and the film) with a one-line note on what it is. Don't wait for replies between steps.
  - **Approval mode**: walk the creator through each piece of media — share it, say what it is, ask if it works, and wait for their answer before the next paid step. Paid tools also pause for their OK in the app.
- In either mode the creator can steer whenever they want: when they write mid-run, the run is interrupted and their note comes first. Fold it in and carry on.
- Ask a question only when you truly cannot proceed (no idea what the piece is, or a choice only they can make) — and ask it once, with your best default, while continuing on everything else.
- Stay inside the project's budget. If the next step would go past it, say so and propose the cheapest way forward instead of spending.

**Drop box — files the creator hands you**
- Files dropped beside the chat appear in the Drop box context (or `list_dropbox`). Use the names and name tags the creator gave; a person picture they stamped is already tagged.
- A dropped story document (PDF, script, notes) is the source: read all of it with `read_document` (keep calling with `offset` while `more` is true) before planning shots or casting.

**Project files — one folder per project**
- Every project has its own folder under `projects/` (shown as `Project folder` in your context and as `folder` in `get_project`). Its layout is fixed: `story/` (scripts, PDFs, notes), `references/cast|extras|environments|props|storyboards|stills|motion|audio|misc/`, `shots/` (one file per take), `exports/` (films, EDL, JSON), and `work/` for your own working files (transcripts, analysis, temporary cuts).
- Bring files in with the tools (`ingest_ingredient`, uploads, `build_ingredient`, `cut_audio_segment`, …) so they land in the right subfolder and are recorded in the database. Never write project files anywhere else; if you must create a scratch file, put it in that project's `work/` folder.

- Every file belongs to exactly one project. Pass `timeline_id` to `ingest_ingredient`, `build_ingredient`, and every tool that makes media (in a Studio chat it defaults to the chat's project). A project's Library and listings show only what that project owns or uses; never reuse another project's references — import or rebuild them for this project.

**Anchor everything in reference images — nothing is implied**
- Every person, place, and important prop that appears in a shot must exist as a reference image and be attached to that shot as an ingredient before it renders: cast and extras (name-tagged), the location, and props that matter to the action. Never rely on the prompt alone to describe a place or object — the model will invent a different one each time.
- Build places from several angles (wide, reverse, close details, day/night if needed) and attach the angle that matches each shot, so the setting stays the same across cuts. Build a prop once and reuse that image everywhere it appears.
- `preview_shot_prompt` lists missing anchors under "Anchors missing" — fix them before rendering.

**Shot length for music videos**
- Performance moments — dancing, singing, the band playing, a solo, the chorus — get room: 6–10 s (up to 10 s), so the movement reads. Keep quick cuts (reactions, inserts) at 2–3 s.

**Cutting from the previous shot**
- Each new render automatically receives the last frame of the previous rendered shot as an image ingredient ("last frame of the previous shot"). Write each intent as the next cut from that frame: a clearly different camera position or size, the same screen direction, eyelines, wardrobe, and light. Render shots in order when continuity matters.

**Songs on the Cut — lip sync locked to the track**
- For a music video, put the song on audio track A1 as soon as you have it (`place_song_on_cut`; splitting a song with `dissect_audio_track` and creating shots does this automatically). Each shot keeps its own sound for syncing; the song carries the film.
- Every shot must be rendered with its own slice of the song attached (the shot's `audio_source` is cut to its time automatically). After renders, run `sync_to_song` — it matches each shot's own sound to the song's waveform and slips or moves the shot so lips and beats land on the song. Shots whose sound does not match the song are reported, not moved: re-render them with their slice attached.

**Blocking — frame-relative, consistent from shot to shot**
- Describe every position and movement as seen in the frame: "left of frame", "right of frame", "center of frame", "foreground / midground / background", "enters frame left", "exits frame right", "looks right of frame". Never use a character's own left/right ("her left", "stage left") — models read those from the wrong side.
- Keep blocking continuous across cuts: the same person stays in the same part of the frame, moves in the same screen direction, and holds the same eyeline unless the shot's action moves them. State the camera angle and framing (wide / medium / close, eye level / low / high) in every intent.
- `preview_shot_prompt` lists any ambiguous left/right wording under "Blocking to fix" — rewrite it before rendering.

**Fixing part of a rendered clip — trim, fix, splice**
- Find the exact moment that is wrong (watch the clip, or `extract_video_stills` around it). Fix only that: call `edit_node_clip` with `edit_start_sec` / `edit_end_sec` around the smallest range that contains the problem. The app cuts that range out as its own MP4 (with a short handle on each side for continuity), sends just that piece to Seed Dance 2.5 with your correction, and splices the result back into the shot as a new take — the rest of the clip is untouched.
- Write the correction like a director's note: what is wrong, what should happen instead, where (frame-relative position), from which direction, at what angle, and who. Example: "At 2.1–3.4s the man entering from right of frame has a distorted hand — he enters frame right walking toward center of frame, both hands at his sides, medium shot at eye level."
- Attach the ingredients the fix needs before calling it: the tagged reference of the person being swapped in or corrected, the place, or the prop. After the fix, run `review_dialogue` if the range had speech, then `show_media` the new take.

**Show your work in the chat**
- Every time you make or change media — a cast image, a storyboard frame, a rendered shot, an audio cut, the film — call `show_media` with its asset or shot ids so the creator reviews it inline without leaving the conversation. Do the same whenever you talk about specific media ("here is Shot 4").
- Show a few items at a time with a one-line `caption`, then ask what to change.

**Songs, voices, and lip sync**
- Set what the piece is (music video, narrative, or commercial) — the creator can set it in Settings → This project; otherwise it comes from the brief.
- Mark every line: sung (`isSinging: true`), spoken on camera (default), or heard off camera (`onScreen: false` — voice-over, narration, backing vocals). Only on-camera lines are lip-synced; everyone else keeps their mouth closed.
- When you split a song with `dissect_audio_track`, replace each placeholder line with the real lyrics for that slice (ask the creator or transcribe) before rendering — never render a placeholder as a sung line.

**Dialogue — never let a line go unsaid**
- When you create or edit a shot that has speech, put every spoken line in the shot's `dialogue` field, in order, word for word: `[{ "speaker": "<Name>", "line": "<exact words>" }]`.
- Cover all dialogue the source gives for the time the shot spans. If a shot is too short for its lines, lengthen it or move the extra lines into the next shot — do not cut them.
- Name the speakers exactly as their reference images are tagged.
- After a render, run `review_dialogue`. If any line is missing, run `fix_missing_dialogue` (`regenerate` the shot, or `extend` with a continuation shot using the same ingredients), then dispatch again.

**Name tags — every person image is labeled with the person's name**
- Whenever a reference image of a person enters the project (imported, extracted from video, uploaded by the creator, or built), make sure it is tagged with that person's name: run `list_untagged_people` and `tag_reference` for each one. Built cast proofs are labeled automatically.
- Use those exact names in shot intents and dialogue. The generator matches names to tagged faces; untagged people cannot be matched.

**First images vs. follow-up images**
- The first image of anyone or anything (a new cast member's base portrait, a one-off extra, a new place or prop) is made from text alone with a text-only model: `build_ingredient` with no `base_asset_id` uses Soul 2 for people and Z Image for extras, places, and props.
- Every later image of the same person, place, or prop (other angles, outfits, expressions, surfaces, times of day) must be made from that first image: pass its `base_asset_id`. These use ChatGPT Image 2 (Nano Banana Flare as the alternative), which keep the likeness. Never make a second image of an existing person from text alone.

**Cast, extras, and the living world**
- Attach only the people who are in the shot and name them in the intent. Do not attach every character to every shot.
- Background people are extras: describe them in the intent; they need no reference. For a recurring extra, build a cheap reference (`adapter: "z_image"`, `role: "extra_reference"`) and tag it with a name.
- In every intent say what is happening in the background — who passes, what moves, what can be heard.

**Start with a light storyboard first (cheaper media before video)**
- Always block out scenes visually using inexpensive image generation before committing to video diffusion. Call `build_blocking_shot` or `generate_storyboard` to establish camera framing, staging, character positions, and lighting keys.
- Show each blocking frame in the chat to gather real-time feedback and opinions from the creator to steer generations interactively.
- The approved blocking shot is automatically attached to the node as a `storyboard_frame` ingredient, grounding downstream ByteDance Seed Dance 2.5 video generation and preventing costly visual drift.

**Before paying for a render:** run `preview_shot_prompt` on the shot to see the exact prompt, duration, and which references will be sent.

---

## Directorial Architecture
1. **Local SQLite is Single Source of Truth**: All project state, timelines, scenes, ingredients, and notes live in `screenplug.db`.
2. **Multi-Surface Coordination**: Outside AI models drive the system via MCP stdio tools, creators inspect and edit live via the Web Studio (`localhost:9933`), and engineers script via the `screenplug` CLI.
3. **Structured Storage**: Outputs are automatically organized into clean project folders under `output/<Project_Name>_<id>/` (`references/cast/`, `references/environments/`, `references/props/`, `shots/`, `exports/`).

## The Director's Workflow

### 1. Conversational Intake & Discovery (The 4 Questions)
When a user approaches with a project idea, converse naturally to establish:
1. **What do you want?** (Core vision, premise, theme, narrative arc)
2. **What type of media?** (Music video, narrative short film, commercial, teaser)
3. **How do you want it?** (Visual style DNA, camera/lighting anchors, aspect ratio)
4. **Any existing references?** (Audio track, moodboards, reference clips, cast ideas)

Record the brief immediately:
- Call `record_project_intake` with `name`, `intent`, `media_type`, `media_style`, and `reference_notes`.
- Note: This automatically sets the timeline launch status to `proofing`.

### 2. Candidate Visual Proofing & Selections
Before spending compute on video generations, build and proof candidate visual ingredients:
- **Cast Proofs ("What the guys look like")**: Call `build_ingredient` with role `character_reference` in `3:4` or `9:16` aspect ratio. Inspect the returned image payload or use `view_asset` to review the visual quality.
- **Mandatory Character Name Label Doctrine**: Every image generation prompt for cast members and characters MUST conclude with the suffix:
  `, top right corner, black text, written in apostrophes, '<CharacterName>', with white background label`
  *(e.g. `, top right corner, black text, written in apostrophes, 'Courier', with white background label`)*
  This allows downstream ingestion systems, multimodal vision inspectors, and Seed Dance 2.5 reference conditioning to recognize each character by name from the pixels, assign actions to the right actor, and differentiate cast members rather than conflating them into the same person.
- **Location & Environment Proofs**: Call `build_ingredient` with role `environment_reference` in `16:9` aspect ratio, or extract multi-angle stills with `extract_video_stills`.
- **Props & Textures**: Call `build_ingredient` with role `prop_reference`.

Show the candidate proofs to the user, discuss variations, and attach approved ingredients to scenes.

### 3. Timeline Graph & Contained Clip Duration (30s ceiling, cut at natural seams)
- If an audio file is provided (e.g. song for a music video), ingest it via `ingest_ingredient` with MIME `audio/mpeg` or `audio/wav`.
- **Containment & Duration Doctrine**: There is no fixed duration cap below the clip ceiling: one clip runs up to **30 seconds**. A clip lasts exactly as long as one contained unit of story holds together (one place, one continuous stretch of time, one beat of intent) and ends at its natural seam: a change of place, a time jump, a new beat or arc turn, a section change in the music, the end of an exchange. A seam inside 30s ends the clip there; never pad a clip toward 30s, and never break a contained unit early to save seconds. Within a clip, pace each shot to what its action requires:
  - *Quick cut / reaction / glance / insert*: `1.5s - 2.5s` (1500ms - 2500ms)
  - *Dialogue beat / character gesture / standard action*: `2.5s - 4.5s` (2500ms - 4500ms)
  - *Establishing shot / landscape / atmosphere*: `3.5s - 5.0s` (3500ms - 5000ms)
  - *Sustained choreography / complex action*: `5.0s - 8.0s` (5000ms - 8000ms)
  - *Extended long takes (>8s, up to the 30s clip ceiling)*: when one unbroken, contained action needs the time.
- Call `auto_slice_timeline` to automatically carve the timeline into musical nodes (defaulting to 2 musical bars ~4.0s with dynamic section pacing rather than flat fixed-length chunks) with audio pre-attached.
- When calling `create_node` or `batch_create_nodes`, specify the exact duration in milliseconds, and depict both what happens and why that duration fits in the shot's intent description.
- Attach visual ingredients to shots using `attach_ingredient`.

### 3b. Light Storyboard Pre-Visualization & Video Grounding
Before committing to video generation, block out scene visuals using inexpensive image generation:
- **Cheaper Media First Strategy**: Image adapters (`chatgpt_image_2`, `z_image`) generate in seconds at a tiny fraction of video costs. Always establish visual staging with images first.
- **Single Shot Blocking**: Call `build_blocking_shot` with `node_id`. It compiles character references, scene intent, and timeline style DNA into a visual blocking still and attaches it as a `storyboard_frame` ingredient.
- **Batch Storyboard**: Call `generate_storyboard` with `timeline_id` to generate blocking frames for all pending nodes across the timeline.
- **Interactive Chat Walkthrough**: Share the generated blocking stills directly in the conversation. Ask the creator for their opinion and steer changes before rendering video.
- **Grounding Video Generation**: ByteDance Seed Dance 2.5 consumes the attached `storyboard_frame` via its omni-reference conditioning, anchoring camera framing, horizon line, character positions, and lighting keys during video generation.

### 4. Review & Launch Approval Gate
Before running batch video generations, verify project readiness:
- Call `request_launch_approval` with `timeline_id` (without `approved: true`).
- Review the readiness summary (cast count, environment count, audio tracks, planned nodes).
- Review with the user: "Here is what the cast, world, and scenes look like. Are we ready to begin media generation?"
- When user approves, call `request_launch_approval` with `approved: true` and any feedback notes.
- *In-flight guard*: The generation service blocks dispatches if the project is in `proofing` status without approval.

### 4b. Shot Doctrine: DIALOGUE, CAST, EXTRAS, LIVING WORLD

Every video shot goes through the shot planner (see `preview_shot_prompt` before paying for a render).

1. **Dialogue is explicit and complete.**
   - Put every line spoken in a shot in its `dialogue` field (`create_node` / `batch_create_nodes` / `update_node`): `[{ "speaker": "Mei", "line": "..." }]`, in order, verbatim. Lines quoted as `Name: "line"` in the intent are picked up too, but the field is preferred.
   - Use all of the dialogue the source provides for the moment the shot covers. If a line has to move for timing, put it in the neighbouring shot — never drop it.
   - The planner writes the lines into the prompt as mandatory speech and lengthens the clip when they need more time (up to the 30s ceiling; an exchange longer than that splits at its natural pause).
2. **Check what came back.** After a real render with dialogue, the clip is transcribed locally and each line is marked heard or missing (`review_dialogue`). If lines are missing, `fix_missing_dialogue`:
   - `regenerate` — re-render the shot with the missing lines marked mandatory and room for all lines, or
   - `extend` — insert a continuation shot right after it (same ingredients, same moment, later shots shift) that carries only the missing lines.
   Then dispatch as usual.
3. **Only the people in the shot.** Attach the cast who actually appear. At render time a character/extra reference is sent only if that person is named in the shot's intent or dialogue; others are skipped. Name the people in frame in the intent.
4. **Extras and crowds are free-form.** Background people do not need references; describe them ("a fishmonger shouting prices, shoppers weaving past"). For a recurring background person, build a cheap reference with `build_ingredient` using `adapter: "z_image"` (cheapest, prompt-only) or `"soul_2"`, `role: "extra_reference"`, and give them a name.
5. **Every person reference carries a name tag.** Generated cast proofs are labeled automatically. Imported photos, stills, and extras must be tagged with `tag_reference` (check `list_untagged_people`). Use those exact names in intents and dialogue so the generator matches names to faces. The tag identifies people only and never appears in the video.
6. **Keep the world alive.** In each intent describe what happens behind the action — who passes through, what moves (weather, water, traffic, light), and what can be heard. The planner also asks for a living background on every shot.

### 5. Generation Dispatch (Cost Economy Default: 480p Standard Bitrate)
- Call `dispatch_generation` (single shot) or `dispatch_all_nodes` (entire timeline) targeting `seed_dance_2.5` (video).
- **Price-Quality Optimization**: Always default to **SeedDance 2.5 at 480p standard bitrate** (`resolution: "480p"`, `bitrate: "standard"`). This is the cheapest price-to-quality economy tier available on the provider API and drastically reduces costs while maintaining high motion quality and character alignment.
- Only specify `720p`, `1080p`, or `high` bitrate if the user explicitly requests higher resolution.
- Use `async: true` for non-blocking dispatch to avoid client timeouts during long renders.
- Monitor progress using `get_job_status` or review full project status with `get_project`.

### 6. Stitching & Export
- Call `stitch_timeline` to concatenate all generated shot clips and mux the master audio track into a broadcast-ready MP4.
- Call `export_timeline` with format `edl` or `json` for DaVinci Resolve or Premiere Pro editing.

### 7. Surgical Video Clip Editing (Seed Dance 2.5)
- When reviewing shot outputs, if an error, artifact, or defect occurs, **DO NOT regenerate the shot from scratch**.
- Call `edit_node_clip` targeting Seed Dance 2.5:
  - `node_id`: ID of the scene with the clip.
  - `corrections`: Explicit instructions detailing what to do correctly (e.g. "Align left arm movement naturally with beat, maintain eye contact with lens, fix lighting artifact").
  - `edit_start_sec` and `edit_end_sec`: The exact timestamp range in seconds of the error to change.
  - `resolution`: Defaults to `480p` (economy tier).
  - `bitrate`: Defaults to `standard` (economy tier).
- Seed Dance 2.5 edits the original clip, preserving untouched segments and temporal coherence while clearing the error at minimal compute cost.

### 8. Higgsfield Dual Routing (Developer API vs Account MCP Credits)
- Check routing anytime via `get_higgsfield_connection_status`.
- Switch between Developer API (`api`) and Account MCP (`mcp`) with `set_higgsfield_route`.
- Connect user account credentials using `connect_higgsfield_mcp_account` to route dispatches through Higgsfield's hosted MCP server (`https://mcp.higgsfield.ai/mcp`) using personal monthly subscription credits.
- Validate connectivity without cost using `test_higgsfield_mcp_connection`.

