# Lucidboard Video/Storyboard Editor — Comprehensive Audit Report

**Date:** 2026-03-14
**Auditor:** Claude (Opus 4.6)
**Benchmark:** Kapwing, CapCut, Descript, Clipchamp, Canva Video, Veed.io, RunwayML, Adobe Express, InVideo

---

## 1. Current Capabilities Summary

### Architecture
- **Stack:** React 19 + TypeScript + Zustand + TailwindCSS + Next.js (client), FastAPI + ffmpeg (server)
- **Formats:** `storyboard` (16:9 images), `comic` (3:4 images + dialogue), `video` (16:9 images + video + dialogue + sound)
- **State:** Zustand store (`store.ts`), not persisted client-side — all saves go to server via REST

### Timeline & Clips (`Timeline.tsx`, `TimelineClip.tsx`, `Playhead.tsx`)
- Horizontal scrollable clip track grouped by Scene/Page with dividers
- MiniMap with proportional overview, viewport overlay, and playhead indicator
- Per-clip trim handles (left/right drag, 1–15s range) with visual trim overlays
- Clip width proportional to duration (50px/sec, min 50px, max 750px)
- Insert zones between clips with + button to add frames
- Delete frames from timeline
- Click-to-jump on minimap
- Green/cyan visual states for selection, generation, and completion

### Playback (`PlaybackControls.tsx`, `ImageViewer.tsx`, `PreviewPlayer.tsx`)
- Play/Pause/Stop via `requestAnimationFrame` loop
- Loop modes: none, clip, all
- Current time display (M:S.Ds)
- Draggable playhead with click-to-seek on timeline track
- Auto-scroll timeline to keep playhead visible
- Auto-select card under playhead during playback
- Video sync enforcement (seeks if drift > 0.3s, enforces trimmed duration)
- Fullscreen slideshow preview (PreviewPlayer) with filmstrip scrubber and speed control (1s/2s/3s/5s per frame)
- Volume control + mute on individual video clips

### Content Editing (`PromptEditor.tsx`, `DetailPanel.tsx`)
- Editable fields: image prompt, video prompt, sound prompt, dialogue, duration
- 800ms debounce auto-save to server
- Read-only metadata: camera type, location, characters, beat
- Split-pane detail panel (draggable divider)

### Generation (`Toolbar.tsx`, `ImageViewer.tsx`, `InsertFrameModal.tsx`)
- Per-frame image generation (Flux 2 Pro)
- Per-frame video generation (Runway/Pika)
- Bulk "Generate All" images (parallel) and "Generate All Videos" (max 5 concurrent)
- AI bridge prompt generation for inserted frames (uses prev/next context + user direction)
- Extend video modal (3–10s, with direction prompt)
- Per-card generation status tracking (idle/generating/complete/error)

### Export (`export-view.tsx`, `export_service.py`)
- **Formats:** PNG ZIP, JPEG ZIP, animated WebP, PDF, MP4 (stitched), MP4 ZIP (individual clips)
- **MP4 stitching:** trimmed clips concatenated via ffmpeg, still-image fallback for frames without video, H.264/YUV420p/24fps, +faststart
- Basic export UI with format selection and download

### Onboarding (`StoryboardTutorial.tsx`)
- 5-step guided tutorial with SVG mask overlay
- localStorage persistence for "seen" state

### Keyboard Shortcuts (hardcoded in `Lucidboard.tsx`)
- `Arrow Left/Up` — previous card
- `Arrow Right/Down` — next card
- `Space` — toggle preview player
- `Enter` — generate/insert (in modals)
- `Escape` — close modals

---

## 2. Feature Gap Analysis

### 2.1 Timeline & Editing

| Feature | Lucidboard | Industry Standard | Gap |
|---------|-----------|-------------------|-----|
| Trim clips | Drag handles, 1–15s | Drag handles + keyboard + numeric input | Minor |
| Split clips | Not supported | Click-to-split at playhead | **Major** |
| Reorder clips | Not supported | Drag-and-drop reorder | **Major** |
| Transitions | Not supported | Fade, dissolve, wipe, slide (10+ types) | **Major** |
| Snapping | Not supported | Snap to beat, marker, clip edge | Moderate |
| Multi-select | Not supported | Shift/Ctrl-click, range select | Moderate |
| Ripple/roll edits | Not supported | Ripple delete, roll trim | Moderate |
| Markers/bookmarks | Not supported | Named markers on timeline | Minor |
| Zoom in/out timeline | Not supported | Pinch/scroll zoom, fit-to-window | **Major** |
| Copy/paste clips | Not supported | Duplicate, copy+paste between scenes | Moderate |

### 2.2 Playback

| Feature | Lucidboard | Industry Standard | Gap |
|---------|-----------|-------------------|-----|
| Play/Pause/Stop | Yes | Yes | None |
| Scrubbing | Playhead drag only | Frame-accurate scrub with video preview | Moderate |
| Speed control | Preview only (1–5s/frame) | 0.25x–4x continuous speed | **Major** |
| Frame stepping | Not supported | Frame-by-frame forward/back (`,` / `.`) | Moderate |
| Preview quality | Full resolution only | Low/Medium/Full preview quality toggle | Minor |
| Picture-in-picture | Not supported | PiP mode for multitasking | Minor |
| Real-time video preview | Slideshow only | Continuous video playback across cuts | **Major** |

### 2.3 Media Management

| Feature | Lucidboard | Industry Standard | Gap |
|---------|-----------|-------------------|-----|
| Import media | AI-generated only | Upload video/image/audio files | **Major** |
| Replace media | Re-generate only | Upload replacement, swap clips | Moderate |
| Media library | Not supported | Project asset panel, stock media | **Major** |
| Multiple layers/tracks | Single track only | Video + overlay + audio + text tracks | **Critical** |
| Audio tracks | Backend-only (TTS prompt) | Visual waveform editor, multi-track mixing | **Critical** |
| Asset thumbnails | Image only | Video thumbnails with hover preview | Minor |

### 2.4 Effects & Filters

| Feature | Lucidboard | Industry Standard | Gap |
|---------|-----------|-------------------|-----|
| Color grading | Not supported | Brightness, contrast, saturation, curves | **Major** |
| Filters/presets | Not supported | Instagram-style filters, LUTs | Moderate |
| Text overlays/titles | Not supported | Customizable text, fonts, animations | **Critical** |
| Motion graphics | Not supported | Lower thirds, intros/outros, templates | Moderate |
| Ken Burns (pan/zoom) | Not supported | Slow pan/zoom on stills | Moderate |
| Background removal | Not supported | AI-powered green screen | Minor |
| Stickers/emojis | Not supported | Animated overlays | Minor |
| Speed ramping | Not supported | Variable speed within clip (CapCut, Kapwing) | Moderate |

### 2.5 Export

| Feature | Lucidboard | Industry Standard | Gap |
|---------|-----------|-------------------|-----|
| Format selection | 6 formats | 5–10 formats | Good |
| Resolution options | Fixed (source) | 480p/720p/1080p/4K | **Major** |
| Quality/bitrate control | Fixed | Low/Medium/High, custom bitrate | **Major** |
| FPS control | Fixed 24fps | 24/30/60 fps | Moderate |
| Aspect ratio presets | Fixed per format | 16:9, 9:16, 1:1, 4:5, 21:9 | **Major** |
| Watermark | None | Custom watermark overlay | Minor |
| Subtitle burn-in | Not supported | SRT/VTT overlay or burn-in | Moderate |
| Background music | Not supported | Add audio track to export | **Major** |
| Export presets | Not supported | YouTube, Instagram, TikTok presets | Moderate |
| Progress indicator | Basic | Detailed progress with ETA | Minor |
| Batch/scheduled export | Not supported | Queue multiple exports | Minor |

### 2.6 Collaboration

| Feature | Lucidboard | Industry Standard | Gap |
|---------|-----------|-------------------|-----|
| Real-time co-editing | Not supported | Live cursors, presence (Canva, Kapwing) | Moderate |
| Comments/annotations | Not supported | Per-frame comments, @mentions | **Major** |
| Version history | Not supported | Named versions, rollback | **Major** |
| Share/review links | Not supported | View-only links, password-protected | Moderate |
| Permissions | Not supported | Owner/editor/viewer roles | Minor |
| Approval workflow | Not supported | Request review, approve/reject | Minor |

### 2.7 AI Features

| Feature | Lucidboard | Industry Standard | Gap |
|---------|-----------|-------------------|-----|
| AI image generation | Flux 2 Pro (strong) | Various models | Good |
| AI video generation | Runway/Pika (strong) | Gen-2, Sora | Good |
| AI bridge prompts | Yes (unique feature) | Not common | **Advantage** |
| Auto-captions/subtitles | Not supported | Whisper-based auto-transcription (Descript, Kapwing, Veed) | **Major** |
| Scene detection | Not supported | Auto-split by scene change | Moderate |
| AI upscaling | Not supported | 2x/4x super-resolution | Moderate |
| Style transfer | Not supported | Apply reference style across frames | Moderate |
| Smart crop/reframe | Not supported | Auto-reframe for aspect ratios (Adobe) | Moderate |
| AI audio generation | Sound prompt only | Full AI soundtrack/SFX generation | Minor |
| Remove silence | Not supported | Auto-detect and remove dead air (Descript) | Minor |
| AI script-to-video | Backend pipeline (strong) | Growing category | Good |

### 2.8 UX Polish

| Feature | Lucidboard | Industry Standard | Gap |
|---------|-----------|-------------------|-----|
| Keyboard shortcuts | 5 shortcuts (arrows, space, enter, esc) | 30+ shortcuts, customizable | **Major** |
| Undo/Redo | Not supported | Cmd+Z/Cmd+Shift+Z with full history | **Critical** |
| Autosave | Field-level debounce (800ms) | Full project autosave | Good |
| Responsive design | Basic responsive | Fully responsive + mobile editing | Moderate |
| Drag-and-drop | Not supported | Drag media onto timeline, reorder clips | **Major** |
| Right-click context menu | Not supported | Per-clip context actions | Moderate |
| Search/filter clips | Not supported | Search by prompt, filter by status | Minor |
| Loading states | Per-card status only | Skeleton screens, global progress | Minor |
| Error recovery | Manual re-generate only | Auto-retry, queue management | Moderate |
| Accessibility | Not addressed | ARIA labels, keyboard nav, screen reader | Moderate |

---

## 3. Prioritized Improvement List

### Tier 1 — Critical (High Impact, Core Missing Functionality)

| # | Feature | Impact | Effort | Implementation Notes |
|---|---------|--------|--------|---------------------|
| 1 | **Undo/Redo system** | Very High | Medium | Implement a command pattern or Zustand middleware (`zustand/middleware` has `temporal` for undo). Track card mutations (add, delete, edit, reorder, trim). Store last 50 actions. Wire to `Cmd+Z` / `Cmd+Shift+Z`. |
| 2 | **Drag-and-drop reorder** | Very High | Medium | Use `@dnd-kit/sortable` on `TimelineClip` components. On drop, reorder `lucidboardCards` array and PATCH new order to server. Add visual drop indicators between clips. |
| 3 | **Multi-track timeline** | High | High | Add a `tracks` concept to state: primary video track + overlay track + text track + audio track. Render stacked rows in Timeline. Each track has independent clips. This is the biggest architectural change but unlocks text overlays, background music, and layered composition. |
| 4 | **Text overlay/titles** | High | Medium | Add a text layer system. Render editable `<div contenteditable>` over the image viewer. Store as typed overlay objects (`{ text, position, font, size, color, startTime, endTime }`). Burn into export via ffmpeg `drawtext` filter. |
| 5 | **Resolution & quality export settings** | High | Low | Add resolution dropdown (480p/720p/1080p/4K) and quality slider to export view. Pass to `export_service.py` as ffmpeg `-s` and `-crf` params. Quick backend change. |

### Tier 2 — High Priority (Significant UX Improvement)

| # | Feature | Impact | Effort | Implementation Notes |
|---|---------|--------|--------|---------------------|
| 6 | **Timeline zoom** | High | Low | Add a zoom slider (0.5x–4x) that scales the `50px/sec` base width. Update minimap viewport calculation. Keyboard: `Cmd+Plus`/`Cmd+Minus`. |
| 7 | **Playback speed control** | High | Low | Replace preview-only speed with continuous speed dropdown (0.25x–4x) on `PlaybackControls`. Multiply RAF delta by speed factor in tick function. |
| 8 | **Keyboard shortcuts expansion** | High | Low | Add: `J/K/L` (reverse/pause/forward), `Cmd+Z/Shift+Cmd+Z` (undo/redo), `Delete/Backspace` (delete clip), `Cmd+D` (duplicate), `[/]` (trim in/out), `Cmd+S` (force save all). Show shortcut hints in tooltips. Add `?` to show shortcut cheat sheet modal. |
| 9 | **Transitions between clips** | High | High | Add transition objects stored between cards: `{ type: 'fade'|'dissolve'|'wipe', duration: number }`. Render as small diamond/icon between clips in timeline. Apply in export via ffmpeg `xfade` filter. Preview via CSS transitions in slideshow mode. |
| 10 | **Comments/annotations** | Medium | Medium | Add `comments: Comment[]` to each card. Render as sidebar or popover on frame. Store via new API endpoint. Show comment count badge on timeline clips. |
| 11 | **Version history** | Medium | Medium | Snapshot project state on significant actions (bulk generate, reorder, etc.). Store as named versions server-side. Add version panel to restore previous states. |
| 12 | **Aspect ratio presets for export** | Medium | Low | Add preset buttons: 16:9, 9:16, 1:1, 4:5. Apply letterboxing/cropping via ffmpeg `-vf "scale=...,pad=..."` in export. |

### Tier 3 — Medium Priority (Competitive Parity)

| # | Feature | Impact | Effort | Implementation Notes |
|---|---------|--------|--------|---------------------|
| 13 | **Media import (upload)** | Medium | Medium | Allow uploading images/video to replace AI-generated content. Add upload dropzone to ImageViewer "no image" state and to timeline. Store via existing Supabase storage. |
| 14 | **Auto-captions/subtitles** | Medium | Medium | Use Whisper (server-side) to transcribe generated audio. Render as timed text overlay. Export as SRT or burn-in via ffmpeg `subtitles` filter. |
| 15 | **Split clip at playhead** | Medium | Medium | Add split button/shortcut (`S`). At current playhead time, split selected card into two cards with adjusted durations and prompts. POST to create new frame. |
| 16 | **Frame stepping** | Medium | Low | Add `,` and `.` shortcuts to step to prev/next frame boundary. Update `playbackTimeSec` to exact frame start time. |
| 17 | **Color grading / filters** | Medium | Medium | Add CSS filter controls (brightness, contrast, saturation, hue-rotate) per card. Store as filter metadata. Apply in export via ffmpeg `eq`/`hue` filters. |
| 18 | **Right-click context menu** | Medium | Low | Use Radix `ContextMenu` on timeline clips. Actions: Duplicate, Delete, Split, Set Duration, Copy Prompt, Generate Image/Video. |
| 19 | **Export platform presets** | Medium | Low | Add "YouTube", "Instagram Reel", "TikTok", "LinkedIn" buttons that auto-set resolution + aspect ratio + recommended bitrate. |
| 20 | **Ken Burns effect on stills** | Medium | Medium | Add pan/zoom animation config per still-image card. Apply via ffmpeg `zoompan` filter in export. Preview via CSS `transform` animation in viewer. |

### Tier 4 — Lower Priority (Nice-to-Have / Differentiators)

| # | Feature | Impact | Effort | Implementation Notes |
|---|---------|--------|--------|---------------------|
| 21 | **Background music / audio track** | Medium | High | Upload or select audio file for background. Visual waveform in dedicated audio track row. Mix into export via ffmpeg `amix`/`amerge`. Volume ducking during dialogue. |
| 22 | **Real-time collaboration** | Medium | Very High | WebSocket-based presence and operational transforms. Cursor positions, selection sync, conflict resolution. Major infrastructure addition. |
| 23 | **AI auto-edit** | Medium | High | Analyze all frames for pacing, suggest duration adjustments, auto-trim, recommend transitions. Use LLM to evaluate visual flow. |
| 24 | **AI upscaling** | Low | Medium | Integrate Real-ESRGAN or similar. Add "Upscale" button per frame. Queue-based processing. |
| 25 | **Smart reframe** | Low | Medium | Auto-detect subject position, generate multiple aspect ratio crops. Use face/object detection model. |
| 26 | **Offline editing** | Low | Very High | Service worker + IndexedDB caching. Queue mutations for sync. Major architecture change. |

---

## 4. Quick Wins (< 1 day effort each, high UX impact)

### 4.1 Timeline Zoom (2–4 hours)
Add a zoom slider to the timeline toolbar. Multiply the base `50px/sec` clip width by a zoom factor (0.5x to 4x). Update the minimap viewport calculation proportionally. Bind `Cmd+Plus` / `Cmd+Minus`.

**Files:** `Timeline.tsx`, `TimelineClip.tsx`

### 4.2 Playback Speed Control (1–2 hours)
Add a speed selector dropdown (0.25x, 0.5x, 1x, 1.5x, 2x, 4x) to `PlaybackControls.tsx`. In the RAF tick function, multiply the delta by the selected speed. Store `playbackSpeed` in Zustand.

**Files:** `PlaybackControls.tsx`, `store.ts`

### 4.3 Frame Step Shortcuts (1 hour)
Add `,` and `.` keyboard handlers in `Lucidboard.tsx` to step backward/forward one frame. Calculate frame boundary times from card durations and set `playbackTimeSec` accordingly.

**Files:** `Lucidboard.tsx`, `PlaybackControls.tsx`

### 4.4 Expanded Keyboard Shortcuts + Cheat Sheet (2–3 hours)
Add `J/K/L` for playback, `Delete` for clip removal, `Cmd+D` for duplicate. Create a `ShortcutSheet.tsx` modal triggered by `?` key showing all available shortcuts in a grid.

**Files:** `Lucidboard.tsx`, new `ShortcutSheet.tsx`

### 4.5 Export Resolution Dropdown (2–3 hours)
Add a resolution selector (480p/720p/1080p/4K) and quality dropdown (Low/Medium/High mapping to CRF 28/23/18) to `export-view.tsx`. Pass these as params to the export API. In `export_service.py`, add `-s {width}x{height}` and `-crf {value}` to the ffmpeg command.

**Files:** `export-view.tsx`, `export_service.py`

### 4.6 Duplicate Clip (1–2 hours)
Add a "Duplicate" button to the clip context area or hover overlay. Clone the selected card's data, call `insertCardAfter`, and POST to the frames/insert endpoint with the same prompt data.

**Files:** `TimelineClip.tsx`, `Lucidboard.tsx`

### 4.7 Right-Click Context Menu (2–3 hours)
Wrap each `TimelineClip` in a Radix `ContextMenu`. Expose: Duplicate, Delete, Set Duration, Copy Prompt, Generate Image, Generate Video. Most actions already exist as functions — just surface them in a menu.

**Files:** `TimelineClip.tsx`

### 4.8 Clip Multi-Select (2–3 hours)
Add `Shift+Click` for range select and `Cmd+Click` for toggle select. Store `lucidboardSelectedIds: string[]` in Zustand. Enable batch delete and batch duration set on multi-selection.

**Files:** `Timeline.tsx`, `TimelineClip.tsx`, `store.ts`

---

## 5. Advanced / Differentiating Features

### 5.1 AI Continuity Director
Leverage the existing bridge-prompt system to build an "AI Continuity Director" that analyzes the full storyboard for visual consistency — flagging mismatched lighting, costume changes, or scene discontinuities across frames. No competitor offers this.

### 5.2 Interactive Storyboard Review Mode
A presentation mode (beyond the current preview) where stakeholders can leave timestamped feedback. Frames pause for review, and annotations are collected per-frame. Positioned between Figma comments and Frame.io's review workflow.

### 5.3 AI Pacing Optimizer
Analyze the complete timeline and suggest optimal frame durations based on content type (action vs. dialogue vs. establishing shot). Use the existing prompt metadata (camera type, beat) to inform pacing recommendations. Auto-adjust durations with one click.

### 5.4 Prompt-Driven Transitions
Since prompts already drive generation, extend this to transitions: "smooth dissolve from wide shot to close-up" could generate a transition clip using video AI models. Unique to AI-native editors.

### 5.5 Multi-Format Auto-Export
One-click export to all common social formats simultaneously. Select "YouTube + Instagram Reel + TikTok" and get three exports with appropriate aspect ratios, resolutions, and durations — auto-cropped using AI subject detection.

### 5.6 Sound Design AI Layer
Extend the existing `soundPrompt` system into a full ambient audio generator. Layer environmental sounds, music, and foley based on scene description. Mix automatically with dialogue. No manual audio editing needed — fully prompt-driven.

### 5.7 Storyboard-to-Animatic Pipeline
Add a one-click "Generate Animatic" mode that takes the storyboard format and produces a rough animatic: Ken Burns movement on stills + auto-generated transitions + temp music + timing from beat/duration metadata. Bridge the gap between static storyboard and full video.

---

## 6. Competitive Positioning Summary

### Where Lucidboard Leads
- **AI-native workflow** — prompt-driven generation is core, not bolted on
- **Bridge prompt system** — unique intelligent frame interpolation
- **Script-to-storyboard pipeline** — end-to-end narrative-aware generation
- **Multi-format support** — storyboard/comic/video from same system

### Where Lucidboard Trails
- **Editing depth** — no multi-track, no transitions, no effects (vs. Kapwing, CapCut, Clipchamp)
- **Audio** — no visual audio editing at all (vs. Descript, Kapwing, Veed)
- **Collaboration** — single-user only (vs. Canva, Kapwing)
- **Export flexibility** — no resolution/quality/aspect options (vs. all competitors)
- **UX fundamentals** — no undo/redo, no drag reorder, limited keyboard shortcuts

### Strategic Recommendation
Lucidboard's strength is its AI-native, prompt-driven workflow — this is genuinely differentiated. The priority should be **closing UX gaps** (undo, reorder, shortcuts, export settings) rather than chasing feature parity on traditional editing tools. Users chose Lucidboard for AI generation, not for timeline editing. Focus investment on:

1. **UX fundamentals** (undo, reorder, zoom, shortcuts) — eliminate frustration
2. **Export quality** (resolution, presets, aspect ratios) — enable real output
3. **AI-unique features** (continuity director, pacing optimizer, prompt transitions) — extend the moat
4. **Collaboration** (comments, review links) — enable team workflows
5. **Traditional editing** (transitions, text, filters) — add only what's essential

---

*Report generated by auditing: `web/src/components/lucidboard/` (14 components), `web/src/lib/lucidboard-types.ts`, `web/src/lib/store.ts`, `web/src/components/views/export-view.tsx`, `greenlight/core/export_service.py`, `greenlight/cinepro/video_engine.py`*
