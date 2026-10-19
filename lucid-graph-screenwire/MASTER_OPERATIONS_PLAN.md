# ScreenWire AI — Master Operations Plan
# Single Source of Truth: All Phases, All Agents, All Data Flow

*This document supersedes and consolidates: RESTRUCTURE_PLAN.md, NAMING_AND_STANDARDS_PLAN.md, SCENE_COORDINATOR_PLAN.md, and UI_ALIGNMENT_AUDIT.md.*

---

## HOW TO READ THIS DOCUMENT

- **Phases 0–6** are the canonical pipeline. The diagram groups them into 7 visual lanes (Landing + 6 phases) for readability, but the code references phases 0–6.
- **Each phase** lists: what triggers it, which agent owns it, what the UI shows, what files go in, what files come out, what the approval gate checks, and what happens on rejection.
- **Agent specifications** follow the phase map — one section per agent with lifecycle, activation, and failure handling.
- **Cross-cutting concerns** (error recovery, cost governance, music video branching) are at the end.
- **Core Architecture** (immediately below) defines the backend engine, execution model, and system constraints that govern all phases.

---

## CORE ARCHITECTURE & IMPLEMENTATION DIRECTIVE

ScreenWire AI operates on a strict **File-System-as-Database** paradigm. There is no SQL, no Postgres, and no Redis. The system state is defined entirely by the presence, content, and metadata of files on the local disk.

---

### System Philosophy & Constraints

#### The Golden Rules

1. **The Manifest is Truth** — `project_manifest.json` is the sole source of truth for all project state. If the manifest says a frame is `pending`, it is pending — regardless of what files exist on disk.
2. **Single Writer Pattern** — Only one specific backend process (the ManifestReconciler) is ever allowed to write to the manifest. Agents must NEVER touch it directly. They drop micro-update files into `dispatch/manifest_queue/`.
3. **Dumb Frontend, Smart Backend** — The UI holds no state logic. It paints what the WebSocket tells it to paint and triggers API gates. All computation, orchestration, and decision-making lives in the FastAPI backend or the agent sessions.
4. **Decoupled Agents** — AI agents (Claude CLI sessions) are purely creative and orchestrational. They interact with the outside world exclusively through CLI Skills (Layer 2 wrappers). They never make raw HTTP calls, never handle API keys, never write to the manifest.

#### The Triad Architecture

The system operates as three decoupled layers:

| Layer | Technology | Responsibility |
|---|---|---|
| **Frontend** | Electron + React + Tailwind + shadcn/Radix | Dumb viewer + gate trigger. Connects via WebSocket. Holds no state logic. |
| **App Server** | Python FastAPI + asyncio | Orchestration engine. Manages file I/O, API gateways, process lifecycle, WebSocket broadcasting, manifest reconciliation. Runs on `localhost:8000`. |
| **Agent Pool** | Claude CLI sessions (`claude-opus-4-6`) | Creative and orchestrational LLM sessions. Run as child processes of the App Server. Read/write files, wait on stdin for directives. |

```
[Electron/React UI] ←— WebSocket (ws://localhost:8000/ws/events) —→ [FastAPI App Server] ←— stdin/stdout pipes —→ [Agent Pool (Claude CLI)]
```

---

### Core Backend Modules (FastAPI Engine)

The FastAPI backend contains three primary internal services that run as concurrent async tasks.

#### Module A: The Manifest Reconciler (Single-Writer Pattern)

**Purpose:** Prevents race conditions and file corruption when multiple agents attempt to update project state simultaneously.

**Architecture:**

1. **The Queue:** An `asyncio.Queue` running as a background task. All manifest mutations flow through this single queue.

2. **The Ingestor:** Uses the `watchdog` library to monitor `dispatch/manifest_queue/`. When an agent drops a `micro-update_{timestamp}.json` file here, the Ingestor:
   - Reads the file content
   - Strips any markdown code fences (defense against LLM JSON wrapping — see JSON Sanitization below)
   - Attempts `json.loads()` — on parse failure, moves the file to `dispatch/manifest_queue/dead_letters/` and raises a `MANIFEST_PARSE_FLAG`
   - On success: pushes the payload to the Queue, deletes the source file

3. **The Writer Loop:** A single continuous async task that:
   - Pops payloads from the Queue (one at a time, sequential)
   - Patches the in-memory manifest dict
   - Increments the `version` integer (optimistic locking)
   - Writes to `project_manifest.json.tmp`
   - Calls `os.replace('project_manifest.json.tmp', 'project_manifest.json')` — atomic swap, never half-written

**Guarantees:** At any point in time, `project_manifest.json` is either the previous valid version or the new valid version. Never corrupt. Never partially written.

#### Module B: The Sentinel & Event Hub

**Purpose:** Actively monitors the file system for changes, anomalies, and errors. Broadcasts events to the UI via WebSocket.

**File Watcher:** Uses `watchdog` to monitor:
- `video/clips/` — new MP4 clips from video generation
- `frames/composed/` — new PNG composed frames
- `audio/dialogue/` — new MP3 dialogue audio
- `dispatch/flags/` — new flag files (circuit breakers)
- `logs/*/state.json` — agent state changes

On file creation, the Sentinel extracts metadata (duration, size via `ffprobe` for media) and triggers a WebSocket broadcast (`asset_created`).

**Atomic Write Rule:** The Sentinel ignores all `.tmp` files (glob exclude `*.tmp`). Layer 1 Programmatic Gateways must write ALL generated assets to `{path}.tmp` first, verify integrity (ffprobe for media, json.loads for JSON), then `os.replace()` to the canonical path. Only the final renamed file triggers an event. This prevents the UI from loading half-written files.

**Anomaly Detection:**

- **Zero-Byte Trap:** When a new file is detected, check file size. If 0 bytes or corrupted (ffprobe returns non-zero exit code), delete the file immediately and drop a flag file in `dispatch/flags/` (`IO_CORRUPTION_FLAG`). The `asset_created` WebSocket event is suppressed.

- **Stall Detector (Heartbeat Monitor):** Every 60 seconds, the Sentinel scans all active `logs/{agent}/state.json` files. Dual-signal detection:
  - If `status` is `in_progress` but `state.json` mtime is >5 minutes old, OR
  - If `events.jsonl` has had no new line written in >5 minutes while the process PID is alive
  - → Assume zombie process. Kill the PID. Drop an `AGENT_STALL_FLAG` in `dispatch/flags/`. Trigger the respawn flow via the Agent Process Manager.

- **Dead-Letter Office:** If the Manifest Reconciler fails to parse a micro-update file (even after markdown stripping), it moves the file to `dispatch/manifest_queue/dead_letters/` and raises a `MANIFEST_PARSE_FLAG`.

**WebSocket Broadcaster:**

Maintains a registry of active UI WebSocket connections at `/ws/events`. Emits strictly typed JSON event payloads:

```json
{
  "event_id": "evt_9f8a7b",
  "timestamp": "2026-04-01T16:52:00Z",
  "phase": 5,
  "level": "info",
  "context": "video_agent",
  "message": "Frame f_005 rendering...",
  "metadata": {
    "entity_id": "f_005",
    "progress": 0.45
  }
}
```

**Level values:** `"info"` (normal progress), `"success"` (asset created/phase complete), `"warning"` (retry in progress, approaching budget), `"error"` (flag raised, fatal failure).

#### Module C: The Agent Process Manager

**Purpose:** Manages the lifecycle of local Claude CLI sessions.

**Architecture:**

1. **Registry:** An internal dictionary mapping `agent_id` to the active `asyncio.subprocess.Process` object. Example: `{"director": <Process>, "video_agent": <Process>}`.

2. **Spawning:** On agent dispatch, creates the subprocess with `asyncio.create_subprocess_exec()`, holding `stdin=PIPE`, `stdout=PIPE`, `stderr=PIPE`. The CLI session runs with `--dangerously-skip-permissions` and zero timeout.

3. **Directive Injection:** Method `send_directive(agent_id: str, message: str)` writes directly to the agent's stdin pipe:
   ```python
   proc = self.registry[agent_id]
   proc.stdin.write(f"{message}\n".encode())
   await proc.stdin.drain()
   ```
   This is how the backend wakes agents after directive changes, approval gate results, or flag notifications.

4. **Death Detection:** A background task `await proc.wait()` for each process. If a process exits unexpectedly (not triggered by orchestrated phase closure):
   - Read the agent's `logs/{agent_id}/context.json` for last checkpoint
   - Log the crash to `events.jsonl`
   - Drop an `AGENT_CRASH_FLAG` in `dispatch/flags/`
   - Auto-respawn the CLI session with a resume instruction referencing `context.json`

5. **Graceful Shutdown:** Registers `atexit` and signal handlers (`SIGINT`, `SIGTERM`). On FastAPI server crash or shutdown:
   - Iterates all PIDs in the registry
   - Sends `SIGTERM` to each child process
   - Waits up to 5 seconds for graceful exit
   - Sends `SIGKILL` to any remaining processes
   - This prevents orphaned Opus CLI sessions consuming resources

---

### Dual-Layer Execution Model

To prevent the LLM context from collapsing under complex API documentation, and to enforce security boundaries, execution is split into two layers.

#### Layer 1: Programmatic Gateways (Python Backend)

Native Python functions in the FastAPI server handle all external networking. Agents never make HTTP calls.

**Responsibilities:**
- **Key Management:** Reads `FAL_KEY`, `REPLICATE_API_TOKEN`, `ELEVENLABS_API_KEY` from `.env`. API keys are loaded ONLY by Layer 1 Python code. They are NEVER passed to agent CLI sessions, NEVER written to agent log files, NEVER included in skill command arguments.
- **Payload Formatting:** Constructs the exact JSON payloads required by each external API.
- **Fault Tolerance:** Uses the `tenacity` library for exponential backoff. Retries on HTTP 429 (rate limit) and 500/503 (server error). Respects `Retry-After` headers. Max 3 retries per call.
- **Async Polling:** For long-running Replicate predictions, the backend enters an async poll loop (or uses webhooks) until the prediction returns `succeeded` or `failed`.
- **File Upload Handling:** For Replicate calls requiring image/audio input, Layer 1 uploads local files to Replicate's temporary storage, obtains temporary URLs, and includes those in the prediction payload. Agents never juggle temporary URLs.
- **Atomic Asset Writes:** All downloaded/generated assets are written to `{canonical_path}.tmp` first. Layer 1 verifies integrity (ffprobe for media, json.loads for JSON) before calling `os.replace()` to the final path. This ensures the Sentinel never broadcasts a half-written file.
- **Cost Tracking:** Intercepts every API call, calculates its cost, and updates the `costSummary` in the manifest via a micro-update.

#### Layer 2: Agent CLI Skills (The Toolbelt)

Simple, executable Python scripts in the project environment that wrap Layer 1 Gateways. These are what agents actually call.

**Design principles:**
- **Semantic Inputs:** Agents pass high-level arguments (`--prompt`, `--out`, `--voice_id`). No URLs, no API keys, no JSON payloads.
- **Semantic Outputs:** Skills return plain text strings to stdout: `SUCCESS: Saved to video/clips/005_f_005.mp4` or `ERROR: Replicate API is currently down. Queue this frame and move to the next.`
- **Zero Retry Logic:** The skill contains no backoff or retry. It relays the backend's final verdict. All resilience lives in Layer 1.
- **JSON Sanitization:** Skills that accept JSON payloads (`sw_queue_update`, `sw_update_state`) strip markdown code fences before forwarding: `re.sub(r'^```\w*\n|\n```$', '', payload.strip())`

#### Skill Registry

| Skill Command | Arguments | Used By | Wraps |
|---|---|---|---|
| `sw_read_manifest` | — | All agents | Dumps current manifest in condensed, token-optimized format |
| `sw_queue_update` | `--target [file] --payload [json_string]` | All agents | Drops micro-update into `dispatch/manifest_queue/` |
| `sw_update_state` | `--status [status] --sub_phase [str] --file [output_path]` | All agents | Updates agent's `state.json` + notifies backend |
| `sw_generate_image` | `--prompt "[text]" --out [path.png]` | SC, PC | Flux 2 Pro via fal.ai gateway |
| `sw_generate_tts` | `--voice_id [id] --text "[text]" --out [path.mp3]` | VD, PC | ElevenLabs TTS gateway |
| `sw_generate_video` | `--api [p-video\|grok-video] --image [path] --audio [path] --prompt "[text]" --out [path.mp4]` | VA | Replicate gateway (handles local file upload automatically) |
| `skill_slice_audio` | `--input [scene.mp3] --start [s] --end [s] --out [line.mp3]` | PC, VA | ffmpeg audio slicing |
| `skill_generate_silence` | `--duration [seconds] --out [path.mp3]` | PC | ffmpeg silent track generation |
| `skill_extract_last_frame` | `--video [clip.mp4] --out [frame.png]` | VA | ffprobe/ffmpeg last frame extraction (for chunking continuity) |
| `skill_verify_media` | `--file [path]` | All agents | ffprobe — returns duration, codec, resolution, file size |
| `sw_write_gate` | `--phase [n] --name [str] --summary "[text]"` | Director | Drops approval gate JSON into `dispatch/updates/` |
| `sw_dispatch_agent` | `--agent [agent_name] --directive "[text]"` | Director | Pipes directive into target agent's stdin via Process Manager |
| `sw_ask_user` | `--questions "[q1\|q2]"` | Director | Drops clarification payload into UI queue, suspends until reply |

#### Execution Handshake (Data Flow Example)

```
1. Video Agent executes: sw_generate_video --api p-video --image frames/composed/f_005_gen.png --audio audio/dialogue/d_003.mp3 --prompt "Close-up dialogue shot..." --out video/clips/005_f_005.mp4

2. Skill script hits: POST http://localhost:8000/internal/generate-video (with args)

3. FastAPI Layer 1 Gateway:
   a. Reads REPLICATE_API_TOKEN from .env
   b. Uploads f_005_gen.png and d_003.mp3 to Replicate temp storage
   c. Constructs prediction payload with temp URLs
   d. Fires Replicate prediction
   e. Polls until "succeeded" (retries on 429/503 with tenacity)
   f. Downloads MP4 to video/clips/005_f_005.mp4.tmp
   g. Runs ffprobe to verify (duration > 0, codec valid)
   h. os.replace(.tmp → .mp4) — atomic
   i. Returns cost data

4. Skill returns to agent stdout: "SUCCESS: Saved to video/clips/005_f_005.mp4 (duration: 4.2s, cost: $0.12)"

5. If Layer 1 exhausts 3 retries: Skill returns "ERROR: Replicate API failed after 3 retries. Queue this frame."
   Agent reads the error, logs it, moves to the next frame. No crash. No broken manifest.
```

---

### Telemetry & Flag Protocol

The system must never fail silently. All activity is logged in structured format, and critical failures trigger automatic circuit breakers.

#### Structured Telemetry (JSONL)

All agent activity and backend programmatic execution is logged in `events.jsonl` files (one per agent: `logs/{agent_id}/events.jsonl`). Each line is a valid JSON object:

```json
{"timestamp": "2026-04-01T16:55:12Z", "agent": "video_agent", "level": "INFO", "code": "VIDEO_GEN_START", "target": "f_005", "message": "Starting p-video generation for frame f_005"}
{"timestamp": "2026-04-01T16:55:45Z", "agent": "video_agent", "level": "WARN", "code": "API_429", "target": "f_005", "message": "Replicate rate limit hit. Backing off 15s.", "attempt": 2}
{"timestamp": "2026-04-01T16:56:30Z", "agent": "video_agent", "level": "FATAL", "code": "API_TIMEOUT", "target": "f_005", "message": "Max retries exceeded for frame f_005.", "attempt": 3}
```

**Level values:** `INFO` (normal operations), `WARN` (retries, approaching limits), `FATAL` (unrecoverable failure — triggers flag).

**Standardized error codes:**
| Code | Meaning |
|---|---|
| `API_429` | Rate limit hit, backing off |
| `API_TIMEOUT` | Request timed out or max retries exceeded |
| `API_500` | Server error from external API |
| `IO_CORRUPTION` | File is 0 bytes or fails integrity check |
| `LLM_PARSE_ERR` | Agent output could not be parsed as expected format |
| `AGENT_STALL` | Agent heartbeat missed (>5 min no activity) |
| `AGENT_CRASH` | Agent process exited unexpectedly |
| `MANIFEST_PARSE` | Micro-update file could not be parsed as JSON |
| `BUDGET_WARNING` | Cost approaching or exceeding estimate |

#### The Flag Protocol (Circuit Breakers)

When the Sentinel detects an anomaly, or a Programmatic Gateway exhausts its retries, it creates a JSON flag file in `dispatch/flags/`.

**Flag file naming:** `flag_{entity_id}_{error_type}.json`
Example: `dispatch/flags/flag_f_005_api_timeout.json`

**Flag file schema:**
```json
{
  "flag_id": "flag_19283",
  "severity": "CRITICAL",
  "source": "programmatic_gateway_video",
  "entity_id": "f_005",
  "error_code": "API_TIMEOUT",
  "message": "Replicate API failed to return video after 3 retries.",
  "timestamp": "2026-04-01T16:56:31Z",
  "context": {
    "api": "p-video",
    "attempts": 3,
    "last_http_status": 503
  }
}
```

**Severity levels:** `WARNING` (degraded but continuing), `CRITICAL` (work paused, needs resolution), `FATAL` (phase cannot continue).

**Circuit Breaker Flow:**

1. **Flag Raised:** File drops into `dispatch/flags/`.
2. **Backend Intercepts:** Sentinel detects the flag. Backend pauses the specific queue/worker related to that entity to prevent cascading errors.
3. **UI Alert:** Backend pushes a WebSocket event: `{"level": "error", "message": "Critical failure on Frame 5. Director investigating..."}`. The Operations Viewport turns red.
4. **Director Awakened:** Backend pipes a message into the Director CLI: `"CRITICAL FLAG RAISED: Read dispatch/flags/flag_f_005_api_timeout.json and advise."`
5. **Director Resolves:** Director reads the flag, analyzes the situation, and writes a resolution:
   - **Fallback:** Tell Video Agent to use Ken Burns effect via FFmpeg instead
   - **Retry later:** Queue the frame, continue with others, retry after cooldown
   - **User gate:** Generate a UI gate asking the user whether to pause or continue
   - **Skip:** Mark frame as failed, surface in approval gate for user decision

---

### Frontend Integration (Electron + React)

The UI is a visual overlay for the backend's state. It does not calculate anything.

#### UI State Hydration

1. **On load:** The UI hits `GET /api/project/{id}` to fetch the current `project_manifest.json`.
2. **Initial render:** The UI maps `frames[]`, `cast[]`, `locations[]`, and `props[]` arrays to visual cards with status badges.
3. **Live updates:** As WebSocket `asset_created` events arrive, the UI updates specific cards in real-time (hot insertion) by modifying local React state. No polling. No refetching the full manifest.

#### The Operations Viewport

A floating, non-obtrusive status ticker that provides real-time visibility into backend operations.

**Data Source:** WebSocket connection to `ws://localhost:8000/ws/events`.

**UI/UX Aesthetic:** Modern cinematic glassmorphism design:
- Heavy backdrop blur (`backdrop-blur-md`)
- Semi-transparent background (`bg-white/10` or `bg-black/20` depending on theme)
- Subtle rounded borders (`border border-white/20 rounded-2xl`)
- Positioned bottom-right (`fixed bottom-6 right-6 w-80`)
- Shadow for depth (`shadow-2xl`)

**Behavior:**
- Renders a rolling list of the last 5 broadcasted events
- Color-coded status indicators:
  - **Green** = Success (asset created, phase complete)
  - **Amber** = In progress (generating, retrying)
  - **Red** = Error (flag raised, fatal failure)
- Pulsing green dot when system is active
- "Standing by..." placeholder when idle

---

### Edge Case Hardening

#### JSON Markdown Stripping (Defense in Depth)

Claude CLI sessions may wrap JSON output in markdown code fences (`` ```json ... ``` ``). If an agent writes a micro-update with markdown wrapping, `json.loads()` throws a fatal parse error.

**Three-layer defense:**
1. **Agent system prompts:** Include explicit instruction: "When writing JSON files, write RAW JSON only. Never wrap in markdown code fences."
2. **Layer 2 skill sanitization:** All skills that accept JSON payloads strip markdown fences before forwarding: `re.sub(r'^```\w*\n|\n```$', '', payload.strip())`
3. **ManifestReconciler ingestion:** Before parsing any micro-update file, apply the same strip. On parse failure after stripping → move to `dead_letters/`

#### context.json Schema (Resumability Checkpoints)

All agents maintain a `context.json` in their log directory for crash recovery. The schema is pointer-based — it stores entity IDs of completed/pending work, NOT conversation history.

```json
{
  "agent_id": "production_coordinator",
  "phase": 4,
  "last_updated": "2026-04-01T17:30:00Z",
  "checkpoint": {
    "sub_phase": "composition",
    "last_completed_entity": "f_012",
    "completed_entities": ["f_001", "f_002", "f_003", "f_004", "f_005", "f_006", "f_007", "f_008", "f_009", "f_010", "f_011", "f_012"],
    "pending_entities": ["f_013", "f_014", "f_015"],
    "failed_entities": []
  },
  "decisions_log": [
    "Chose stability 0.7 for scene_01 (high emotion)",
    "Used Redux endpoint for cast_002 consistency in f_005-f_008",
    "Fell back to individual TTS for scene_03 (batch endpoint returned 500)"
  ],
  "error_context": null
}
```

**Design rules:**
- **Pointer-based:** Stores entity IDs, not conversation history. File stays under 50KB regardless of project complexity.
- **`decisions_log`:** Short string array of key creative decisions made during the session. Max 50 entries — oldest pruned when exceeded. Gives the resumed agent context on prior reasoning without replaying the full conversation.
- **`error_context`:** Populated only on crash/failure. Stores the last error message + entity that triggered it.
- **Resume flow:** Agent on respawn reads `context.json` + `project_manifest.json` + its own `events.jsonl` (last 100 lines) to reconstruct state. Checkpoints + telemetry trail = full resumability without storing conversation history.

#### Archive Retention Policy

Archive directories (`cast/composites/archive/`, `video/clips/archive/`, `audio/dialogue/archive/`) accumulate every prior version of regenerated assets. Without cleanup, video-heavy projects can balloon to tens of GB.

**Retention rules:**
- **During active pipeline:** Keep all archive versions (safety net for rollbacks during creative iteration).
- **On phase completion (gate approved):** Backend runs cleanup — keeps the latest 2 archive versions per entity, deletes older versions, logs deletions to `events.jsonl`.
- **On project export (Phase 6 complete):** Offer user "Clean up intermediate files?" option in the UI:
  - Deletes ALL archive directories, individual composed frames, individual video clips, normalized clips
  - Preserves: `source_files/`, `creative_output/`, final export MP4, `project_manifest.json`, all logs
  - Estimated savings: 60–80% of total project disk usage

---

## PHASE MAP — THE 7 PHASES

### Diagram Grouping (7 visual lanes → 7 code phases)

| Diagram Lane | Code Phases | Owner |
|---|---|---|
| LANDING PAGE | Pre-phase | App Backend + UI |
| ONBOARDING | Phase 0 | App Backend + UI |
| NARRATIVE | Phase 1 (Creative Writing) | Director, Creative Coordinator |
| STAGING | Phase 2 (Decomposition) | Director, Decomposer |
| VISUAL & VOICE | Phase 3 (Visual & Voice Asset Generation) | Director, Scene Coordinator, Voice Director |
| PRODUCTION | Phase 4 (Bulk TTS + Frame Composition + Alignment) | Director, Production Coordinator |
| VIDEO | Phase 5 (Video Prompt Crafting + Generation) | Director, Video Agent |
| EXPORT | Phase 6 (Stitch + Render + Close) | App Backend (programmatic, no agent) |

---

## LANDING PAGE

### Trigger
User launches ScreenWire AI (Electron app).

### Owner
**App backend (FastAPI)** — no agent session. Deterministic UI + filesystem reads.

### What Happens on Launch
1. Backend scans `~/Documents/ScreenWire AI /projects/` directory
2. Reads `project_manifest.json` from each project subdirectory
3. Returns project list to the UI with: name, ID, pipeline type, current phase, phase status, last modified date

### Layout
Two primary sections, clean and spacious:

**"New Project" Button** — prominent, always visible. Clicking enters Phase 0 (Modal 1).

**"Your Projects" List** — scrollable grid/list of existing projects. Each project card shows:
- Project name + project ID
- Pipeline type icon (`story_upload`, `pitch_idea`, `music_video`)
- Current phase label (e.g., "Phase 4: Source Images")
- Phase status badge: `complete`, `in_progress`, `ready`, `failed`
- Last modified timestamp
- Thumbnail: first generated image from the project if one exists, otherwise a media-type icon placeholder
- "..." overflow menu with "Delete Project" option

### On "New Project" Click
→ Enter Phase 0, Modal 1.

### On Project Select (Continue Existing)
1. Backend reads that project's `project_manifest.json`
2. Determines the **active phase**: first phase where status is NOT `complete`
3. Routes to the correct UI view based on active phase status:

| Active Phase Status | UI Behavior |
|---|---|
| `ready` | Load the phase UI, show "Begin Phase X" prompt |
| `in_progress` | Load the phase UI with last completed state visible, show "Resume" button — re-dispatches the agent from its checkpoint |
| `failed` | Load the phase UI with error details, show "Retry" button |
| `phase_0_in_progress` | Special case: project tree exists but onboarding incomplete. Re-enter the onboarding wizard at Modal 2 (source files already in `source_files/`, tree already scaffolded) |

### On Delete Project
1. Confirmation dialog: "Delete {project name}? This removes all project files permanently."
2. On confirm: backend deletes the entire project directory from disk
3. Project list refreshes

### Edge Cases
- **No projects exist yet**: "Your Projects" section shows empty state message: "No projects yet. Create your first one!"
- **Corrupted manifest**: project appears in list with status "Error — manifest unreadable". User can delete it but not open it.
- **Project dir exists but no manifest**: same treatment — "Error" status, delete only.

---

## PHASE 0: ONBOARDING

### Trigger
User clicks "New Project" from Landing Page.

### Owner
**App backend (FastAPI)** — no agent CLI session is spawned for Phase 0. This is deterministic setup logic handled by the application server.

### Pre-conditions
- App is running (Electron window + FastAPI backend on localhost)

### Steps

**Modal 1 — Project Identity + Type + Source Material**
- **Project Name**: free text input (e.g., "The Last Garden")
- **Project Type**: 3 selectable cards:
  - `story_upload` — "I have a story or script"
  - `pitch_idea` — "I have a concept or pitch"
  - `music_video` — "I have a track"
- **Source Material** (conditional on type, shown in same modal):
  - `story_upload`: file upload zone — any file type accepted, multiple files allowed
  - `pitch_idea`: large text input box ("Describe your concept...") + optional file upload for reference docs
  - `music_video`: audio file upload + optional text input for lyrics/visual direction
- **On "Next" click**: backend immediately scaffolds the project:
  1. Generate project ID: `sw_{8-char-uuid}`
  2. Derive slug from name: lowercase, spaces to hyphens, strip special chars
  3. Create project root: `~/Documents/ScreenWire AI /projects/{project_id}_{slug}/`
  4. Create full canonical directory tree (all empty dirs)
  5. Copy uploaded files to `source_files/`
  6. If pitch text input provided, save as `source_files/pitch_input.txt`
  7. If music direction text provided, save as `source_files/music_direction.txt`
  8. Write initial `project_manifest.json` with `status: "phase_0_in_progress"`, project name, ID, type

No file type restrictions. No size limits. The CLI reads whatever is in `source_files/`.

**Modal 2 — Media Type + Aspect Ratio**
- **Media Type** (pick one): 6 selectable cards:
  - `live_action` — Live Action
  - `anime` — Anime
  - `2d_cartoon` — 2D Cartoon
  - `3d_animation` — 3D Animation
  - `realistic_3d` — Realistic 3D
  - `mixed_reality` — Mixed Reality
- **Aspect Ratio** (pick one): `16:9`, `9:16`, `4:3`, `1:1`
- FPS and resolution are internal defaults (not user-facing). Backend sets `fps: 24`, `resolution: "1080p"` automatically.

**Modal 3 — Output Size** (story/pitch pipelines only; skipped for music_video)
- Selectable cards:
  - `short` — 1–3 scenes
  - `small` — 4–8 scenes
  - `medium` — 10–15 scenes
  - `full` — 20–30 scenes
  - `feature` — 50+ scenes
- For `music_video`: output size is derived from track duration, no user choice needed.

**Modal 4 — Stickiness**
- Horizontal slider (1–5). Label and description update live on selection:
  - **1 — Preserve**: "Do not alter the original concept or content; only format, structure, and organize as-is."
  - **2 — Polish**: "Preserve all original content; you may smooth transitions, tighten phrasing, and add minor stage directions."
  - **3 — Enhance**: "Follow the original direction; you may add transitional scenes, flesh out environments, and apply full literary craft."
  - **4 — Expand**: "Use the original as a foundation; you may add scenes, develop characters, build subplots, and restructure arcs."
  - **5 — Create**: "Full creative freedom; use the source as a seed and build an original work from it."
- Defaults per pipeline: `story_upload` → 2, `pitch_idea` → 5, `music_video` → 3

**Modal 5 — Style, Genre & Mood**
- Three tag-picker sections, multiple selections allowed in each:
- **Style tags:** `cinematic`, `indie`, `noir`, `retro`, `futuristic`, `minimalist`, `surrealist`, `documentary`, `storybook`, `graphic-novel`, `dreamlike`, `raw`, `polished`, `lo-fi`, `high-contrast`
- **Genre tags:** `drama`, `thriller`, `comedy`, `horror`, `sci-fi`, `fantasy`, `romance`, `action`, `mystery`, `adventure`, `slice-of-life`, `dystopian`, `historical`, `musical`, `psychological`, `western`, `noir`, `satire`
- **Mood tags:** `tense`, `hopeful`, `melancholic`, `joyful`, `mysterious`, `chaotic`, `serene`, `urgent`, `nostalgic`, `eerie`, `playful`, `contemplative`, `epic`, `intimate`, `bittersweet`, `ominous`, `triumphant`, `lonely`
- At least one selection per category required.

**Modal 6 — Extra Details**
- Large text area: "Anything else you want us to know? Visual references, character notes, specific scenes you envision, things to avoid — whatever helps guide the creative process."
- Optional. Can be left blank.

**Modal 7 — Review & Confirm**
- Summary card displaying all selections across modals 1–6:
  - Project name + type
  - Source files listed by name
  - Media type + aspect ratio
  - Output size (if applicable)
  - Stickiness level + label + permission description
  - Style / genre / mood tags
  - Extra details text (if any)
- Comfortable scrollable layout with generous padding
- "Edit" links per section to jump back to that modal
- **"Confirm & Begin"** button

**On Confirm — Finalization**
Backend writes all onboarding data to `source_files/onboarding_config.json`:
```json
{
  "projectName": "The Last Garden",
  "projectId": "sw_a3f8c1e9",
  "pipeline": "story_upload",
  "mediaType": "anime",
  "aspectRatio": "16:9",
  "outputSize": "medium",
  "stickinessLevel": 3,
  "stickinessLabel": "Enhance",
  "stickinessPermission": "Follow the original direction; you may add transitional scenes, flesh out environments, and apply full literary craft.",
  "style": ["cinematic", "dreamlike"],
  "genre": ["drama", "sci-fi"],
  "mood": ["melancholic", "mysterious"],
  "extraDetails": "I want the ending to feel like waking up from a dream...",
  "sourceFiles": ["story.txt"],
  "createdAt": "ISO-8601"
}
```

This file lives in `source_files/` because that is the folder agents read. All onboarding context is co-located with the source material.

Backend updates `project_manifest.json`:
- `status` → `"phase_0_complete"`
- `phases.phase_0.status` → `"complete"`
- `phases.phase_0.completedAt` → ISO-8601
- `phases.phase_1.status` → `"ready"`
- `version` incremented

### Canonical Directory Tree (created at Modal 1)
```
{project_id}_{slug}/
├── source_files/                    ← ALL input: user uploads + onboarding_config.json
├── config/
├── creative_output/
│   └── scene_outlines/
├── cast/
│   ├── composites/
│   └── user_references/
├── locations/
│   ├── primary/
│   └── derived/
├── props/
│   ├── generated/
│   └── user_references/
├── assets/
│   └── active/
│       └── mood/
├── frames/
│   ├── composed/
│   └── prompts/
├── audio/
│   ├── dialogue/
│   │   └── scenes/              ← combined scene dialogue audio (Phase 4)
│   ├── narration/
│   ├── segments/
│   └── analysis/
├── video/
│   ├── prompts/
│   ├── clips/
│   │   ├── archive/
│   │   └── normalized/          ← codec-normalized clips for Phase 6 concat
│   ├── assembled/
│   └── export/
├── logs/
│   ├── director/
│   ├── creative_coordinator/
│   ├── decomposer/
│   ├── scene_coordinator/
│   ├── voice_director/
│   ├── production_coordinator/
│   └── video_agent/
├── dispatch/
│   ├── updates/
│   ├── manifest_queue/          ← micro-update files for ManifestReconciler
│   │   └── dead_letters/        ← malformed micro-updates (parse failures)
│   └── flags/                   ← circuit breaker flag files (Sentinel)
└── project_manifest.json
```

### Files Created
| File | Location | Content |
|---|---|---|
| `project_manifest.json` | Project root | Full project state, status `phase_0_complete` |
| `onboarding_config.json` | `source_files/` | All onboarding selections including stickiness permission |
| User uploads | `source_files/` | Copied from upload, original filenames |
| `pitch_input.txt` | `source_files/` | Pitch text (pitch_idea pipeline only) |
| `music_direction.txt` | `source_files/` | Lyrics/direction text (music_video pipeline only) |
| All canonical directories | Project root | Full tree scaffolded empty |

### UI Behavior Summary
7 modals, linear with back navigation. Comfortable spacing with generous padding. Project exists on disk from Modal 1 onward. Confirm triggers finalization + auto-advance to Phase 1 waiting state.

### Approval Gate
None — "Confirm & Begin" IS the gate.

### Exit Conditions
- Project directory exists with full canonical tree
- `source_files/` contains user uploads + `onboarding_config.json`
- `project_manifest.json` status is `phase_0_complete`

### Handoff to Phase 1
- Backend emits `phase_complete(project_id, phase=0)`
- Phase 1 handler spawns **Director CLI session** with `--dangerously-skip-permissions`
- Director gets the full project root as working directory with full read/write access
- Director reads everything in `source_files/` + `project_manifest.json`
- Director begins Phase 1: dispatches Creative Coordinator

---

## PHASE 1: NARRATIVE (Creative Writing)

### Trigger
Backend emits `phase_complete(project_id, phase=0)` → Phase 1 handler spawns the Director CLI session.

### Owner
**Director** (Opus CLI session, persistent) orchestrates. **Creative Coordinator** (Opus CLI session, persistent for duration of Phase 1) does the creative work. CC spawns **Prose Worker** sessions (Opus CLI, one per scene) for parallel writing.

### Pre-conditions
- `project_manifest.json` exists with `status: "phase_0_complete"`
- `source_files/` contains user uploads + `onboarding_config.json`
- Full canonical directory tree exists

### Session Architecture
```
App Backend (FastAPI)
  └── Director CLI (--dangerously-skip-permissions, 0 timeout, persistent)
        └── Creative Coordinator CLI (spawned by Director, persistent for Phase 1)
              ├── Prose Worker 1 CLI (spawned by CC, per-scene, exits on completion)
              ├── Prose Worker 2 CLI (spawned by CC, per-scene, exits on completion)
              └── Prose Worker N CLI (spawned by CC, per-scene, exits on completion)
```

All sessions run with `--dangerously-skip-permissions` and zero timeouts. Sessions are persistent until explicitly killed by their parent orchestrator or on project close. Prose workers are the exception — they complete their scene and exit.

### Agent State Management

Each agent maintains its own state subfolder. Instructions direct agents to their files first, but all agents have full project read/write access.

**Director state** — `logs/director/`:
- `state.json` — current phase, sub-phase, what Director is waiting on
- `project_brief.md` — Director's written interpretation of the project
- `user_messages.json` — all messages relayed to/from user
- `agent_comms.json` — all directives sent to/from agents
- `events.jsonl` — structured JSONL telemetry

**Creative Coordinator state** — `logs/creative_coordinator/`:
- `state.json` — current sub-phase, status, output file reference
- `directive.json` — latest directive from Director (approve/revise/proceed)
- `user_messages.json` — feedback relayed from user via Director
- `agent_comms.json` — communication with Director and prose workers
- `events.jsonl` — structured JSONL telemetry
- `context.json` — accumulated context for resumability

### Steps

---

**Step 1 — Director Initialization**

Director CLI session is spawned by the backend. Director immediately:

1. Reads `project_manifest.json` — confirms Phase 0 is complete
2. Reads everything in `source_files/` — all user uploads, `onboarding_config.json`
3. Digests the project: pipeline type, stickiness level + permission, output size, style/genre/mood, extra details, source material content
4. Writes `logs/director/project_brief.md` — Director's own interpretation of the project in plain language:
   - What the user wants made
   - What the source material contains
   - What the stickiness permission allows
   - Target output size (scene count range from `onboarding_config.json`)
   - Creative direction from style/genre/mood tags
   - Any specific notes from extra details
5. Updates `logs/director/state.json`:
   ```json
   {
     "phase": 1,
     "subPhase": "initialization",
     "status": "clarification_check",
     "activeAgents": [],
     "updatedAt": "ISO-8601"
   }
   ```

---

**Step 2 — Director Clarification Gate**

Director evaluates whether anything in the source material or onboarding config is ambiguous, contradictory, or insufficient for the stickiness level.

**If clarification needed:**
1. Director writes clarifying questions to `dispatch/updates/director_clarification.json`:
   ```json
   {
     "type": "clarification",
     "phase": 1,
     "questions": [
       "Your story references 'the incident' several times but never describes what happened. Should the Creative Coordinator invent this, or do you have something specific in mind?",
       "You selected 'medium' (10-15 scenes) but the source material is very short. Do you want us to expand significantly, or would 'small' (4-8 scenes) be more appropriate?"
     ],
     "status": "awaiting_user",
     "timestamp": "ISO-8601"
   }
   ```
2. UI picks up this file → displays clarification form to user
3. User responds → response written to `dispatch/updates/director_clarification_response.json`
4. Director reads response → incorporates into project brief → proceeds

**If no clarification needed:**
Director skips directly to Step 3.

---

**Step 3 — Director Project Brief Approval Gate**

Director triggers a UI approval gate (VYIO-style):
1. Writes to `dispatch/updates/director_gate_phase1_brief.json`:
   ```json
   {
     "type": "gate",
     "phase": 1,
     "gate": "project_brief_approval",
     "status": "pending",
     "artifact": "logs/director/project_brief.md",
     "summary": "Review my understanding of your project before creative writing begins.",
     "timestamp": "ISO-8601"
   }
   ```
2. UI displays the project brief with "Approve & Begin Writing" / "Edit Direction" buttons
3. User approves → Director proceeds to spawn CC
4. User edits → Director updates brief → re-presents gate

---

**Step 4 — Director Spawns Creative Coordinator**

Director spawns the CC CLI session:
1. CC session is created with `--dangerously-skip-permissions`, zero timeout
2. CC is given the project root as working directory
3. CC's system prompt includes:
   - Its role: "You are the Creative Coordinator. You write the narrative for this project."
   - Its state folder: `logs/creative_coordinator/`
   - Its directive file: `logs/creative_coordinator/directive.json`
   - Output size constraint from `onboarding_config.json` (e.g., "Structure the story across 10-15 scenes")
   - Stickiness permission (the exact sentence from `onboarding_config.json`)
   - Instruction to read `source_files/` and `logs/director/project_brief.md` for full context
   - The 3 sub-phase pipeline it must follow
   - Instruction: "After completing each sub-phase, update your state.json and wait for the next message in this session."
4. Director updates its own state:
   ```json
   {
     "phase": 1,
     "subPhase": "cc_skeleton",
     "status": "cc_working",
     "activeAgents": ["creative_coordinator"],
     "ccSessionId": "cc_session_abc123"
   }
   ```

---

**Step 5 — CC Sub-Phase 1: Skeleton**

CC reads the full project and produces `creative_output/outline_skeleton.md`:

**Skeleton contents:**
- **Story premise** — 2-3 sentence summary of the entire narrative
- **Character roster** — for each character:
  - Name
  - Brief physical description
  - Role in the story (protagonist, antagonist, supporting, minor)
  - Key personality traits
  - Arc summary (where they start → where they end)
  - Relationships to other characters
- **Location roster** — for each location:
  - Name
  - Brief sensory description
  - Narrative purpose (why this place matters)
  - Which scenes use it
- **Scene breakdown** — one entry per scene, constrained by output size:
  - Scene number (SCENE 1, SCENE 2, etc.)
  - Location
  - Characters present
  - Bullet-point outline of ALL actions and events in the scene — everything that happens, every beat, every revelation, every exchange. Not a summary — a complete action-level breakdown.
  - Purpose in the overall arc (why this scene exists)
- **Overall arc summary** — act structure, turning points, climax, resolution
- **Thematic through-lines** — recurring themes and how they develop

CC writes the skeleton → updates state:
```json
{
  "currentSubPhase": "skeleton",
  "status": "awaiting_review",
  "outputFile": "creative_output/outline_skeleton.md",
  "completedAt": "ISO-8601"
}
```

CC then stops and waits for the next message in its session.

---

**Step 6 — Director Checkpoint 1: Skeleton Review**

Director detects CC's state change (polls `logs/creative_coordinator/state.json` or is notified).

Director reads `creative_output/outline_skeleton.md` and reviews against:
- **Consistency**: Do character arcs make sense? Do locations serve the narrative? Are there contradictions?
- **Plot handling**: Does the story have a coherent beginning, middle, end? Are turning points earned?
- **Stickiness compliance**: Does the skeleton respect the permission level? (e.g., at stickiness 2, did CC add characters that aren't in the source?)
- **Output size**: Is the scene count within the range from `onboarding_config.json`?
- **Alignment to source**: Does the skeleton faithfully represent the user's intent?

**If approved:**
Director writes to `logs/creative_coordinator/directive.json`:
```json
{
  "action": "proceed",
  "nextSubPhase": "scene_outlines",
  "notes": "",
  "timestamp": "ISO-8601"
}
```
Orchestration layer sends follow-up message to CC's session:
"Director approved your skeleton. Proceed to scene outlines. See directive.json."

**If rejected:**
Director writes directive with specific revision notes:
```json
{
  "action": "revise",
  "subPhase": "skeleton",
  "notes": "Scene 4 introduces a character (Marcus) who contradicts the stickiness level — the source material doesn't mention him. Either remove or justify from source. Also, the climax in Scene 12 doesn't pay off the setup from Scene 3.",
  "timestamp": "ISO-8601"
}
```
Message sent to CC: "Director requests revision. See directive.json for notes."
CC reads notes → revises skeleton → updates state → waits again.

Director logs all checkpoint activity to `logs/director/agent_comms.json`.

---

**Step 7 — CC Sub-Phase 2: Sequential Scene Outlines**

CC reads the approved skeleton and writes detailed outlines for each scene **sequentially**, with full accumulated context from all prior outlines.

For each scene, CC writes `creative_output/scene_outlines/scene_{id}_outline.md`:
- Full beat-by-beat breakdown of every moment in the scene
- Character behavior notes (how each character acts, reacts, what they're feeling)
- Continuity threads (references to prior scenes, setups for future scenes)
- Dialogue draft — not final prose, but the gist of key exchanges
- Visual and cinematic notes — what this scene should LOOK like (lighting, mood, camera suggestions)
- Pacing notes — is this scene fast or slow, tense or relaxed

CC processes scenes in order. Scene 5's outline has full awareness of scenes 1-4. This ensures continuity.

After all outlines are written, CC updates state:
```json
{
  "currentSubPhase": "scene_outlines",
  "status": "awaiting_review",
  "outputFiles": ["creative_output/scene_outlines/scene_01_outline.md", "..."],
  "completedAt": "ISO-8601"
}
```

CC waits for next message.

---

**Step 8 — Director Checkpoint 2: Scene Outline Review**

Director reads all scene outlines and reviews for:
- **Continuity**: Do scenes reference each other correctly? Are character positions consistent?
- **Pacing**: Does the sequence of scenes feel right? Any dead spots?
- **Stickiness compliance**: Same check as skeleton — nothing violates the permission level
- **Completeness**: Does every scene from the skeleton have a full outline?

**If approved:** Director sends proceed directive for sub-phase 3.
**If rejected:** Director identifies specific scenes that need rework. CC revises only those scenes (but with full context awareness — a change to scene 5 may cascade to scenes 6+). CC re-does affected scenes from the rejection point forward.

---

**Step 9 — CC Sub-Phase 3: Full Prose Writing (Parallel)**

CC is now an orchestrator. It spawns parallel prose worker sessions:

1. CC reads all approved scene outlines
2. CC determines worker assignments — one worker per scene (for short/small/medium projects) or batched scene groups (for full/feature projects to limit concurrent sessions)
3. For each worker, CC spawns a CLI session with `--dangerously-skip-permissions`:
   - Worker receives: the full skeleton, ALL scene outlines (not just its assigned scene), its specific scene assignment, the stickiness permission, style/genre/mood tags
   - Worker's task: write the full scene as a **screenplay/novel hybrid**
4. Each worker writes to `creative_output/scenes/scene_{id}_draft.md`
5. Workers exit on completion

**Screenplay/Novel Hybrid Format:**

The output format is a creative document — not structured data, not JSON. It uses:
- **Scene markers**: `SCENE 1 — THE GARDEN AT DAWN`
- **Location/time headers**: `INT. ABANDONED GREENHOUSE — EARLY MORNING`
- **Novelistic prose** for description, action, atmosphere, inner thought
- **Screenplay-style dialogue**:
  ```
                      CHARACTER NAME
            (parenthetical direction)
      Dialogue line here.
  ```
- **Cinematic direction** woven naturally into prose: "The camera holds on her face", "We pull back to reveal the full room", "A slow push into the letter on the desk"
- **Visual/sensory richness** that gives downstream agents (Scene Coordinator, Video Agent) clear imagery to work from

Example:
```
SCENE 3 — THE LETTER
INT. SARAH'S APARTMENT — NIGHT

Rain streaks the window in silver threads. The apartment is
sparse — a couch, a lamp, boxes still unpacked after what
looks like months. Sarah sits cross-legged on the floor,
the leather journal open in her lap.

She turns to a page near the back. A letter, folded and
tucked between pages. She unfolds it with the care of
someone handling something that might dissolve.

                    SARAH
          (reading aloud, voice barely
           above a whisper)
    "If you're reading this, you found
    the garden. That means you're ready."

She stops. Reads the line again silently. Her jaw tightens —
not anger, but the effort of holding something back.

                    SARAH
    Ready for what?

She sets the letter down on the floor beside her. Stands.
Walks to the window. The rain has stopped but the glass
is still wet — her reflection is distorted, incomplete.

A long beat. Then she picks up her phone.

                    SARAH
          (into phone, controlled)
    James. I need you to come see something.

She hangs up before he can answer. Picks up the letter
again. Folds it. Puts it in her jacket pocket — not back
in the journal. This one stays close now.
```

6. After all workers complete, CC collects all scene drafts
7. CC performs assembly pass:
   - Reads all drafts in sequence
   - Checks continuity across scene boundaries (does scene 5 pick up where scene 4 left off?)
   - Smooths transitions between scenes
   - Verifies consistent voice and tone
   - Checks that every beat from the scene outlines is covered
   - Identifies thin scenes (scenes that feel underwritten relative to their outline) and strengthens them
8. CC writes the final assembled document: `creative_output/creative_output.md`
   - This is THE narrative document — the single authoritative creative work
   - All scenes in order, fully written, screenplay/novel hybrid format
   - Individual scene drafts persist in `creative_output/scenes/` for reference
9. CC updates state:
   ```json
   {
     "currentSubPhase": "assembly",
     "status": "awaiting_review",
     "outputFile": "creative_output/creative_output.md",
     "workerDrafts": ["creative_output/scenes/scene_01_draft.md", "..."],
     "completedAt": "ISO-8601"
   }
   ```

CC waits for next message.

---

**Step 10 — Director Checkpoint 3: Final QA**

Director reads the complete `creative_output/creative_output.md` and performs final review:
- **Consistency**: Characters behave consistently throughout. Locations are described consistently. No contradictions.
- **Plot handling**: Story makes sense from start to finish. Setups pay off. No loose threads (unless intentional).
- **Overall quality**: Is this well-written? Does it achieve the tone/mood the user asked for? Does it match the genre expectations?
- **Stickiness compliance**: Final check that the permission level was respected throughout.
- **Completeness**: All scenes from the skeleton are present and fully written.

**If approved:** Director proceeds to Step 11 (present to user).
**If rejected:** Director sends specific revision notes to CC. CC determines what needs rewriting — may re-dispatch specific prose workers for affected scenes, then re-assemble.

---

**Step 11 — User Approval Gate**

Director triggers the UI approval gate:
1. Writes to `dispatch/updates/director_gate_phase1_creative.json`:
   ```json
   {
     "type": "gate",
     "phase": 1,
     "gate": "user_approval_creative_output",
     "status": "pending",
     "artifact": "creative_output/creative_output.md",
     "directorNotes": "Narrative passes QA — consistent, well-plotted, aligned to your source at stickiness level 3. 12 scenes, screenplay/novel hybrid format.",
     "timestamp": "ISO-8601"
   }
   ```
2. UI picks up this gate file → displays the **Creative Output Viewer**:
   - Full text display of `creative_output.md` with comfortable reading layout
   - Scene navigation sidebar (click to jump to any scene)
   - Director's notes summary at the top
   - **"Approve & Continue"** button
   - **"Request Changes"** button → opens feedback text area

**On user approval:**
- Backend writes approval to `dispatch/updates/director_gate_phase1_creative.json` → `status: "approved"`
- Director reads approval → updates manifest:
  - `phases.phase_1.status` → `"complete"`
  - `phases.phase_1.completedAt` → ISO-8601
  - `phases.phase_2.status` → `"ready"`
  - `status` → `"phase_1_complete"`
  - `version` incremented
- Director sends final message to CC session: "Phase 1 complete. Session closing."
- CC session ends
- Director proceeds to Phase 2

**On user rejection:**
- User provides feedback text
- Backend writes feedback to `dispatch/updates/user_feedback_phase1.json`:
  ```json
  {
    "phase": 1,
    "type": "revision_request",
    "feedback": "Scene 7 feels rushed — the confrontation between Sarah and James needs more buildup. Also, the ending is too abrupt, I want a more gradual resolution.",
    "timestamp": "ISO-8601"
  }
  ```
- Director reads feedback → interprets what needs to change:
  - If it's a plot/structure issue → Director sends CC back to sub-phase 1 (skeleton revision)
  - If it's a specific scene issue → Director sends CC to re-dispatch prose workers for those scenes, then re-assemble
  - If it's a tone/style issue → Director sends CC to assembly pass with adjusted direction
- Director writes revision directive to CC → orchestration layer sends message to CC session
- CC performs the revision → updates state → Director reviews again → cycle repeats
- After 3 full rejection cycles: Director surfaces via UI: "Would you like to adjust your stickiness level or provide more specific direction?"

---

### Music Video Pipeline — Phase 1 Divergence

Same session architecture and gating mechanics. Different creative output:

**CC Sub-Phase 1 — Skeleton** produces a visual screenplay skeleton:
- Audio section map: intro, verse 1, chorus 1, verse 2, chorus 2, bridge, outro (with estimated timestamps)
- Per-section visual concept (1-2 sentences of what the audience sees)
- Performer/character roster (if applicable)
- Location/set roster per section
- Energy/mood arc mapped to the music's dynamics
- Lyrics are transcribed verbatim — NEVER altered

**CC Sub-Phase 2 — Section Outlines** (sequential, mapped to audio timeline):
- One outline per audio section
- Visual direction for every moment within the section
- How visuals relate to lyrics and musical dynamics
- Transitions between sections

**CC Sub-Phase 3 — Full Visual Script** (parallel per section):
- Same screenplay/novel hybrid format, but structured around musical sections instead of narrative scenes:
  ```
  SECTION — VERSE 1 (0:15 - 0:52)
  AUDIO: "Walking through the ashes of what we made..."

  EXT. BURNED FIELD — GOLDEN HOUR

  A lone figure walks through a charred landscape. The ground
  is black but wildflowers push through in scattered clusters.
  Each step kicks up fine ash that catches the low sun.

  The camera follows from behind, slowly closing distance.
  We never see the face — just the silhouette against amber light.

  As the lyric "what we made" lands, the figure stops. Reaches
  down. Picks up a photograph, edges curled from heat.
  ```
- Lyrics are woven in as reference markers — the visuals are scripted around them
- All the same Director checkpoints and user approval gates apply

---

### Gating Mechanics — How Sessions Communicate

**File-based directive pattern (VYIO-inspired):**
1. CC completes a sub-phase → writes `state.json` with `status: "awaiting_review"` → stops and waits
2. Director polls/watches CC's `state.json` → detects status change
3. Director reads CC's output → performs review
4. Director writes `directive.json` with action (proceed/revise) and notes
5. Orchestration layer (backend) sends a follow-up message into CC's still-alive CLI session: "Director has reviewed. See directive.json."
6. CC reads directive → acts accordingly → updates state → cycle repeats

**The "skill" that sends messages into active sessions:**
The backend maintains a registry of active CLI session PIDs/handles. When Director (or any orchestrator) needs to send a message to a child session, the backend pipes the message into that session's stdin. This is the mechanical bridge between file-based state and live CLI sessions.

**Zero timeouts, zero polling loops in agents:**
Agents do NOT poll. They complete their work, write state, and stop. The orchestration layer (backend) handles the polling/watching of state files and message routing. Agents simply wait for their next input message.

**Orchestrator responsibility for failed sessions:**
If a child session crashes (process exits unexpectedly):
- Parent orchestrator detects the exit (backend notifies via session registry)
- Parent reads the child's `state.json` and `context.json` to determine last known state
- Parent re-spawns the child session with instructions to resume from checkpoint
- No timeout-based detection — process exit is the signal

---

### Files In
- `source_files/` — all user uploads + `onboarding_config.json`
- `project_manifest.json`

### Files Created / Modified
| File | Location | Purpose |
|---|---|---|
| `project_brief.md` | `logs/director/` | Director's interpretation of the project |
| `state.json` | `logs/director/` | Director's current state |
| `state.json` | `logs/creative_coordinator/` | CC's current sub-phase and status |
| `directive.json` | `logs/creative_coordinator/` | Latest directive from Director |
| `user_messages.json` | `logs/director/` | All user communication |
| `agent_comms.json` | `logs/director/` | All agent communication |
| `events.jsonl` | `logs/director/` | Director JSONL telemetry |
| `events.jsonl` | `logs/creative_coordinator/` | CC JSONL telemetry |
| `context.json` | `logs/creative_coordinator/` | Resumability checkpoint |
| `outline_skeleton.md` | `creative_output/` | Story skeleton with full scene breakdowns |
| `scene_{id}_outline.md` | `creative_output/scene_outlines/` | Detailed outline per scene |
| `scene_{id}_draft.md` | `creative_output/scenes/` | Individual prose drafts from workers |
| `creative_output.md` | `creative_output/` | **THE final narrative — screenplay/novel hybrid** |
| `director_clarification.json` | `dispatch/updates/` | Clarifying questions (if any) |
| `director_gate_phase1_brief.json` | `dispatch/updates/` | Project brief approval gate |
| `director_gate_phase1_creative.json` | `dispatch/updates/` | Creative output approval gate |
| `user_feedback_phase1.json` | `dispatch/updates/` | User revision feedback (if any) |
| `project_manifest.json` | Project root | Updated with phase_1 status on completion |

### Approval Gates (2)
1. **Project Brief Gate** (Step 3) — Director presents its understanding of the project. User confirms or edits direction. Lightweight gate — ensures alignment before creative work begins.
2. **Creative Output Gate** (Step 11) — User reads the full narrative. Approve or request changes. This is the major gate for Phase 1.

### Exit Conditions
- `creative_output/creative_output.md` exists and is approved by user
- `project_manifest.json` status is `phase_1_complete`
- CC session is closed
- Director session remains alive for Phase 2

### Handoff to Phase 2
Director is already running. On Phase 1 completion, Director reads the updated manifest, confirms `phase_1_complete`, and begins Phase 2 (Staging) immediately. No new session spawn needed for Director — Director spawns the Decomposer.

---

## PHASE 2: STAGING (Decomposition)

### Trigger
Phase 1 complete — user has approved the creative output.

### Owner
**Decomposer** (Opus CLI session, spawned by Director). The Decomposer is a dedicated analytical agent — it reads the creative work and translates it into structured data that all downstream agents and processes depend on.

### Pre-conditions
- `creative_output/creative_output.md` exists and is user-approved
- `project_manifest.json` status is `phase_1_complete`
- Director session is alive and running

### Session Architecture
```
Director CLI (already running, persistent)
  └── Decomposer CLI (spawned by Director, --dangerously-skip-permissions, 0 timeout, exits on completion)
```

### What the User Sees
No approval gate. This is a background processing step. The UI displays:
- A spinner/progress indicator
- Rotating tidbits to keep the user engaged while processing:
  - "Analyzing your story structure..."
  - "Identifying key visual moments..."
  - "Mapping characters across scenes..."
  - "Crafting dialogue direction for voice acting..."
  - "Building the frame-by-frame blueprint..."
  - "Extracting locations and props..."
- Progress can optionally show: "Processing scene 4 of 12..."

### Steps

---

**Step 1 — Director Spawns Decomposer**

Director spawns the Decomposer CLI session with instructions:
- Read `creative_output/creative_output.md` (the full screenplay/novel hybrid)
- Read `source_files/onboarding_config.json` (for stickiness, media type, style/genre/mood, output size)
- Read `project_manifest.json` (for project metadata)
- Read `creative_output/outline_skeleton.md` (for the structural blueprint — character roster, location roster, scene breakdown)
- Produce two output files: updated `project_manifest.json` and `dialogue.json`
- Also produce profile files for cast, locations, and props

Director updates its state:
```json
{
  "phase": 2,
  "subPhase": "decomposition",
  "status": "decomposer_working",
  "activeAgents": ["decomposer"]
}
```

---

**Step 2 — Decomposer Reads and Analyzes**

Decomposer reads the complete creative output end-to-end and builds its understanding of:
- Every scene, its location, its characters, its emotional arc
- Every dialogue line, who says it, the context around it, the emotional state of the speaker
- Every significant prop or object that appears
- The visual/cinematic direction embedded in the prose
- How scenes transition and flow

Decomposer also reads the skeleton for the structural blueprint — this gives it the scene breakdown, character roster, and location roster as a reference frame.

---

**Step 3 — Frame Decomposition**

Decomposer segments the creative output into frames. A frame is a single visual moment — one shot, one composition, one distinct image that will become a video clip.

**Frame segmentation rules:**
The Decomposer reads the prose and identifies natural frame boundaries using the F01–F18 formula categories:

| Formula | Type | Description |
|---|---|---|
| F01 | Character | Single character focus, emotional portrait |
| F02 | Character | Two-character interaction |
| F03 | Character | Group scene (3+) |
| F04 | Dialogue | Close-up speaking shot (single) |
| F05 | Dialogue | Over-shoulder dialogue exchange |
| F06 | Dialogue | Wide dialogue (characters + environment) |
| F07 | Environment | Establishing shot (full location) |
| F08 | Environment | Detail/atmosphere shot |
| F09 | Environment | Transition shot (moving between spaces) |
| F10 | Action | Character in motion |
| F11 | Action | Interaction with prop/object |
| F12 | Time | Time passage montage frame |
| F13 | Time | Flashback/memory frame |
| F14 | Music Video | Beat-synced visual |
| F15 | Music Video | Lyric visualization |
| F16 | Music Video | Performance shot |
| F17 | Transition | Narrative transition (fade concept, scene bridge) |
| F18 | Cinematic | Cinematic emphasis (slow push, rack focus, dramatic reveal) |

**How the Decomposer segments:**
- Each dialogue exchange becomes one or more dialogue frames (F04/F05/F06) depending on the number of speakers and the staging described in the prose
- Each location introduction becomes an establishing shot (F07)
- Action described in the prose maps to action frames (F10/F11)
- Atmospheric/descriptive prose maps to environment frames (F07/F08)
- Emotional close-ups described or implied map to character frames (F01/F02)
- Transitions between scenes or time jumps get transition frames (F09/F12/F13/F17)
- Cinematic direction in the prose ("the camera holds", "slow push into") maps to F18
- Music video sections use F14/F15/F16 based on whether the moment is beat-synced, lyric-visual, or performance

**Frame count per scene** is governed by the scene's complexity and the output size. The Decomposer uses judgment:
- A short, quiet dialogue scene might be 3-5 frames
- An action-heavy sequence might be 8-15 frames
- An establishing moment might be 1-2 frames

Each frame entry in the manifest:
```json
{
  "frameId": "f_001",
  "sceneId": "scene_01",
  "formulaTag": "F07",
  "castIds": ["cast_001_sarah"],
  "locationId": "loc_001_greenhouse",
  "propIds": ["prop_001_leather_journal"],
  "narrativeBeat": "Sarah pushes through the rusted door of the abandoned greenhouse. Morning light fractures through cracked glass panels.",
  "dialogueRef": null,
  "isDialogue": false,
  "sourceText": "The glass panels are fogged with decades of neglect. Morning light fractures through the cracks, casting prismatic shards across overgrown ferns that have claimed every surface. SARAH (30s, sharp eyes softened by exhaustion) pushes through the rusted door.",
  "status": "pending"
}
```

A dialogue frame:
```json
{
  "frameId": "f_003",
  "sceneId": "scene_01",
  "formulaTag": "F04",
  "castIds": ["cast_001_sarah"],
  "locationId": "loc_001_greenhouse",
  "propIds": ["prop_002_white_flower"],
  "narrativeBeat": "Sarah kneels beside the white flower and reads aloud from the letter.",
  "dialogueRef": "d_001",
  "isDialogue": true,
  "sourceText": "She kneels beside a single white flower growing through a crack in the concrete floor...",
  "status": "pending"
}
```

---

**Step 4 — Dialogue Extraction and Direction**

Decomposer extracts every dialogue line from the screenplay and formats it for ElevenLabs v3.

For each line, the Decomposer:
1. Reads the dialogue text as written
2. Reads the screenplay's parenthetical direction (if any)
3. Reads the prose context surrounding the line — what's happening, what the character is feeling, what just happened
4. Reads the character's arc and personality from the skeleton
5. Crafts rich, specific bracket directions that embed all of this context inline

Output: `dialogue.json` — an ordered array of every dialogue line in the project:

```json
{
  "dialogue": [
    {
      "dialogueId": "d_001",
      "sceneId": "scene_01",
      "frameId": "f_003",
      "speaker": "Sarah",
      "castId": "cast_001_sarah",
      "line": "[melancholic, grief mixed with fragile hope, whispered barely audible, she's reading someone else's handwritten words aloud from a letter — this means everything to her, voice should tremble slightly] If you're reading this, you found the garden. [pause, quieter now, she doesn't believe what comes next] That means you're ready.",
      "rawLine": "If you're reading this, you found the garden. That means you're ready.",
      "order": 1
    },
    {
      "dialogueId": "d_002",
      "sceneId": "scene_01",
      "frameId": "f_003",
      "speaker": "Sarah",
      "castId": "cast_001_sarah",
      "line": "[quiet disbelief, almost to herself, the word 'what' should hang in the air] Ready for what?",
      "rawLine": "Ready for what?",
      "order": 2
    },
    {
      "dialogueId": "d_003",
      "sceneId": "scene_01",
      "frameId": "f_005",
      "speaker": "Sarah",
      "castId": "cast_001_sarah",
      "line": "[controlled, masking urgency, clipped and businesslike — she's holding back everything she just felt, speaking into a phone] James. I need you to come see something.",
      "rawLine": "James. I need you to come see something.",
      "order": 3
    }
  ]
}
```

**Key rules for bracket direction:**
- All acting cues go inside `[]` inline with the text — no separate metadata fields
- Brackets can appear at the start of a line (sets overall tone) and mid-line (shifts delivery)
- Directions are freeform natural language — ElevenLabs v3 interprets them like stage directions
- Include: mood, emotion, delivery style, weight/importance, acting cues, physical context
- Be specific to the moment, not generic. "Sad" is weak. "Grief mixed with fragile hope, she's reading a dead person's letter" is strong.
- `rawLine` is kept clean for UI display, subtitles, and any non-TTS use

---

**Step 5 — Cast, Location, and Prop Profile Extraction**

While decomposing, the Decomposer also extracts structured profiles for every entity:

**Cast profiles** — one JSON per character: `cast/cast_{id}_{name}.json`
```json
{
  "castId": "cast_001_sarah",
  "name": "Sarah",
  "physicalDescription": "30s, sharp eyes softened by exhaustion, dark hair pulled back loosely, lean build",
  "personality": "Guarded, analytical, emotionally repressed but deeply feeling underneath. Uses control as armor.",
  "role": "protagonist",
  "arcSummary": "Starts closed off and running from grief. The garden forces her to confront what she lost. Ends choosing to stay and rebuild.",
  "relationships": [
    {"castId": "cast_002_james", "relationship": "Ex-partner, still trusts him but keeps distance"}
  ],
  "wardrobe": "Practical layers — jacket, boots, nothing decorative. The leather journal is always with her.",
  "firstAppearance": "scene_01",
  "scenesPresent": ["scene_01", "scene_02", "scene_03", "scene_07", "scene_10", "scene_12"],
  "dialogueLineCount": 34,
  "voiceNotes": "Low register, measured pacing, rarely raises voice. When emotional, she gets quieter not louder."
}
```

**Location profiles** — one JSON per location: `locations/loc_{id}_{name}.json`
```json
{
  "locationId": "loc_001_greenhouse",
  "name": "Abandoned Greenhouse",
  "description": "Glass panels fogged with decades of neglect. Morning light fractures through cracks casting prismatic shards. Overgrown ferns claim every surface. A single white flower grows through cracked concrete.",
  "atmosphere": "Decay and beauty coexisting. Humid, still, dust motes in light shafts. Quiet except for dripping water.",
  "narrativePurpose": "The emotional center of the story — where Sarah connects with what was lost and decides to rebuild.",
  "scenesUsed": ["scene_01", "scene_06", "scene_12"],
  "timeOfDayVariants": ["early_morning", "sunset", "night"],
  "moodPerScene": {
    "scene_01": "Discovery, tentative hope",
    "scene_06": "Confrontation, tension",
    "scene_12": "Resolution, warmth"
  }
}
```

**Prop profiles** — one JSON per significant prop: `props/prop_{id}_{name}.json`
```json
{
  "propId": "prop_001_leather_journal",
  "name": "Leather Journal",
  "description": "Worn leather journal, soft from years of handling. Contains handwritten notes and a folded letter tucked near the back.",
  "narrativeSignificance": "Carries the letter that drives the plot. Sarah treats it as armor — always pressed against her chest or in her jacket pocket.",
  "scenesUsed": ["scene_01", "scene_03", "scene_08", "scene_12"],
  "associatedCast": ["cast_001_sarah"]
}
```

---

**Step 6 — Manifest Update**

Decomposer writes all structured data into `project_manifest.json`:

```json
{
  "projectId": "sw_a3f8c1e9",
  "projectName": "The Last Garden",
  "status": "phase_2_complete",
  "version": 5,
  "phases": {
    "phase_0": { "status": "complete", "completedAt": "..." },
    "phase_1": { "status": "complete", "completedAt": "..." },
    "phase_2": { "status": "complete", "completedAt": "..." },
    "phase_3": { "status": "ready" }
  },
  "cast": [
    {
      "castId": "cast_001_sarah",
      "name": "Sarah",
      "role": "protagonist",
      "profilePath": "cast/cast_001_sarah.json",
      "compositePath": null,
      "voiceProfilePath": null
    }
  ],
  "locations": [
    {
      "locationId": "loc_001_greenhouse",
      "name": "Abandoned Greenhouse",
      "profilePath": "locations/loc_001_greenhouse.json",
      "primaryImagePath": null
    }
  ],
  "props": [
    {
      "propId": "prop_001_leather_journal",
      "name": "Leather Journal",
      "profilePath": "props/prop_001_leather_journal.json",
      "imagePath": null
    }
  ],
  "frames": [
    {
      "frameId": "f_001",
      "sceneId": "scene_01",
      "formulaTag": "F07",
      "castIds": ["cast_001_sarah"],
      "locationId": "loc_001_greenhouse",
      "propIds": ["prop_001_leather_journal"],
      "narrativeBeat": "Sarah pushes through the rusted door...",
      "dialogueRef": null,
      "isDialogue": false,
      "sourceText": "The glass panels are fogged...",
      "generatedImagePath": null,
      "videoClipPath": null,
      "audioSegmentPath": null,
      "status": "pending"
    }
  ],
  "dialoguePath": "dialogue.json",
  "cost": { "..." }
}
```

---

**Step 7 — Decomposer Completes**

Decomposer writes its state:
```json
{
  "status": "complete",
  "framesGenerated": 47,
  "dialogueLinesExtracted": 89,
  "castProfilesCreated": 5,
  "locationProfilesCreated": 8,
  "propProfilesCreated": 12,
  "completedAt": "ISO-8601"
}
```

Decomposer session exits. Director detects completion, reads updated manifest, verifies all outputs exist.

---

### Decomposer State Files
- `logs/decomposer/state.json` — progress and completion status
- `logs/decomposer/events.jsonl` — structured JSONL telemetry
- `logs/decomposer/context.json` — resumability checkpoint (if crashed mid-process)

### Files In
| File | Purpose |
|---|---|
| `creative_output/creative_output.md` | The screenplay/novel hybrid to decompose |
| `creative_output/outline_skeleton.md` | Structural blueprint (character roster, scene breakdown) |
| `source_files/onboarding_config.json` | Stickiness, media type, style/genre/mood |
| `project_manifest.json` | Project metadata |

### Files Created / Modified
| File | Location | Purpose |
|---|---|---|
| `project_manifest.json` | Project root | Updated with full frames[], cast[], locations[], props[] arrays |
| `dialogue.json` | Project root | All dialogue with inline ElevenLabs bracket directions |
| `cast_{id}_{name}.json` | `cast/` | One structured profile per character |
| `loc_{id}_{name}.json` | `locations/` | One structured profile per location |
| `prop_{id}_{name}.json` | `props/` | One structured profile per significant prop |
| `state.json` | `logs/decomposer/` | Decomposer progress/completion |
| `events.jsonl` | `logs/decomposer/` | JSONL telemetry |
| `context.json` | `logs/decomposer/` | Resumability checkpoint |

### Approval Gate
None — this is a background processing step. No user interaction required.

### Exit Conditions
- `project_manifest.json` contains populated `frames[]`, `cast[]`, `locations[]`, `props[]` arrays
- `dialogue.json` exists with all dialogue lines formatted with inline bracket directions
- All cast, location, and prop profile JSONs exist in their respective directories
- Decomposer session has exited cleanly

### Music Video Divergence
- Frames map to audio timeline sections (timestamps from beat map) instead of narrative beats
- F14/F15/F16 formulas are used for beat-synced, lyric, and performance frames
- Dialogue extraction becomes lyric extraction — lyrics are NOT altered but get visual-sync bracket cues
- If the music video includes spoken performer lines, those get full dialogue treatment

### Handoff to Phase 3
Director is already running. On Phase 2 completion, Director reads the updated manifest with all structured data and proceeds to Phase 3 (formerly Phase 2: Cast & Location Profiles — now refocused as the visual/voice asset creation phase since profiles already exist).

---

## PHASE 3: VISUAL & VOICE ASSET GENERATION

### Trigger
Phase 2 (Staging) complete — Decomposer has produced all profiles, frames, and dialogue. User sees the spinner lift.

### Owner
**Director** orchestrates. **Scene Coordinator** (Opus CLI session) generates images. **Voice Director** (Opus CLI session) creates voices and generates test dialogue. Both run in parallel after the user triggers generation.

### Pre-conditions
- `project_manifest.json` status is `phase_2_complete` with populated `cast[]`, `locations[]`, `props[]`, `frames[]`
- `dialogue.json` exists with all lines, bracket directions, and raw lines
- All profile JSONs exist: `cast/*.json`, `locations/*.json`, `props/*.json`
- Director session is alive and running

### Session Architecture
```
Director CLI (already running, persistent)
  ├── Scene Coordinator CLI (--dangerously-skip-permissions, 0 timeout, persistent for Phase 3)
  └── Voice Director CLI (--dangerously-skip-permissions, 0 timeout, persistent for Phase 3)
```

All sessions are full CLI sessions with programmatic terminal capabilities — they can read/write any file in the project, execute shell commands, call external APIs. They are given role guidance and a predetermined task via system prompt but operate autonomously within that scope. This is the same architecture as Phase 1 sessions.

---

### Steps

---

**Step 1 — Director Debrief (UI entry point)**

The Phase 2 spinner lifts. Director reads the updated manifest and writes a natural-language debrief message to `dispatch/updates/phase3_debrief.json`:

```json
{
  "type": "debrief",
  "phase": 3,
  "message": "Your story has been broken down into 47 visual frames across 12 scenes. I identified 5 characters, 8 locations, and 12 props from the screenplay. Below you'll see cards for each — right now they have names and descriptions only. If you have reference images for how a character should look, what a location looks like, or what a prop is — drag and drop them onto the cards now. Anything you don't provide, the Scene Coordinator will generate for you and the Voice Director will craft unique voices for each speaking character.",
  "counts": {
    "frames": 47,
    "scenes": 12,
    "cast": 5,
    "locations": 8,
    "props": 12,
    "speakingCharacters": 3,
    "dialogueLines": 89
  },
  "timestamp": "ISO-8601"
}
```

The UI renders this message at the top of the Phase 3 view. Below it: the entity card dashboard.

---

**Step 2 — Pre-Generation Review (before "Begin Generation" button)**

The UI renders entity cards parsed from the Decomposer's profile JSONs and manifest arrays. **No images exist yet. No voice exists yet.** Cards are text-only with upload drop zones.

**Cast Tab** — one card per entry in `manifest.cast[]`:
- Name + role badge (`protagonist`, `antagonist`, `supporting`, `minor`)
- Physical description (from `cast/{castId}.json` → `physicalDescription`)
- Personality summary (from profile → `personality`)
- Arc summary (from profile → `arcSummary`)
- Wardrobe notes (from profile → `wardrobe`)
- Voice notes (from profile → `voiceNotes`)
- Scenes present count + dialogue line count
- All text fields are **editable inline** — user can modify any field and the backend writes changes directly to the profile JSON
- **Empty image drop zone**: "Drop reference image here" — prominent, clear visual affordance

**Locations Tab** — one card per entry in `manifest.locations[]`:
- Name
- Description + atmosphere (from `locations/{locationId}.json`)
- Narrative purpose
- Scenes used list with mood per scene
- **Empty image drop zone**

**Props Tab** — one card per entry in `manifest.props[]`:
- Name
- Description + narrative significance (from `props/{propId}.json`)
- Associated cast + scenes used
- **Empty image drop zone**

**Dialogue Tab** — `dialogue.json` parsed into readable cards:
- Speaker name + cast role badge
- `rawLine` text (the clean dialogue, no brackets)
- Scene reference label
- Audio playback controls — **present but disabled** (grayed out, no audio yet)
- Lines ordered by `order` field

---

**Step 3 — User Image Uploads (hot insertion)**

When a user drags and drops an image onto a card, the backend handles it immediately:

**Cast image upload:**
1. Backend receives file → converts to PNG if needed
2. Renames to canonical path: `cast/user_references/{castId}_user.png`
   - Example: `cast/user_references/cast_001_sarah_user.png`
3. Updates `manifest.cast[]` entry:
   ```json
   {
     "castId": "cast_001_sarah",
     "userReferencePath": "cast/user_references/cast_001_sarah_user.png",
     "compositeStatus": "user_uploaded",
     "originalUploadName": "sarah_photo.jpg"
   }
   ```
4. Card updates **live** — uploaded image appears instantly on the card

**Location image upload:**
1. Renames to: `locations/user_references/{locationId}_user.png`
   - Example: `locations/user_references/loc_001_greenhouse_user.png`
2. Updates `manifest.locations[]` entry:
   ```json
   {
     "locationId": "loc_001_greenhouse",
     "userReferencePath": "locations/user_references/loc_001_greenhouse_user.png",
     "imageStatus": "user_uploaded",
     "originalUploadName": "greenhouse_ref.jpg"
   }
   ```
3. Card updates live

**Prop image upload:**
1. Renames to: `props/user_references/{propId}_user.png`
   - Example: `props/user_references/prop_001_leather_journal_user.png`
2. Updates `manifest.props[]` entry:
   ```json
   {
     "propId": "prop_001_leather_journal",
     "userReferencePath": "props/user_references/prop_001_leather_journal_user.png",
     "imageStatus": "user_uploaded",
     "originalUploadName": "journal.png"
   }
   ```
3. Card updates live

User can upload images for some entities, all entities, or no entities. There is no requirement to upload anything.

---

**Step 4 — "Begin Generation" Button (Gate)**

User has uploaded what they have and optionally edited profile text fields. User clicks **"Begin Generation"**.

Backend writes `dispatch/updates/gate_phase3_begin.json`:
```json
{
  "type": "gate",
  "phase": 3,
  "gate": "begin_generation",
  "status": "approved",
  "timestamp": "ISO-8601"
}
```

Director reads the gate file, re-reads all profile JSONs (which may have been edited by the user), re-reads the manifest (which has `userReferencePath` entries for any uploads), and spawns both agents in parallel.

Director updates state:
```json
{
  "phase": 3,
  "subPhase": "generation",
  "status": "agents_working",
  "activeAgents": ["scene_coordinator", "voice_director"]
}
```

---

**Step 5 — Scene Coordinator: Image Generation (parallel with VD)**

Director spawns SC CLI session. SC's system prompt includes:
- Role: "You are the Scene Coordinator. You generate visual reference images for all cast, locations, and props in this project."
- State folder: `logs/scene_coordinator/`
- Full Flux 2 Pro API instructions (detailed below in the Flux 2 Pro API Reference section)
- Instruction to read all profiles, `onboarding_config.json` (for media type, style/genre/mood), and the manifest
- Instruction to check `userReferencePath` on each entity — skip generation for entities with user uploads
- Generation order and quality expectations

**SC Step 5a — Visual Analysis**

SC reads all profiles + `creative_output/creative_output.md` + `onboarding_config.json` and produces `logs/scene_coordinator/visual_analysis.json`:
```json
{
  "mediaType": "anime",
  "styleDirection": ["cinematic", "dreamlike"],
  "genreInfluence": ["drama", "sci-fi"],
  "moodPalette": ["melancholic", "mysterious"],
  "visualTonePerAct": {
    "act1_scenes_01_04": "Cool blues, muted palette, diffused light",
    "act2_scenes_05_08": "Warmer tones creeping in, golden hour contrast",
    "act3_scenes_09_12": "Full warmth, saturated greens, natural light"
  },
  "generationPriority": ["mood_001", "cast_001_sarah", "loc_001_greenhouse", "cast_002_james", "..."],
  "entitiesToSkip": ["cast_003_elena"],
  "skipReason": { "cast_003_elena": "user_uploaded" }
}
```

**SC Step 5b — Generation (in priority order)**

For each entity WITHOUT a `userReferencePath`:

1. **Mood boards first** → establish visual language
   - SC crafts prompt from style/genre/mood tags + media type + visual tone
   - Calls Flux 2 Pro API (`fal-ai/flux-pro/v2`) → evaluates result against mood intent
   - Writes to: `assets/active/mood/mood_{nnn}.png`
   - Updates manifest: `mood[].imagePath`

2. **Cast composites** (protagonist first, then by `dialogueLineCount` descending)
   - SC reads `cast/{castId}.json` → `physicalDescription`, `wardrobe`, `personality`
   - Crafts prompt incorporating: physical traits, wardrobe, personality visible in expression/posture, media type aesthetic (anime style vs photorealistic), mood board reference
   - Calls Flux 2 Pro API (`fal-ai/flux-pro/v2`) → evaluates: does the image match the description, the media type, the project's visual tone?
   - Pass → write to: `cast/composites/{castId}_ref.png`
     - Example: `cast/composites/cast_001_sarah_ref.png`
   - Fail → re-prompt with adjusted approach (max 3 attempts)
   - **Hot insertion**: backend detects file write → pushes image to UI via WebSocket → card updates live
   - Updates manifest:
     ```json
     {
       "castId": "cast_001_sarah",
       "compositePath": "cast/composites/cast_001_sarah_ref.png",
       "compositeStatus": "generated",
       "compositeVersion": 1
     }
     ```

3. **Location primary views**
   - SC reads `locations/{locationId}.json` → `description`, `atmosphere`, `moodPerScene`
   - Crafts prompt for the location's canonical appearance
   - Calls Flux 2 Pro API (`fal-ai/flux-pro/v2`) → evaluates
   - Writes to: `locations/primary/{locationId}.png`
     - Example: `locations/primary/loc_001_greenhouse.png`
   - Hot insertion → card updates live
   - Updates manifest:
     ```json
     {
       "locationId": "loc_001_greenhouse",
       "primaryImagePath": "locations/primary/loc_001_greenhouse.png",
       "imageStatus": "generated",
       "imageVersion": 1
     }
     ```

4. **Props**
   - SC reads `props/{propId}.json` → `description`, `narrativeSignificance`
   - Crafts prompt with prop in isolation or in context of its primary scene
   - Calls Flux 2 Pro API (`fal-ai/flux-pro/v2`) → evaluates
   - Writes to: `props/generated/{propId}.png`
     - Example: `props/generated/prop_001_leather_journal.png`
   - Hot insertion → card updates live
   - Updates manifest:
     ```json
     {
       "propId": "prop_001_leather_journal",
       "imagePath": "props/generated/prop_001_leather_journal.png",
       "imageStatus": "generated",
       "imageVersion": 1
     }
     ```

SC updates its state on each completed entity. When all entities are done:
```json
{
  "status": "complete",
  "moodBoardsGenerated": 3,
  "castCompositesGenerated": 4,
  "castCompositesSkipped": 1,
  "locationsGenerated": 8,
  "propsGenerated": 12,
  "completedAt": "ISO-8601"
}
```

---

**Step 6 — Voice Director: Voice Creation + Test Dialogue (parallel with SC)**

Director spawns VD CLI session. VD's system prompt includes:
- Role: "You are the Voice Director. You create unique voices for each speaking character and generate test dialogue samples."
- State folder: `logs/voice_director/`
- Full ElevenLabs API instructions (detailed below in the ElevenLabs API Reference section)
- Instruction to read cast profiles, `dialogue.json`, and `onboarding_config.json`

VD reads all cast profiles and `dialogue.json`. For each **speaking character** (characters where `dialogueLineCount > 0` in their profile):

**VD Step 6a — Craft Voice Description**

VD reads the cast profile and constructs a voice description string (20-1000 chars). The description MUST begin with an **audio quality prefix** that ensures all voices sound like they belong in the same production. The prefix is determined by the `mediaType` from `onboarding_config.json`:

**Audio quality prefixes by media type:**
| Media Type | Prefix |
|---|---|
| `anime` | "Studio-quality voice-over booth recording, clean and isolated, no room ambience, close microphone placement, consistent with professional anime dubbing." |
| `2d_cartoon` | "Studio-quality voice-over booth recording, clean and isolated, no room ambience, close microphone placement, consistent with professional animation voice-over." |
| `3d_animation` | "Studio-quality voice-over booth recording, clean and isolated, no room ambience, close microphone placement, consistent with professional animated feature voice capture." |
| `live_action` | "Clean studio recording with subtle natural room presence, warm and grounded, sounds like professional actors recorded together in a controlled environment, consistent acoustic space." |
| `realistic_3d` | "Clean studio recording with subtle natural room presence, warm and grounded, sounds like professional actors in a controlled acoustic environment, slight natural reverb." |
| `mixed_reality` | "Clean studio recording, neutral acoustic space, no strong room character, balanced between intimate voice-over and natural room presence." |

VD prepends the appropriate prefix, then appends the character-specific voice traits:

Example for Sarah in an `anime` project:
```
"Studio-quality voice-over booth recording, clean and isolated, no room ambience, close microphone placement, consistent with professional anime dubbing. Female, early 30s, low-to-mid register. Measured and controlled delivery — she speaks like someone who chooses every word carefully. Slight huskiness from exhaustion. When emotional, she gets quieter rather than louder. American English, no strong regional accent. Calm surface with tension underneath."
```

Example for James in a `live_action` project:
```
"Clean studio recording with subtle natural room presence, warm and grounded, sounds like professional actors recorded together in a controlled environment, consistent acoustic space. Male, mid-30s, warm baritone. Relaxed and unhurried, the kind of voice that makes people lean in. Slight Southern American softness. Direct and honest — he doesn't perform emotions, they just come through. Gets gruff when protective."
```

VD writes the description to its state for reference.

**VD Step 6b — Generate Voice Previews (ElevenLabs API)**

For each speaking character, VD selects a representative dialogue line from `dialogue.json` — a line that demonstrates the character's typical delivery, not their most extreme emotional moment. VD uses the `rawLine` (clean text without brackets) for the preview sample.

**API Call — Generate Voice Previews:**
```
POST https://api.elevenlabs.io/v1/text-to-voice/design

Headers:
  xi-api-key: {ELEVENLABS_API_KEY}
  Content-Type: application/json

Body:
{
  "voice_description": "{quality_prefix + character voice traits}",
  "model_id": "eleven_ttv_v3",
  "text": "{rawLine from selected dialogue entry}",
  "auto_generate_text": false,
  "loudness": 0.5,
  "guidance_scale": 5,
  "seed": null
}
```

**Expected Response:**
```json
{
  "previews": [
    {
      "audio_base_64": "{base64-encoded MP3 audio data}",
      "generated_voice_id": "preview_abc123",
      "media_type": "audio/mpeg",
      "duration_secs": 4.2
    },
    {
      "audio_base_64": "{base64-encoded MP3 audio data}",
      "generated_voice_id": "preview_def456",
      "media_type": "audio/mpeg",
      "duration_secs": 4.1
    },
    {
      "audio_base_64": "{base64-encoded MP3 audio data}",
      "generated_voice_id": "preview_ghi789",
      "media_type": "audio/mpeg",
      "duration_secs": 4.3
    }
  ],
  "text": "If you're reading this, you found the garden. That means you're ready."
}
```

Returns 3 voice preview options. Each has a temporary `generated_voice_id` (used only for saving the voice later, NOT usable for TTS directly) and base64-encoded audio.

**VD Step 6c — Save Previews to Disk + Present to User**

VD decodes all 3 `audio_base_64` values and writes them as MP3 files:
- `logs/voice_director/previews/{castId}_preview_1.mp3`
- `logs/voice_director/previews/{castId}_preview_2.mp3`
- `logs/voice_director/previews/{castId}_preview_3.mp3`

VD writes preview state to `logs/voice_director/state.json`:
```json
{
  "voicePreviews": {
    "cast_001_sarah": {
      "status": "awaiting_user_choice",
      "voiceDescription": "Studio-quality voice-over booth recording... Female, early 30s...",
      "sampleDialogueId": "d_001",
      "sampleRawLine": "If you're reading this, you found the garden. That means you're ready.",
      "previews": [
        {
          "previewNum": 1,
          "generatedVoiceId": "preview_abc123",
          "audioPath": "logs/voice_director/previews/cast_001_sarah_preview_1.mp3"
        },
        {
          "previewNum": 2,
          "generatedVoiceId": "preview_def456",
          "audioPath": "logs/voice_director/previews/cast_001_sarah_preview_2.mp3"
        },
        {
          "previewNum": 3,
          "generatedVoiceId": "preview_ghi789",
          "audioPath": "logs/voice_director/previews/cast_001_sarah_preview_3.mp3"
        }
      ]
    }
  }
}
```

**Hot insertion**: Backend detects VD state update → pushes to UI via WebSocket. The cast card for this character now shows a **voice selection section**: 3 playable audio previews with "Select" buttons + a "Regenerate Voice" button with text input field.

VD does NOT wait for user selection before moving to the next character. VD continues generating previews for all speaking characters in sequence. User selections can come in any order, asynchronously.

**VD Step 6d — User Voice Selection (UI interaction)**

User listens to all 3 previews on a character's card. Three possible actions:

**Action A — User selects a preview:**
UI writes to `dispatch/updates/voice_choice_{castId}.json`:
```json
{
  "castId": "cast_001_sarah",
  "action": "select",
  "chosenPreview": 2,
  "generatedVoiceId": "preview_def456",
  "timestamp": "ISO-8601"
}
```
Backend pipes message to VD session: "User selected voice preview 2 for cast_001_sarah. See dispatch/updates/voice_choice_cast_001_sarah.json."

**Action B — User requests regeneration:**
UI writes to `dispatch/updates/voice_choice_{castId}.json`:
```json
{
  "castId": "cast_001_sarah",
  "action": "regenerate",
  "feedback": "Sounds too old, make her younger and breathier",
  "timestamp": "ISO-8601"
}
```
Backend pipes message to VD session. VD reads feedback → adjusts `voice_description` (keeps the quality prefix, modifies the character traits) → calls `/v1/text-to-voice/design` again → 3 new previews. Prior previews are archived:
- Move to: `logs/voice_director/previews/archive/{castId}_round1_preview_{1-3}.mp3`
- New previews write to: `logs/voice_director/previews/{castId}_preview_{1-3}.mp3`
- VD updates state → UI hot-inserts new previews on the card

Max 3 regeneration rounds per character. After 3: VD surfaces via Director: "Voice generation for {name} has been regenerated 3 times. Please select the best available option or provide a specific voice reference."

**Action C — User does nothing yet:**
VD continues to other characters. This character's previews remain playable on the card, awaiting selection.

**VD Step 6e — Save Chosen Voice (permanent)**

When user selects a preview, VD saves it as a permanent ElevenLabs voice:

**API Call — Save Voice:**
```
POST https://api.elevenlabs.io/v1/text-to-voice

Headers:
  xi-api-key: {ELEVENLABS_API_KEY}
  Content-Type: application/json

Body:
{
  "voice_name": "ScreenWire_{projectId}_{castId}",
  "voice_description": "{the full voice_description used for generation}",
  "generated_voice_id": "{the temporary generatedVoiceId from the selected preview}",
  "labels": {
    "project": "sw_a3f8c1e9",
    "character": "Sarah",
    "castId": "cast_001_sarah",
    "mediaType": "anime"
  }
}
```

**Expected Response:**
```json
{
  "voice_id": "pNInz6obpgDQGcFmaJgB",
  "name": "ScreenWire_sw_a3f8c1e9_cast_001_sarah",
  "category": "generated",
  "labels": {
    "project": "sw_a3f8c1e9",
    "character": "Sarah",
    "castId": "cast_001_sarah",
    "mediaType": "anime"
  }
}
```

The returned `voice_id` is **permanent** — this is the ID used for ALL future TTS calls for this character. VD stores it immediately.

**VD Step 6f — Generate Test Dialogue Line**

VD picks a **different** dialogue line from `dialogue.json` for this character (not the preview sample line — a line that demonstrates range). VD uses the **full line with `[bracket]` directions** this time, to test that the voice handles acting cues correctly.

**API Call — Text-to-Speech:**
```
POST https://api.elevenlabs.io/v1/text-to-speech/{voice_id}

Headers:
  xi-api-key: {ELEVENLABS_API_KEY}
  Content-Type: application/json
Query Parameters:
  output_format=mp3_44100_128

Body:
{
  "text": "[controlled, masking urgency, clipped and businesslike — she's holding back everything she just felt, speaking into a phone] James. I need you to come see something.",
  "model_id": "eleven_v3",
  "voice_settings": {
    "stability": 0.5,
    "similarity_boost": 0.75,
    "style": 0.0,
    "speed": 1.0
  }
}
```

**Response:** Raw MP3 binary (audio/mpeg).

**Important — ElevenLabs v3 Bracket Notation:**
The `model_id` MUST be `"eleven_v3"` for bracket directions to work. The v3 model interprets `[text inside brackets]` as stage directions / acting cues — it does NOT speak the bracketed text, it uses it to modulate delivery. Brackets can appear:
- At the start of a line: sets overall tone for what follows
- Mid-line: shifts delivery for the next portion
- Multiple times: creates emotional arc within a single line

The bracket content is freeform natural language. Be specific to the moment:
- Weak: `[sad]`
- Strong: `[grief mixed with fragile hope, she's reading a dead person's letter aloud, voice should tremble slightly]`

The `rawLine` field in `dialogue.json` is kept WITHOUT brackets for UI display and subtitles. The `line` field WITH brackets is what gets sent to the TTS API.

VD writes the test audio to the canonical dialogue audio path:
- `audio/dialogue/{dialogueId}.mp3`
- Example: `audio/dialogue/d_003.mp3`

This is NOT a throwaway test file — it is a real dialogue line saved to its permanent canonical path, usable by downstream phases. VD is doing real production work, not just auditions.

**VD Step 6g — Write Voice Profile + Update Manifest**

VD writes a voice profile file: `logs/voice_director/voice_profiles/{castId}_voice.json`
```json
{
  "castId": "cast_001_sarah",
  "characterName": "Sarah",
  "voiceId": "pNInz6obpgDQGcFmaJgB",
  "voiceName": "ScreenWire_sw_a3f8c1e9_cast_001_sarah",
  "voiceDescription": "Studio-quality voice-over booth recording, clean and isolated... Female, early 30s, low-to-mid register...",
  "qualityPrefix": "Studio-quality voice-over booth recording, clean and isolated, no room ambience, close microphone placement, consistent with professional anime dubbing.",
  "voiceSettings": {
    "stability": 0.5,
    "similarity_boost": 0.75,
    "style": 0.0,
    "speed": 1.0
  },
  "modelId": "eleven_v3",
  "testDialogueId": "d_003",
  "testAudioPath": "audio/dialogue/d_003.mp3",
  "selectedPreviewNum": 2,
  "regenerationRounds": 0,
  "createdAt": "ISO-8601"
}
```

VD updates manifest:
```json
{
  "castId": "cast_001_sarah",
  "voiceId": "pNInz6obpgDQGcFmaJgB",
  "voiceProfilePath": "logs/voice_director/voice_profiles/cast_001_sarah_voice.json",
  "voiceStatus": "confirmed"
}
```

**Hot insertion**: Cast card updates live — voice section changes from "3 previews" to "Voice confirmed ✓" + play button for the test dialogue line. Dialogue tab also updates: the `d_003` entry now has a playable audio clip.

VD repeats steps 6a-6g for every speaking character. VD updates its overall state as each character completes.

When all speaking characters have confirmed voices:
```json
{
  "status": "complete",
  "voicesCreated": 3,
  "testDialoguesGenerated": 3,
  "totalRegenerationRounds": 1,
  "completedAt": "ISO-8601"
}
```

---

**Step 7 — Live UI State During Generation**

The UI is a live-updating dashboard. Events push via WebSocket as they occur:

| Event | UI Update |
|---|---|
| Phase 3 opens | Text-only cards from Decomposer data + Director debrief message |
| User drops image on card | Image appears instantly on that card |
| User edits a profile field | Field saves inline to profile JSON |
| User clicks "Begin Generation" | Progress indicator appears on each card without user upload |
| SC generates mood_001 | Mood board strip updates with new image |
| SC generates cast_001 image | Image populates on Sarah's card live |
| SC generates loc_001 image | Image populates on greenhouse card live |
| SC generates prop_001 image | Image populates on journal card live |
| VD produces previews for cast_001 | 3 play buttons + select buttons appear on Sarah's card |
| User selects voice option 2 for cast_001 | Selected badge on card, VD saves voice + generates test line |
| VD test dialogue audio ready for cast_001 | Play button updates to confirmed test line |
| VD produces previews for cast_002 | 3 play buttons appear on James's card |
| SC finishes all images | Image progress indicators clear |
| VD finishes all voices (after user selections) | Voice progress indicators clear |
| All entities complete | "Approve All & Continue" button enables |

---

**Step 8 — Archival System**

When any asset is regenerated (user clicks "Regenerate" on a card after generation):

**Image regeneration:**
1. Current image moves to archive: `{entity_dir}/archive/{entityId}_ref_v{n}.png`
   - Example: `cast/composites/archive/cast_001_sarah_ref_v1.png`
2. New generation writes to canonical path: `cast/composites/cast_001_sarah_ref.png`
3. Manifest `compositeVersion` incremented

**User upload replacing a generated image:**
1. Generated image archives: `cast/composites/archive/cast_001_sarah_ref_v{n}.png`
2. User upload saves to: `cast/user_references/cast_001_sarah_user.png`
3. Manifest: `compositeStatus` → `"user_uploaded"`, `userReferencePath` set

**Voice regeneration:**
1. Prior previews move to: `logs/voice_director/previews/archive/{castId}_round{n}_preview_{1-3}.mp3`
2. New previews write to: `logs/voice_director/previews/{castId}_preview_{1-3}.mp3`
3. If a permanent voice was already saved and user wants complete redo: the old `voice_id` remains in ElevenLabs (API doesn't have delete — it's just unused), new voice gets a new `voice_id`

**Archive naming convention:**
```
{original_dir}/archive/{entityId}_{asset_type}_v{version_number}.{ext}
```
Version numbers are sequential starting at 1. The canonical (non-archived) path is always the current/active version.

---

**Step 9 — Approval Gate**

Both SC and VD have completed their work. All entities have images (generated or user-uploaded). All speaking characters have confirmed voices with test dialogue audio. Director aggregates completion and writes the approval gate:

```json
{
  "type": "gate",
  "phase": 3,
  "gate": "user_approval_assets",
  "status": "pending",
  "summary": "All visual references and voices are ready for review.",
  "stats": {
    "castImages": { "generated": 4, "userUploaded": 1, "total": 5 },
    "locationImages": { "generated": 8, "total": 8 },
    "propImages": { "generated": 12, "total": 12 },
    "voices": { "created": 3, "total": 3 },
    "moodBoards": 3
  },
  "timestamp": "ISO-8601"
}
```

**Per-card actions available throughout (even before final approval):**
- **"Regenerate Image"** (with optional text notes) → Director dispatches SC to re-generate that specific entity's image. Prior image archives.
- **"Upload Replacement"** → drag-drop overrides the current image (generated or prior upload). Prior image archives.
- **"Regenerate Voice"** (with text feedback) → Director sends message to VD session → VD adjusts voice description and re-runs voice design for that character
- Max 3 regeneration rounds per individual asset (image or voice). After 3: Director surfaces message: "This asset has been regenerated 3 times. Would you like to upload your own reference or select from the available options?"

**"Approve All & Continue"** button — only enables when:
- Every entry in `manifest.cast[]` has either `compositePath` or `userReferencePath` set (non-null)
- Every speaking cast member has `voiceId` set (non-null) and `voiceStatus: "confirmed"`
- Every entry in `manifest.locations[]` has either `primaryImagePath` or `userReferencePath` set
- Every entry in `manifest.props[]` has either `imagePath` or `userReferencePath` set

**On approval:**
- Backend writes approval: `dispatch/updates/gate_phase3_assets.json` → `status: "approved"`
- Director reads approval → updates manifest:
  - `phases.phase_3.status` → `"complete"`
  - `phases.phase_3.completedAt` → ISO-8601
  - `phases.phase_4.status` → `"ready"`
  - `version` incremented
- Director sends final messages to SC and VD sessions: "Phase 3 complete. Session closing."
- SC and VD sessions end
- Preview files in `logs/voice_director/previews/` can be cleaned (permanent voices are saved in ElevenLabs, referenced by `voice_id`)
- Director proceeds to Phase 4

**On per-card rejection during review:**
- User clicks "Regenerate" on specific cards with notes
- Director dispatches targeted regen to SC (images) or VD (voice)
- Only the affected asset regenerates — everything else stays
- Card updates live when new asset is ready
- User can re-approve once satisfied

---

### ElevenLabs API Reference (for agent instructions)

This section MUST be included in the Voice Director's system prompt or project instructions, as the VD agent will not have external API documentation access. The VD is a CLI session — it has terminal capabilities and can make HTTP requests via `curl` or similar tools.

**Authentication:**
All ElevenLabs API calls require the header: `xi-api-key: {ELEVENLABS_API_KEY}`
The API key is stored in the project's environment or config. VD reads it from `config/api_keys.json` or environment variable `ELEVENLABS_API_KEY`.

**Base URL:** `https://api.elevenlabs.io`

**Endpoint 1 — Design Voice (generate previews from description):**
```
POST /v1/text-to-voice/design
Content-Type: application/json

{
  "voice_description": string (20-1000 chars, REQUIRED),
  "model_id": "eleven_ttv_v3" (recommended),
  "text": string (100-1000 chars, sample text for preview),
  "auto_generate_text": false,
  "loudness": 0.5,
  "guidance_scale": 5 (0-100, lower = more creative, higher = stricter to prompt)
}

Response 200:
{
  "previews": [
    {
      "audio_base_64": string (base64 MP3),
      "generated_voice_id": string (TEMPORARY, only for saving),
      "media_type": "audio/mpeg",
      "duration_secs": float
    }
  ],
  "text": string
}
```
Returns a list of voice previews (typically 3, but count may vary). The `generated_voice_id` is temporary — it can ONLY be used in the save endpoint below. It is NOT a permanent voice ID and CANNOT be used for TTS. VD must handle a variable number of previews in the UI presentation.

**Endpoint 2 — Save Voice (create permanent voice from preview):**
```
POST /v1/text-to-voice
Content-Type: application/json

{
  "voice_name": string (REQUIRED),
  "voice_description": string (20-1000 chars, REQUIRED),
  "generated_voice_id": string (REQUIRED, from design endpoint),
  "labels": { key: value } (optional metadata)
}

Response 200:
{
  "voice_id": string (PERMANENT, use this for all TTS),
  "name": string,
  "category": "generated",
  "labels": { ... }
}
```
The `voice_id` in the response is the permanent identifier. Store it. Use it for all TTS calls.

**Endpoint 3 — Text-to-Speech (single voice, generate audio from text + voice):**
```
POST /v1/text-to-speech/{voice_id}?output_format=mp3_44100_128
Content-Type: application/json

{
  "text": string (REQUIRED, supports [bracket] directions with v3),
  "model_id": "eleven_v3" (REQUIRED for bracket notation — default is eleven_multilingual_v2 which does NOT support brackets),
  "voice_settings": {
    "stability": float 0.0-1.0 (default 0.5, lower = more expressive),
    "similarity_boost": float 0.0-1.0 (default 0.75, adherence to voice),
    "style": float (default 0.0, style exaggeration — increases latency if non-zero),
    "speed": float (default 1.0, playback speed),
    "use_speaker_boost": boolean (default true, boosts similarity at cost of latency)
  },
  "previous_text": string|null (text before this request, for continuity),
  "next_text": string|null (text after this request, for anticipatory prosody),
  "previous_request_ids": [string] (max 3, for vocal continuity — see stitching rules below),
  "next_request_ids": [string] (max 3, for re-generation of middle segments),
  "seed": integer|null (0-4294967295, for reproducibility)
}

Response 200: Raw audio binary (audio/mpeg)
Response Headers: request-id: string (capture this for stitching)
```
The `{voice_id}` in the URL path is the permanent voice ID from Endpoint 2. The response body is raw MP3 audio — write it directly to the target file path.

**With-timestamps variant** (same request body, returns JSON instead of binary):
```
POST /v1/text-to-speech/{voice_id}/with-timestamps?output_format=mp3_44100_128

Response 200:
{
  "audio_base64": string (base64-encoded audio),
  "alignment": {
    "characters": ["H", "e", "l", "l", "o"],
    "character_start_times_seconds": [0.0, 0.05, 0.12, ...],
    "character_end_times_seconds": [0.05, 0.12, 0.18, ...]
  },
  "normalized_alignment": { ... same structure ... }
}
```
Used for Phase 3 test dialogue only (single line per character). Phase 4 bulk TTS uses the dialogue endpoint instead (see Phase 4).

**Request stitching rules:**
- `previous_request_ids`: Array of up to 3 `request-id` values from prior TTS calls. The model conditions new audio on the prosody of those prior generations for vocal continuity.
- Request IDs come from the `request-id` HTTP response header (lowercase, hyphenated).
- Request IDs expire after ~2 hours from generation.
- A request must be FULLY COMPLETE before its ID can be referenced.
- Requires `enable_logging=true` (the default). Enterprise zero-retention mode disables stitching.
- **CRITICAL: `previous_text` is IGNORED if `previous_request_ids` is also provided.** They are mutually exclusive — request IDs take priority. Same for `next_text` vs `next_request_ids`. Use one or the other, never both.
- `next_request_ids` is useful for re-generating a middle segment: pass the prior line's ID as `previous_request_ids` and the following line's ID as `next_request_ids`.

**Endpoint 4 — Text-to-Dialogue (multi-voice, scene-level):**
```
POST /v1/text-to-dialogue/with-timestamps?output_format=mp3_44100_128
Content-Type: application/json

{
  "inputs": [
    { "text": "[reading aloud from a letter] If you're reading this, you found the garden.", "voice_id": "pNInz6obpgDQGcFmaJgB" },
    { "text": "[quiet disbelief] Ready for what?", "voice_id": "pNInz6obpgDQGcFmaJgB" },
    { "text": "[warm, steady] It means you're not running anymore.", "voice_id": "aBcDeFgHiJkLmNoPqRsT" }
  ],
  "model_id": "eleven_v3",
  "settings": { "stability": 0.5 },
  "language_code": "en",
  "seed": integer|null
}

Response 200:
{
  "audio_base64": string (base64-encoded COMBINED audio of all lines),
  "alignment": {
    "characters": [...],
    "character_start_times_seconds": [...],
    "character_end_times_seconds": [...]
  },
  "normalized_alignment": { ... },
  "voice_segments": [
    {
      "voice_id": "pNInz6obpgDQGcFmaJgB",
      "start_time_seconds": 0.0,
      "end_time_seconds": 3.2,
      "character_start_index": 0,
      "character_end_index": 52,
      "dialogue_input_index": 0
    },
    {
      "voice_id": "pNInz6obpgDQGcFmaJgB",
      "start_time_seconds": 3.2,
      "end_time_seconds": 5.1,
      "character_start_index": 52,
      "character_end_index": 70,
      "dialogue_input_index": 1
    },
    {
      "voice_id": "aBcDeFgHiJkLmNoPqRsT",
      "start_time_seconds": 5.1,
      "end_time_seconds": 8.4,
      "character_start_index": 70,
      "character_end_index": 110,
      "dialogue_input_index": 2
    }
  ]
}
```
This is the PRIMARY endpoint for Phase 4 bulk TTS. It generates a single combined audio for an entire scene's dialogue. Key properties:
- `inputs`: Array of `{text, voice_id}` pairs — each entry is one dialogue line assigned to a character's permanent voice
- Maximum 10 unique voice IDs per request
- No documented limit on `inputs` array length
- `settings.stability` is GLOBAL (applies to all lines) — no per-line voice_settings override
- `model_id` defaults to `"eleven_v3"` (bracket notation works by default on this endpoint)
- `voice_segments` maps each line back to its position in the combined audio via `dialogue_input_index`
- Response is a SINGLE combined audio file — use `voice_segments` timestamps + ffmpeg to slice into per-line files
- No request stitching across calls — each scene is self-contained. Conversational continuity within a scene is automatic.

Also available: `POST /v1/text-to-dialogue` (binary response, no timestamps), `POST /v1/text-to-dialogue/stream`, `POST /v1/text-to-dialogue/stream/with-timestamps`.

**Endpoint 5 — Voice Remix (adjust existing voice):**
```
POST /v1/text-to-voice/{voice_id}/remix
Content-Type: application/json

{
  "voice_description": string (min 5 chars, describes desired changes),
  "model_id": "eleven_ttv_v3",
  "text": string (sample text for preview)
}

Response: Same as Endpoint 1 (previews array with temporary generated_voice_ids)
```
Use remix when user wants adjustments to an already-saved voice ("make her younger", "less nasal"). Save the chosen remix preview via Endpoint 2 to get a new permanent `voice_id`.

**Bracket notation rules (v3 only):**
- `[text in brackets]` = stage direction, NOT spoken
- Place at start of line for overall tone: `[whispered, fearful] I don't think we should be here.`
- Place mid-line for delivery shifts: `I'm fine. [suddenly cold] Don't touch me.`
- Freeform natural language — be specific: `[grief mixed with fragile hope, barely audible]` not `[sad]`
- `model_id` MUST be `"eleven_v3"` for single-voice TTS (Endpoint 3) — it defaults to `eleven_multilingual_v2` which ignores brackets
- `model_id` defaults to `"eleven_v3"` for dialogue endpoint (Endpoint 4) — brackets work by default there

**Output format options for TTS (query parameter on all TTS/dialogue endpoints):**
- **MP3:** `mp3_44100_128` (recommended for production), `mp3_44100_192` (highest quality, Creator+ plan), `mp3_44100_96`, `mp3_44100_64`, `mp3_44100_32`, `mp3_24000_48`, `mp3_22050_32`
- **WAV:** `wav_44100`, `wav_48000` (Pro+ plan), `wav_24000`, `wav_22050`, `wav_16000`, `wav_8000`
- **PCM:** `pcm_44100` (Pro+ plan), `pcm_24000`, `pcm_16000`, `pcm_8000`
- **Opus:** `opus_48000_128`, `opus_48000_96`, `opus_48000_64`, `opus_48000_32`

**Rate limits (concurrent requests by plan):**
| Plan | Concurrent Requests |
|---|---|
| Free | 2 |
| Starter | 3 |
| Creator | 5 |
| Pro | 10 |
| Scale | 15 |
| Business | 15 |
| Enterprise | Custom |

HTTP 429 on exceed. Failed requests do NOT consume character credits. No per-minute rate limit — only concurrent request cap.

**Model ID reference (exact strings):**
| Model ID | Use For |
|---|---|
| `eleven_v3` | TTS (Endpoint 3) — must set explicitly, NOT the default. Default for Dialogue (Endpoint 4). |
| `eleven_multilingual_v2` | TTS default — does NOT support bracket notation |
| `eleven_flash_v2_5` | Low-latency TTS variant |
| `eleven_ttv_v3` | Voice Design (Endpoint 1) and Remix (Endpoint 5) |
| `eleven_multilingual_ttv_v2` | Voice Design older variant |

---

### Music Video Pipeline — Phase 3 Divergence

Same structure but with different VD behavior:

**Scene Coordinator** — identical to story/pitch pipeline. Generates cast/location/prop images from profiles.

**Voice Director** — different role:
- If the music video has NO visible performers with spoken lines: VD is not spawned. The audio track IS the audio — no voice creation needed.
- If the music video has spoken performer lines (e.g., an intro monologue, spoken bridge): VD creates voices ONLY for those speaking characters, same flow as above.
- VD also performs **audio analysis** of the track during this phase:
  - Beat detection → `audio/analysis/beat_map.json`
  - Lyric timing alignment → `audio/analysis/lyric_timing.json`
  - Energy/dynamics mapping (quiet sections, builds, drops)
  - This analysis feeds into frame timing in later phases

---

### Files In
| File | Purpose |
|---|---|
| `project_manifest.json` | Entity arrays, manifest paths, phase status |
| `dialogue.json` | All dialogue with bracket directions (for VD test lines) |
| `cast/{castId}.json` | Cast profiles (Decomposer output) |
| `locations/{locationId}.json` | Location profiles (Decomposer output) |
| `props/{propId}.json` | Prop profiles (Decomposer output) |
| `source_files/onboarding_config.json` | Media type, style/genre/mood, stickiness |
| `creative_output/creative_output.md` | Full screenplay (SC reads for visual context) |

### Files Created / Modified
| File | Location | Purpose |
|---|---|---|
| `phase3_debrief.json` | `dispatch/updates/` | Director's debrief message to user |
| `gate_phase3_begin.json` | `dispatch/updates/` | "Begin Generation" gate trigger |
| `gate_phase3_assets.json` | `dispatch/updates/` | Final approval gate |
| `voice_choice_{castId}.json` | `dispatch/updates/` | User voice selection/regeneration per character |
| `visual_analysis.json` | `logs/scene_coordinator/` | SC's visual tone analysis |
| `state.json` | `logs/scene_coordinator/` | SC progress tracking |
| `events.jsonl` | `logs/scene_coordinator/` | SC JSONL telemetry |
| `context.json` | `logs/scene_coordinator/` | SC resumability checkpoint |
| `state.json` | `logs/voice_director/` | VD progress + voice preview state |
| `events.jsonl` | `logs/voice_director/` | VD JSONL telemetry |
| `context.json` | `logs/voice_director/` | VD resumability checkpoint |
| `{castId}_preview_{1-3}.mp3` | `logs/voice_director/previews/` | Voice preview audio files (3 per character) |
| `{castId}_voice.json` | `logs/voice_director/voice_profiles/` | Permanent voice profile per character |
| `{castId}_ref.png` | `cast/composites/` | Generated cast composite images |
| `{castId}_user.png` | `cast/user_references/` | User-uploaded cast reference images |
| `{locationId}.png` | `locations/primary/` | Generated location images |
| `{locationId}_user.png` | `locations/user_references/` | User-uploaded location references |
| `{propId}.png` | `props/generated/` | Generated prop images |
| `{propId}_user.png` | `props/user_references/` | User-uploaded prop references |
| `mood_{nnn}.png` | `assets/active/mood/` | Generated mood boards |
| `{dialogueId}.mp3` | `audio/dialogue/` | Test dialogue audio (real production files) |
| `project_manifest.json` | Project root | Updated with all image paths, voice IDs, statuses |
| Archived assets | `*/archive/` subdirs | Prior versions of regenerated assets |

### Approval Gates (2)
1. **"Begin Generation" Gate** (Step 4) — User has reviewed text profiles, uploaded any reference images, and explicitly triggers generation. Lightweight — just a button click.
2. **Final Asset Approval Gate** (Step 9) — All images and voices are generated. User reviews the complete visual + vocal identity of the project. This is the major gate for Phase 3.

### Exit Conditions
- Every cast member has a visual reference (generated composite or user upload)
- Every speaking cast member has a permanent ElevenLabs `voice_id` and a test dialogue audio file
- Every location has a primary image (generated or user upload)
- Every prop has an image (generated or user upload)
- All image and voice paths are recorded in `project_manifest.json`
- `phases.phase_3.status` → `"complete"`
- SC and VD sessions are closed
- Director session remains alive for Phase 4

### Flux 2 Pro API Reference (for agent instructions)

This section MUST be included in the Scene Coordinator's and Production Coordinator's system prompts, as these agents call the image generation API directly. They are CLI sessions with terminal capabilities and make HTTP requests via `curl` or similar tools.

**Model:** Flux 2 Pro by Black Forest Labs
**Provider:** fal.ai (serverless, async queue pattern, webhook support)
**Model ID:** `fal-ai/flux-pro/v2`

**Authentication:**
All fal.ai API calls require the header: `Authorization: Key {FAL_KEY}`

The `FAL_KEY` environment variable is injected into agent sessions by the backend at spawn time.

---

**Endpoint 1 — Text-to-Image (primary)**

```
POST https://fal.run/fal-ai/flux-pro/v2

Headers:
  Authorization: Key {FAL_KEY}
  Content-Type: application/json

Body:
{
  "prompt": "string (required) — detailed scene/character/location description",
  "image_size": "landscape_16_9",   // OR {"width": 1024, "height": 576}
  "num_inference_steps": 28,        // int, range 1–50, default 28
  "guidance_scale": 3.5,            // float, range 1.5–5.0, default 3.5
  "seed": null,                     // int or null — set for reproducibility
  "num_images": 1,                  // int, 1–4
  "safety_tolerance": "2",          // string "0"–"6", strictness
  "enable_safety_checker": true,
  "output_format": "png",           // "png" or "jpeg"
  "sync_mode": true                 // true = wait for result; false = get request_id for polling
}
```

**`image_size` presets:**
| Preset | Resolution |
|---|---|
| `square_hd` | 1024×1024 |
| `square` | 512×512 |
| `portrait_4_3` | 768×1024 |
| `portrait_16_9` | 576×1024 |
| `landscape_4_3` | 1024×768 |
| `landscape_16_9` | 1024×576 |

Or pass `{"width": W, "height": H}` directly. Width and height must be multiples of 32, range 256–1440 per side. Max ~2 megapixels total.

**Response (sync_mode=true):**
```json
{
  "images": [
    {
      "url": "https://fal.media/files/...",
      "width": 1024,
      "height": 576,
      "content_type": "image/png"
    }
  ],
  "timings": { "inference": 3.2 },
  "seed": 42,
  "has_nsfw_concepts": [false],
  "prompt": "original prompt"
}
```

**Response (sync_mode=false):**
Returns `{ "request_id": "..." }`. Poll `GET https://fal.run/fal-ai/flux-pro/v2/requests/{request_id}/status` until status is `"COMPLETED"`, then fetch result from `GET https://fal.run/fal-ai/flux-pro/v2/requests/{request_id}`.

**CRITICAL:** The `images[].url` is a temporary hosted URL (valid ~1–24 hours). Agents MUST download and save to the canonical local path immediately after generation. Never store the fal.ai URL as the permanent reference.

---

**Endpoint 2 — Image-to-Image / Redux (for variation/consistency)**

```
POST https://fal.run/fal-ai/flux-pro/v2/redux

Body:
{
  "image_url": "https://...",       // URL of reference image (upload to fal first or use public URL)
  "prompt": "string — describe desired output, referencing the input image's elements",
  "image_size": "landscape_16_9",
  "num_inference_steps": 28,
  "guidance_scale": 3.5,
  "strength": 0.75,                 // float 0.0–1.0 — how much to deviate from reference
  "seed": null,
  "output_format": "png",
  "sync_mode": true
}
```

Use Redux when visual consistency with a reference image is critical — e.g., ensuring a character's appearance matches their composite across multiple frames.

---

**Endpoint 3 — Inpainting / Fill**

```
POST https://fal.run/fal-ai/flux-pro/v2/fill

Body:
{
  "image_url": "https://...",       // base image
  "mask_url": "https://...",        // binary mask (white = inpaint region)
  "prompt": "string — describe what should fill the masked region",
  "image_size": "landscape_16_9",
  "output_format": "png",
  "sync_mode": true
}
```

Use Fill for compositing a specific element (prop, character) into an existing scene image.

---

**Prompt construction for ScreenWire frame generation:**

The Flux 2 Pro model is text-to-image. Scene composition frames are generated by crafting prompts that describe:
1. **Cast present in the frame** — physical appearance, wardrobe, expression, pose (derived from cast profile `physicalDescription` + `wardrobe` + frame `narrativeBeat`)
2. **Location** — architectural/environmental details (derived from location profile `description` + `atmosphere`)
3. **Props** — any objects featured in the frame (derived from prop profile `description` + `narrativeSignificance`)
4. **Composition** — shot type, framing, camera angle (derived from the frame's `formulaTag`)
5. **Visual tone** — lighting, color palette, mood (derived from `visual_analysis.json` → `visualTonePerAct` + `onboarding_config.json` → `mediaType`)

The agent reads the Phase 3 generated reference images as visual context (the agent can see images via its multimodal capabilities), then writes a detailed text prompt that captures the same visual identity. This ensures consistency without requiring image-conditioned API calls for standard frames.

For frames requiring strict visual consistency (e.g., same character across sequential shots), use the Redux endpoint with the character composite as `image_url`.

---

**Rate limits:** Concurrency-based on fal.ai plan. Paid plans typically allow 10+ concurrent generations. Agents should implement concurrency throttling to stay within limits.

**Pricing:** ~$0.05 per image (Flux Pro tier). Budget for 3× per entity (initial + up to 2 retries).

---

### Handoff to Phase 4
Director is already running. On Phase 3 completion, Director reads the updated manifest with all visual and voice assets and proceeds to Phase 4. All downstream phases can now reference images by their manifest paths and generate TTS using the permanent `voice_id` values stored in the voice profiles.

---

## PHASE 4: PRODUCTION COORDINATION (Bulk TTS + Frame Composition + Alignment)

### Trigger
Phase 3 approved — all cast have visual references (generated or user-uploaded), all speaking characters have confirmed permanent `voice_id` values and test dialogue audio. User clicked "Approve All & Continue".

### Owner
**Production Coordinator** — the 8th canonical agent. A new CLI session spawned for this phase. This is NOT a reuse of SC or VD — those sessions are killed after Phase 3.

### Pre-conditions
- `project_manifest.json` status is `phase_3_complete`
- Every `manifest.cast[]` entry with dialogue has `voiceId` (non-null, permanent ElevenLabs voice) and `voiceProfilePath`
- Every entity has an image (generated composite or user-uploaded reference) recorded in manifest
- `manifest.frames[]` array exists with all frames from Phase 2 Decomposer (status: `pending`)
- `dialogue.json` exists with all lines including bracket directions, organized by scene
- Voice profile JSONs exist at `logs/voice_director/voice_profiles/{castId}_voice.json` with `voiceId`, `voiceSettings`, `modelId`, `qualityPrefix`
- Some dialogue lines already have audio from Phase 3 test generation (1 per speaking character)

### Session Architecture
```
Director CLI (persistent, already running)
  └── Production Coordinator CLI (--dangerously-skip-permissions, 0 timeout, persistent for Phase 4)
```

### Session Lifecycle
1. Director reads Phase 3 approval gate (`dispatch/updates/gate_phase3_assets.json` → `status: "approved"`)
2. Director sends termination message to SC session: "Phase 3 complete. Session closing." → SC exits
3. Director sends termination message to VD session: "Phase 3 complete. Session closing." → VD exits
4. Director updates manifest: `phases.phase_3.status` → `"complete"`, `phases.phase_4.status` → `"in_progress"`
5. Backend spawns Production Coordinator CLI:
   ```
   claude --dangerously-skip-permissions --timeout 0 -p "{system_prompt}"
   ```
6. Backend registers PC in session registry with PID and stdin pipe
7. PC is a single agent that owns both TTS and image composition — it sees the whole picture so it can align frames to audio after both workstreams complete
8. PC session exits when Phase 4 is approved. Director remains alive.

---

### Steps

---

**Step 1 — Production Coordinator Initialization**

PC reads all inputs and builds two work plans.

**Files PC reads on startup:**
| File | What PC Gets From It |
|---|---|
| `project_manifest.json` | Full `frames[]` array (frameId, sceneId, formulaTag, castIds, locationId, propIds, dialogueRef, isDialogue, status), `cast[]` with voiceIds and image paths, `locations[]` with image paths, `props[]` with image paths |
| `dialogue.json` | All dialogue lines — `dialogueId`, `sceneId`, `frameId`, `castId`, `line` (with brackets), `rawLine`, `order` |
| `logs/voice_director/voice_profiles/{castId}_voice.json` | Per-character: `voiceId` (permanent ElevenLabs ID), `voiceSettings` (stability, similarity_boost, style, speed), `modelId` ("eleven_v3"), `qualityPrefix` |
| `source_files/onboarding_config.json` | `mediaType`, `stickinessLevel`, `style[]`, `genre[]`, `mood[]`, `aspectRatio` |
| `creative_output/creative_output.md` | Full screenplay — PC reads for narrative context when crafting frame composition prompts |
| `logs/scene_coordinator/visual_analysis.json` | SC's visual tone analysis — `visualTonePerAct`, `moodPalette`, `styleDirection` — for composition consistency |
| `config/api_keys.json` or env `ELEVENLABS_API_KEY` | ElevenLabs API authentication |

**TTS Work Plan** — PC groups dialogue lines by scene (NOT by character):
```json
{
  "ttsWorkPlan": {
    "totalLines": 89,
    "alreadyGenerated": 3,
    "toGenerate": 86,
    "sceneGroups": [
      {
        "sceneId": "scene_01",
        "lineCount": 8,
        "uniqueVoices": 2,
        "lines": [
          {
            "dialogueId": "d_001",
            "inputIndex": 0,
            "castId": "cast_001_sarah",
            "voiceId": "pNInz6obpgDQGcFmaJgB",
            "line": "[melancholic, grief mixed with fragile hope...] If you're reading this, you found the garden.",
            "rawLine": "If you're reading this, you found the garden. That means you're ready.",
            "order": 1,
            "hasAudio": false
          },
          {
            "dialogueId": "d_002",
            "inputIndex": 1,
            "castId": "cast_001_sarah",
            "voiceId": "pNInz6obpgDQGcFmaJgB",
            "line": "[quiet disbelief...] Ready for what?",
            "rawLine": "Ready for what?",
            "order": 2,
            "hasAudio": false
          },
          {
            "dialogueId": "d_003",
            "inputIndex": 2,
            "castId": "cast_001_sarah",
            "voiceId": "pNInz6obpgDQGcFmaJgB",
            "line": "[controlled, masking urgency...] James. I need you to come see something.",
            "rawLine": "James. I need you to come see something.",
            "order": 3,
            "hasAudio": true,
            "existingPath": "audio/dialogue/d_003.mp3"
          }
        ],
        "estimatedChars": 1240
      }
    ],
    "totalSceneCalls": 12,
    "estimatedCost": "$1.18"
  }
}
```

Key: Lines are sorted by `order` within each scene. Lines where `hasAudio: true` (Phase 3 test lines) are INCLUDED in the scene batch — they get regenerated as part of the scene's conversational flow. The Phase 3 test audio was a standalone generation; the Phase 4 scene batch produces better conversational continuity. Phase 3 test audio is archived.

**Composition Work Plan** — PC reads `manifest.frames[]`:
```json
{
  "compositionWorkPlan": {
    "totalFrames": 47,
    "frames": [
      {
        "frameId": "f_001",
        "sceneId": "scene_01",
        "formulaTag": "F07",
        "castIds": ["cast_001_sarah"],
        "locationId": "loc_001_greenhouse",
        "propIds": ["prop_001_leather_journal"],
        "narrativeBeat": "Sarah pushes through the rusted door...",
        "isDialogue": false,
        "dialogueRef": null,
        "assets": {
          "locationImage": "locations/primary/loc_001_greenhouse.png",
          "castImages": ["cast/composites/cast_001_sarah_ref.png"],
          "propImages": ["props/generated/prop_001_leather_journal.png"],
          "moodBoard": "assets/active/mood/mood_001.png"
        }
      }
    ]
  }
}
```

PC writes both plans to `logs/production_coordinator/work_plans.json`, writes initial state to `logs/production_coordinator/state.json`:
```json
{
  "status": "initialized",
  "ttsProgress": { "completed": 0, "total": 12, "scenesCompleted": [], "linesDone": 0, "linesTotal": 89 },
  "compositionProgress": { "completed": 0, "total": 47, "failed": 0 },
  "alignmentStatus": "waiting",
  "startedAt": "ISO-8601"
}
```

PC writes `dispatch/updates/phase4_status.json` for UI:
```json
{
  "type": "phase_status",
  "phase": 4,
  "message": "Production Coordinator is generating dialogue audio for 12 scenes and composing 47 frames. Results will appear as they complete.",
  "tts": { "scenes": 12, "lines": 89, "completedScenes": 0, "completedLines": 0 },
  "composition": { "total": 47, "completed": 0 },
  "timestamp": "ISO-8601"
}
```

**UI on Phase 4 entry:** Progress dashboard with two progress sections (TTS by scene, Composition by frame). Below: empty frame gallery cards with frameId labels, formula tag badges, scene dividers. Below that: dialogue list with grayed-out play buttons.

---

**Step 2 — Workstream A: Scene-Batched TTS Generation**

PC generates dialogue audio for ALL lines, batched by scene using the **text-to-dialogue** endpoint. Each scene becomes ONE API call. Scenes can be processed in parallel (up to the plan's concurrent request limit).

**Step 2a — Build Scene Inputs**

For each scene group in the TTS work plan, PC constructs the dialogue endpoint request body:

```json
{
  "inputs": [
    { "text": "[melancholic, grief mixed with fragile hope...] If you're reading this, you found the garden. That means you're ready.", "voice_id": "pNInz6obpgDQGcFmaJgB" },
    { "text": "[quiet disbelief, almost to herself...] Ready for what?", "voice_id": "pNInz6obpgDQGcFmaJgB" },
    { "text": "[controlled, masking urgency...] James. I need you to come see something.", "voice_id": "pNInz6obpgDQGcFmaJgB" }
  ],
  "model_id": "eleven_v3",
  "settings": { "stability": 0.5 },
  "language_code": "en"
}
```

**Rules for building inputs:**
- Each `inputs[i].text` is the FULL `line` field from `dialogue.json` — WITH bracket directions inline. The v3 model interprets these as acting cues.
- Each `inputs[i].voice_id` is the permanent voice from the character's voice profile.
- Lines are ordered by `order` field — this determines the conversational sequence in the combined audio.
- `settings.stability` uses a scene-level value. PC reads the scene's emotional range from the screenplay:
  - Calm/measured scenes (exposition, quiet moments): `stability: 0.6` (more consistent)
  - Emotionally varied scenes (confrontations, revelations): `stability: 0.4` (more expressive range)
  - High-intensity scenes (arguments, climaxes): `stability: 0.3` (maximum emotional latitude)
  - The bracket directions on individual lines provide the per-line emotional specificity that the global stability setting cannot.
- Maximum 10 unique voices per request. If a scene has more than 10 speaking characters (very rare), split into sub-batches at natural dialogue breaks.

**Step 2b — Call Text-to-Dialogue API**

For each scene:
```
POST https://api.elevenlabs.io/v1/text-to-dialogue/with-timestamps?output_format=mp3_44100_128

Headers:
  xi-api-key: {ELEVENLABS_API_KEY}
  Content-Type: application/json

Body: { inputs, model_id, settings, language_code }
```

**Response:**
```json
{
  "audio_base64": "{base64-encoded MP3 of entire scene dialogue}",
  "alignment": {
    "characters": ["I", "f", " ", "y", "o", "u", ...],
    "character_start_times_seconds": [0.0, 0.05, 0.12, ...],
    "character_end_times_seconds": [0.05, 0.12, 0.18, ...]
  },
  "normalized_alignment": { ... },
  "voice_segments": [
    {
      "voice_id": "pNInz6obpgDQGcFmaJgB",
      "start_time_seconds": 0.0,
      "end_time_seconds": 4.2,
      "character_start_index": 0,
      "character_end_index": 87,
      "dialogue_input_index": 0
    },
    {
      "voice_id": "pNInz6obpgDQGcFmaJgB",
      "start_time_seconds": 4.2,
      "end_time_seconds": 5.8,
      "character_start_index": 87,
      "character_end_index": 105,
      "dialogue_input_index": 1
    }
  ]
}
```

The `dialogue_input_index` maps each voice segment back to the corresponding line in the `inputs` array. This is how PC knows which segment belongs to which `dialogueId`.

**Step 2c — Save Combined Scene Audio**

PC decodes `audio_base64` and writes the combined scene audio:
- `audio/dialogue/scenes/{sceneId}_dialogue.mp3`
- Example: `audio/dialogue/scenes/scene_01_dialogue.mp3`

This file is the full scene's dialogue as one continuous audio — useful for scene-level playback preview.

**Step 2d — Slice Per-Line Audio Segments**

PC uses `voice_segments` to extract individual dialogue lines from the combined audio via ffmpeg:

For each voice segment in the response, PC maps `dialogue_input_index` back to the corresponding `dialogueId` in the work plan, then runs:

```bash
ffmpeg -i audio/dialogue/scenes/scene_01_dialogue.mp3 \
  -ss {start_time_seconds} -to {end_time_seconds} \
  -c:a libmp3lame -b:a 128k \
  audio/dialogue/{dialogueId}.mp3
```

Example: voice_segments[0] has `dialogue_input_index: 0` → maps to `d_001` → slice 0.0s to 4.2s → write to `audio/dialogue/d_001.mp3`.

For Phase 3 test lines that already have audio: the old file is archived to `audio/dialogue/archive/{dialogueId}_v1.mp3` before the new slice overwrites the canonical path.

**Step 2e — Save Per-Line Timestamp Data**

For each dialogue line, PC extracts the character-level alignment data that falls within that line's voice segment boundaries. Using `character_start_index` and `character_end_index` from the voice segment, PC slices the alignment arrays:

```json
// audio/dialogue/{dialogueId}_timestamps.json
{
  "dialogueId": "d_001",
  "castId": "cast_001_sarah",
  "sceneId": "scene_01",
  "durationSeconds": 4.2,
  "sceneAudioPath": "audio/dialogue/scenes/scene_01_dialogue.mp3",
  "sceneStartTime": 0.0,
  "sceneEndTime": 4.2,
  "alignment": {
    "characters": ["I", "f", " ", "y", "o", "u", ...],
    "character_start_times_seconds": [0.0, 0.05, 0.12, ...],
    "character_end_times_seconds": [0.05, 0.12, 0.18, ...]
  },
  "generatedAt": "ISO-8601"
}
```

The timestamp offsets in the per-line file are relative to the line's own start (0-based), NOT the scene-level offsets. PC subtracts `voice_segment.start_time_seconds` from all alignment times to zero-base them.

**Step 2f — Manifest Micro-Updates**

After each scene completes, PC writes micro-update files to `dispatch/manifest_queue/` for the ManifestReconciler:

```json
// dispatch/manifest_queue/{timestamp}_scene_{sceneId}_tts.json
{
  "updates": [
    {
      "target": "dialogue",
      "dialogueId": "d_001",
      "set": {
        "audioPath": "audio/dialogue/d_001.mp3",
        "timestampPath": "audio/dialogue/d_001_timestamps.json",
        "durationSeconds": 4.2,
        "audioStatus": "generated"
      }
    },
    {
      "target": "dialogue",
      "dialogueId": "d_002",
      "set": {
        "audioPath": "audio/dialogue/d_002.mp3",
        "timestampPath": "audio/dialogue/d_002_timestamps.json",
        "durationSeconds": 1.6,
        "audioStatus": "generated"
      }
    }
  ],
  "sceneAudio": {
    "sceneId": "scene_01",
    "scenePath": "audio/dialogue/scenes/scene_01_dialogue.mp3"
  }
}
```

ManifestReconciler picks up the file, validates it, applies updates to `project_manifest.json`, increments version, deletes the queue file. PC does NOT write to `project_manifest.json` directly.

**Hot insertion**: Backend's filesystem watcher detects new audio files in `audio/dialogue/`. For each new file, backend pushes WebSocket event:
```json
{
  "event": "asset_created",
  "phase": 4,
  "assetType": "dialogue_audio",
  "entityId": "d_001",
  "path": "audio/dialogue/d_001.mp3",
  "metadata": { "durationSeconds": 4.2, "castId": "cast_001_sarah", "sceneId": "scene_01" }
}
```
UI dialogue list: `d_001` play button activates, duration badge shows "4.2s".

When a full scene's audio completes, backend pushes:
```json
{
  "event": "scene_tts_complete",
  "phase": 4,
  "sceneId": "scene_01",
  "linesGenerated": 8,
  "sceneDuration": 32.4
}
```
UI progress bar increments by scene.

**Step 2g — Error Handling**

- **HTTP 429 (rate limit exceeded)**: Back off 5 seconds, retry the scene. Does NOT count as a failure.
- **HTTP 400/422 (bad request)**: Log the error, flag the ENTIRE SCENE as failed (since it's one call). PC logs the scene to retry in a final pass.
- **HTTP 500/503 (server error)**: Retry up to 3 times with exponential backoff (5s, 15s, 45s). After 3: flag scene as failed.
- **Failed scene retry**: After all initial scene calls complete, PC retries all failed scenes once. If still failing, PC falls back to individual `/v1/text-to-speech/{voice_id}/with-timestamps` calls for each line in the failed scene (bypasses the dialogue endpoint). This is the degraded path — loses natural conversational flow but still produces audio.
- **Failed individual line fallback**: If the individual TTS fallback also fails for specific lines, those lines are marked `audioStatus: "failed"` and surfaced in the approval gate.
- **Failed requests do NOT consume ElevenLabs character credits.**

**Step 2h — Concurrency Strategy**

- Pro plan: 10 concurrent requests. With 12 scenes, PC can run 10 scene calls in parallel, then the remaining 2.
- PC tracks active requests and uses a concurrency semaphore. When a scene completes, the next scene fires.
- Scenes are processed in order (scene_01 first) to enable progressive UI updates that make sense narratively.
- All scene calls are independent — no request stitching between scenes. Within-scene continuity is handled by the dialogue endpoint automatically.

---

**Step 3 — Workstream B: Frame Composition (parallel with Workstream A)**

PC composes scene images for every frame in `manifest.frames[]`. This runs simultaneously with TTS generation — they are independent until alignment.

**Step 3a — Asset Path Resolution**

For each frame, PC resolves the correct image path for every referenced entity by reading the manifest:

- **Cast**: If `compositeStatus: "user_uploaded"` → use `userReferencePath`. If `"generated"` → use `compositePath`.
- **Location**: If `imageStatus: "user_uploaded"` → use `userReferencePath`. If `"generated"` → use `primaryImagePath`.
- **Prop**: If `imageStatus: "user_uploaded"` → use `userReferencePath`. If `"generated"` → use `imagePath`.
- **Mood board**: Always use `assets/active/mood/mood_001.png` (or the first mood board) as style reference.

Example resolution for frame f_001:
```
Frame f_001 (F07 — Establishing Shot, scene_01):
  Location: locations/primary/loc_001_greenhouse.png     ← generated, from manifest
  Cast:     cast/composites/cast_001_sarah_ref.png       ← generated
  Props:    props/generated/prop_001_leather_journal.png  ← generated
  Mood:     assets/active/mood/mood_001.png              ← always included as style anchor
```

**Step 3b — Composition Prompt Crafting**

PC crafts a narrative-driven composition prompt for each frame. This is NOT "arrange these assets" — it's a creative direction that produces a cohesive scene image.

PC reads:
- The frame's `narrativeBeat` — what's happening in this visual moment
- The frame's `formulaTag` — determines composition structure (see formula-to-composition table below)
- The frame's `sourceText` — the actual screenplay prose for this moment
- The scene's visual tone from `visual_analysis.json` → `visualTonePerAct`
- `onboarding_config.json` → `mediaType` (anime/live_action/etc), `stickinessLevel`

**Formula tag → composition strategy:**
| Formula | Composition Approach |
|---|---|
| F01 (Single character portrait) | Character centered or rule-of-thirds, emotional lighting matching beat, background softened |
| F02 (Two-character interaction) | Characters in frame with relationship-appropriate spacing, eyeline direction |
| F03 (Group scene) | Wide framing, hierarchical placement (protagonist emphasis) |
| F04 (Close-up dialogue) | Tight framing on speaker, shallow depth-of-field, lip position neutral-open |
| F05 (Over-shoulder dialogue) | One character back-of-head foreground, speaker mid-ground |
| F06 (Wide dialogue) | Characters in environment, location visible, conversational staging |
| F07 (Establishing shot) | Full location, wide angle, characters small or absent, atmosphere emphasis |
| F08 (Detail/atmosphere) | Tight on a specific detail — a prop, a texture, light pattern |
| F09 (Transition) | Movement implied — doorway, corridor, path between spaces |
| F10 (Character in motion) | Dynamic pose, motion blur suggestion, directional energy |
| F11 (Prop interaction) | Character + prop relationship, hands visible, narrative focus on object |
| F12 (Time passage) | Montage composition — symbolic image representing time change |
| F13 (Flashback) | Dreamlike quality — soft edges, desaturated or warm-shifted |
| F14 (Music: beat-synced) | High-energy, bold composition, graphic impact |
| F15 (Music: lyric visualization) | Text-influenced visual — abstract or literal lyric interpretation |
| F16 (Music: performance) | Performer staging, concert/studio energy |
| F17 (Narrative transition) | Bridge — liminal space, half-one-world/half-another |
| F18 (Cinematic emphasis) | Dramatic angle, slow-push composition, focus on narrative weight |

**Stickiness influences prompt detail:**
- Stickiness 1-2: Literal composition — characters placed as described, minimal artistic interpretation
- Stickiness 3: Balanced — follow narrative but allow cinematic framing choices
- Stickiness 4-5: Full cinematic discretion — dramatic angles, symbolic composition, expressive lighting

**Step 3c — Flux 2 Pro API Call**

PC calls the Flux 2 Pro text-to-image API. The prompt is the sole creative input — it must describe the frame's present cast (physical appearance, wardrobe, pose), location (environment, architecture, atmosphere), and props (objects, their placement) in full detail. PC reads the Phase 3 generated reference images for visual context (cast composites, location primaries, prop images, mood boards) and translates that visual identity into the text prompt.

```
POST https://fal.run/fal-ai/flux-pro/v2

Headers:
  Authorization: Key {FAL_KEY}
  Content-Type: application/json

Body:
{
  "prompt": "{narrative composition prompt — includes cast descriptions, location details, props, shot type, lighting/mood}",
  "image_size": "landscape_16_9",
  "num_inference_steps": 28,
  "guidance_scale": 3.5,
  "seed": null,
  "num_images": 1,
  "output_format": "png",
  "sync_mode": true
}
```

**Prompt includes (derived from frame context + reference images + profiles):**
- **Cast present**: Physical description, wardrobe, expression, body language, spatial placement — pulled from cast profile `physicalDescription` + `wardrobe` fields + frame `narrativeBeat`
- **Location**: Environmental details, architecture, lighting conditions — pulled from location profile `description` + `atmosphere` + `visual_analysis.json` tone for this act
- **Props**: Object descriptions, placement relative to characters — pulled from prop profile `description` + `narrativeSignificance`
- **Composition**: Shot type, camera angle, depth-of-field — determined by `formulaTag` (see table above)
- **Visual tone**: Color palette, lighting quality, mood — from `visual_analysis.json` → `visualTonePerAct` + `mediaType` (e.g., "anime style, cinematic lighting, cool blue palette")
- **Mood anchor**: Describe the mood board's aesthetic in words to maintain cross-frame consistency

**When to use Redux instead:** For sequential frames of the same character in tight shots (F01, F04, F05), PC may use the Redux endpoint (`fal-ai/flux-pro/v2/redux`) with the character's composite image as `image_url` and `strength: 0.75` to ensure strict facial/wardrobe consistency. This is a judgment call — Redux for consistency-critical frames, standard text-to-image for establishing shots and wide compositions.

**Response handling:**
PC downloads `images[0].url` immediately (temporary URL) and saves to canonical path `frames/composed/{frameId}_gen.png`.

**Step 3d — Evaluation**

PC evaluates the returned image against:
- Does composition match the formula tag's intention? (F07 = wide establishing, not tight portrait)
- Does the character look like the reference composite? (facial features, wardrobe, body type)
- Does the location match its reference? (key architectural/environmental features)
- Does lighting/mood match the visual tone for this scene from `visual_analysis.json`?
- For sequential frames in the same scene: does it maintain visual continuity with the prior composed frame?

Pass → write to canonical path. Fail → re-prompt with adjusted instructions (max 3 attempts per frame).

**Step 3e — Write Composed Frame**

Output path: `frames/composed/{frameId}_gen.png`
- Example: `frames/composed/f_001_gen.png`

**Step 3f — Manifest Micro-Update**

PC writes to `dispatch/manifest_queue/`:
```json
{
  "updates": [{
    "target": "frame",
    "frameId": "f_001",
    "set": {
      "generatedImagePath": "frames/composed/f_001_gen.png",
      "compositionVersion": 1,
      "status": "image_composed"
    }
  }]
}
```

**Hot insertion**: Backend detects new PNG in `frames/composed/`. Pushes WebSocket:
```json
{
  "event": "asset_created",
  "phase": 4,
  "assetType": "composed_frame",
  "entityId": "f_001",
  "path": "frames/composed/f_001_gen.png",
  "metadata": { "sceneId": "scene_01", "formulaTag": "F07" }
}
```
Frame gallery: f_001 card shows composed image + formula tag badge + scene label.

**Step 3g — Error Handling**

- Flux 2 Pro API failure: retry up to 3 times with adjusted prompt on each retry
- After 3 failures: mark frame `status: "failed"`, continue to next frame
- Failed frames surfaced in the approval gate
- Composition failure does NOT block TTS — both workstreams are independent

---

**Step 4 — Frame-Audio Alignment (after BOTH workstreams complete)**

PC waits for Workstream A (all scene TTS) and Workstream B (all frame compositions) to finish. Then it builds the timeline by assigning a duration and audio source to every frame.

**Step 4a — Duration Assignment**

For every frame in `manifest.frames[]`:

**Dialogue frames** (`isDialogue: true`, `dialogueRef` is non-null):
- Duration = dialogue audio file duration (from the timestamp JSON's `durationSeconds`) + 0.3s padding (breathing room before next frame)
- Example: `d_001` audio is 4.2s → frame duration = 4.5s
- Audio source: `audio/dialogue/{dialogueId}.mp3` (the sliced per-line file)

**Non-dialogue frames** (`isDialogue: false`) — duration from formula tag:
| Formula Tag | Default Duration | Notes |
|---|---|---|
| F01 (Character portrait) | 3.0s | Enough to read the emotion |
| F02 (Two-character) | 3.5s | Relationship dynamics need a beat |
| F03 (Group scene) | 4.0s | Eye needs time to scan |
| F07 (Establishing shot) | 4.0-5.0s | Set the scene, let it breathe |
| F08 (Detail/atmosphere) | 2.5s | Quick environmental beat |
| F09 (Transition) | 1.5-2.0s | Movement between spaces |
| F10 (Action) | 2.5-3.5s | Dynamic but not lingering |
| F11 (Prop interaction) | 3.0s | Focus on the object |
| F12 (Time passage) | 3.0-4.0s | Montage pacing |
| F13 (Flashback) | 3.5s | Dreamlike lingers |
| F17 (Narrative transition) | 2.0s | Bridge beat |
| F18 (Cinematic emphasis) | 3.0-4.0s | Hold for dramatic weight |

**Stickiness modifies non-dialogue duration:**
- Stickiness 1-2: Use lower end of range (tighter pacing)
- Stickiness 3: Mid-range
- Stickiness 4-5: Use upper end (cinematic breathing room)

**Music video frames** (F14/F15/F16): Duration from beat map intervals in `audio/analysis/beat_map.json` (generated in Phase 3 music video divergence).

**Step 4b — Audio Segment Generation for Non-Dialogue Frames**

Dialogue frames already have audio (`audio/dialogue/{dialogueId}.mp3`). Non-dialogue frames need audio segments for the timeline:

PC generates silence segments via ffmpeg:
```bash
ffmpeg -f lavfi -i anullsrc=r=44100:cl=stereo -t {duration_seconds} \
  -c:a libmp3lame -b:a 128k \
  audio/segments/{frameId}_audio.mp3
```

Music video frames: PC slices the music track into per-frame segments based on beat map timing:
```bash
ffmpeg -i source_files/{music_track} \
  -ss {beat_start} -to {beat_end} \
  -c:a libmp3lame -b:a 128k \
  audio/segments/{frameId}_audio.mp3
```

**Step 4c — Timeline Construction**

PC walks frames in order and assigns absolute timeline positions:

```json
[
  {
    "frameId": "f_001",
    "sceneId": "scene_01",
    "timelineStart": 0.0,
    "timelineEnd": 4.5,
    "duration": 4.5,
    "audioSource": "silence",
    "audioSegmentPath": "audio/segments/f_001_audio.mp3"
  },
  {
    "frameId": "f_002",
    "sceneId": "scene_01",
    "timelineStart": 4.5,
    "timelineEnd": 8.7,
    "duration": 4.2,
    "audioSource": "dialogue",
    "dialogueRef": "d_001",
    "audioPath": "audio/dialogue/d_001.mp3",
    "timestampPath": "audio/dialogue/d_001_timestamps.json"
  },
  {
    "frameId": "f_003",
    "sceneId": "scene_01",
    "timelineStart": 8.7,
    "timelineEnd": 12.2,
    "duration": 3.5,
    "audioSource": "silence",
    "audioSegmentPath": "audio/segments/f_003_audio.mp3"
  }
]
```

PC writes the full timeline to `logs/production_coordinator/timeline.json`:
```json
{
  "totalDuration": 312.4,
  "totalFrames": 47,
  "dialogueFrames": 32,
  "silentFrames": 15,
  "scenes": [
    {
      "sceneId": "scene_01",
      "startTime": 0.0,
      "endTime": 45.2,
      "frameCount": 6,
      "dialogueDuration": 32.4,
      "frames": ["f_001", "f_002", "f_003", "f_004", "f_005", "f_006"]
    }
  ],
  "generatedAt": "ISO-8601"
}
```

**Step 4d — Bulk Manifest Update**

PC writes a single manifest queue file with all frame timing data:
```json
// dispatch/manifest_queue/{timestamp}_alignment_complete.json
{
  "updates": [
    {
      "target": "frame",
      "frameId": "f_001",
      "set": {
        "audioDuration": 4.5,
        "audioSegmentPath": "audio/segments/f_001_audio.mp3",
        "audioSource": "silence",
        "timelineStart": 0.0,
        "timelineEnd": 4.5,
        "status": "audio_aligned"
      }
    },
    {
      "target": "frame",
      "frameId": "f_002",
      "set": {
        "audioDuration": 4.2,
        "audioPath": "audio/dialogue/d_001.mp3",
        "timestampPath": "audio/dialogue/d_001_timestamps.json",
        "audioSource": "dialogue",
        "timelineStart": 4.5,
        "timelineEnd": 8.7,
        "status": "audio_aligned"
      }
    }
  ],
  "phase4Status": "pending_approval",
  "totalTimelineDuration": 312.4
}
```

---

**Step 5 — Live UI During Production**

Events push via WebSocket as work progresses:

| Event | UI Update |
|---|---|
| Phase 4 starts | Two progress sections (TTS by scene, Composition by frame) + empty frame gallery + dialogue list |
| TTS: scene_01 audio complete | All dialogue lines from scene_01 get active play buttons + duration badges. Scene badge: "Scene 1: 8/8 lines ✓" |
| TTS: scene_02 audio complete | Same pattern — progressive scene completion |
| Composition: f_001 composed | Frame gallery: f_001 card shows image + F07 badge + "scene_01" label |
| Composition: f_002 composed | f_002 card shows image |
| All TTS scenes done | TTS progress shows "89/89 lines across 12 scenes" |
| All frames composed | Composition progress shows "47/47 frames" |
| Alignment complete | Timeline bar appears below frame gallery showing proportional frame durations. "Review & Approve" button enables. |

---

**Step 6 — Approval Gate**

PC writes the gate file: `dispatch/updates/gate_phase4_production.json`:
```json
{
  "type": "gate",
  "phase": 4,
  "gate": "user_approval_production",
  "status": "pending",
  "summary": "All dialogue audio and frame compositions are ready for review.",
  "stats": {
    "ttsScenes": { "completed": 12, "failed": 0, "total": 12 },
    "ttsLines": { "generated": 89, "failed": 0, "total": 89 },
    "framesComposed": { "generated": 47, "failed": 0, "total": 47 },
    "totalTimelineDuration": "5:12",
    "estimatedTTSCost": "$1.18"
  },
  "failedItems": [],
  "timestamp": "ISO-8601"
}
```

**UI — Frame Preview Gallery:**
- Scrollable frame-by-frame view organized by scene
- Each frame card: composed image + frameId + scene label + formula tag badge + duration badge
- Audio player per frame: plays the per-line dialogue audio (dialogue frames) or shows "silent" indicator (non-dialogue)
- Dialogue text overlay on dialogue frames (shows `rawLine` from `dialogue.json`)
- Timeline bar at bottom: all frames in sequence with proportional widths by duration, scene dividers
- Scene audio player: plays the full combined scene audio (`audio/dialogue/scenes/{sceneId}_dialogue.mp3`)

**Per-frame actions during review:**
- **"Regenerate Image"** (with optional text notes) → PC re-composes that frame with adjusted prompt. Prior image archives to `frames/composed/archive/{frameId}_gen_v{n}.png`.
- **"Regenerate Scene Audio"** → PC re-calls the dialogue endpoint for the entire scene (since scene audio is one generation, individual lines can't be re-done in isolation without losing conversational flow). Prior scene audio archives. New sliced per-line files overwrite canonical paths.
- **"Regenerate Single Line Audio"** → For targeted fixes, PC falls back to the individual `/v1/text-to-speech/{voice_id}/with-timestamps` endpoint for just that line. Uses `previous_text` (the prior line's text) and `next_text` (the next line's text) for context continuity. This is the degraded path — loses the natural conversation flow of the scene batch but allows targeted fixes.
- Max 3 regeneration rounds per frame (image) or per scene/line (audio). After 3: "Would you like to upload a reference image or accept the current version?"

**"Approve All & Continue"** button — enables when:
- Every frame has `generatedImagePath` (non-null) and `status: "audio_aligned"`
- Every dialogue line has `audioPath` (non-null) and `audioStatus: "generated"`
- No items in `failedItems` (or user has explicitly skipped them)

**On approval:**
- Backend writes: `gate_phase4_production.json` → `status: "approved"`
- Director reads → updates manifest via ManifestReconciler:
  - `phases.phase_4.status` → `"complete"`
  - `phases.phase_4.completedAt` → ISO-8601
  - `phases.phase_5.status` → `"ready"`
  - `version` incremented
- Director sends termination to PC: "Phase 4 complete. Session closing."
- PC session exits
- Director proceeds to Phase 5

**On per-frame/line rejection:**
- User clicks "Regenerate" on specific items with notes
- PC handles the regen (image or audio)
- Only affected asset regenerates, everything else stays
- Cards update live when new asset is ready
- Archival: `frames/composed/archive/{frameId}_gen_v{n}.png` or `audio/dialogue/archive/{dialogueId}_v{n}.mp3`

---

### Production Coordinator State Files
- `logs/production_coordinator/state.json` — progress tracking (updated per completed scene/frame)
- `logs/production_coordinator/work_plans.json` — TTS scene groups and composition work plan
- `logs/production_coordinator/timeline.json` — final alignment timeline with all frame timing
- `logs/production_coordinator/events.jsonl` — structured JSONL telemetry
- `logs/production_coordinator/context.json` — resumability checkpoint (last completed scene, last composed frame)

### Files In
| File | Purpose |
|---|---|
| `project_manifest.json` | Frames array, cast with voiceIds, image paths |
| `dialogue.json` | All dialogue with bracket directions, organized by scene |
| `logs/voice_director/voice_profiles/{castId}_voice.json` | Voice IDs, settings, model config per character |
| `source_files/onboarding_config.json` | Media type, stickiness, style/genre/mood, aspect ratio |
| `creative_output/creative_output.md` | Screenplay for narrative context in composition prompts |
| `logs/scene_coordinator/visual_analysis.json` | Visual tone analysis for composition consistency |
| `cast/composites/*.png` or `cast/user_references/*.png` | Cast reference images |
| `locations/primary/*.png` or `locations/user_references/*.png` | Location images |
| `props/generated/*.png` or `props/user_references/*.png` | Prop images |
| `assets/active/mood/*.png` | Mood boards (style reference) |
| `config/api_keys.json` or env `ELEVENLABS_API_KEY` | ElevenLabs authentication |

### Files Created / Modified
| File | Location | Purpose |
|---|---|---|
| `{sceneId}_dialogue.mp3` | `audio/dialogue/scenes/` | Combined scene dialogue audio (one per scene) |
| `{dialogueId}.mp3` | `audio/dialogue/` | Per-line dialogue audio (sliced from scene audio) |
| `{dialogueId}_timestamps.json` | `audio/dialogue/` | Character-level timing data per line (zero-based offsets) |
| `{frameId}_gen.png` | `frames/composed/` | Composed frame images |
| `{frameId}_audio.mp3` | `audio/segments/` | Silent/ambient frame audio segments (non-dialogue only) |
| `gate_phase4_production.json` | `dispatch/updates/` | Approval gate |
| `phase4_status.json` | `dispatch/updates/` | Live progress for UI |
| Manifest micro-updates | `dispatch/manifest_queue/` | Queued updates for ManifestReconciler |
| `state.json` | `logs/production_coordinator/` | PC progress tracking |
| `work_plans.json` | `logs/production_coordinator/` | TTS + composition work plans |
| `timeline.json` | `logs/production_coordinator/` | Frame-audio alignment timeline |
| `events.jsonl` | `logs/production_coordinator/` | JSONL telemetry |
| `context.json` | `logs/production_coordinator/` | Resumability checkpoint |
| Archived assets | `frames/composed/archive/`, `audio/dialogue/archive/` | Prior versions of regenerated assets |

### Approval Gates (1)
**Production Approval Gate** (Step 6) — All frames composed, all dialogue audio generated, timeline aligned. User reviews the frame gallery with audio. This is the sole gate for Phase 4.

### Exit Conditions
- Every frame in `manifest.frames[]` has `generatedImagePath` (non-null) and `status: "audio_aligned"`
- Every dialogue line has audio at `audio/dialogue/{dialogueId}.mp3` and `audioStatus: "generated"`
- Every dialogue line has timestamps at `audio/dialogue/{dialogueId}_timestamps.json`
- Timeline data (`timelineStart`, `timelineEnd`, `audioDuration`) set for every frame
- Combined scene audio exists at `audio/dialogue/scenes/{sceneId}_dialogue.mp3` for every scene with dialogue
- `logs/production_coordinator/timeline.json` exists with full timeline
- `phases.phase_4.status` → `"complete"`
- PC session closed
- Director session remains alive for Phase 5

### Music Video Pipeline — Phase 4 Divergence

**TTS Workstream:**
- If music video has spoken performer lines: same scene-batched dialogue flow, but only for scenes with spoken lines
- If NO spoken lines: Workstream A is skipped entirely. The music track IS the audio source. All frames are "non-dialogue."

**Composition Workstream:**
- Same Flux 2 Pro composition flow, but F14/F15/F16 formula tags drive composition toward high-energy, lyric-visual, and performance aesthetics

**Alignment:**
- Spoken dialogue frames (if any): same as story pipeline
- Music frames (F14/F15/F16): duration from `audio/analysis/beat_map.json` intervals and `audio/analysis/lyric_timing.json` segments
- The music track is sliced into per-frame segments: `audio/segments/{frameId}_audio.mp3` — music plays continuously, no silence
- Timeline construction uses beat boundaries for frame edges, not arbitrary duration tables

### Handoff to Phase 5
Director is already running. On Phase 4 completion, Director reads the updated manifest with all composed frames, dialogue audio, timestamp data, and timeline positions. Phase 5 references composed images as source frames (first frame of video) and uses dialogue audio for lip-sync video generation.

---

## PHASE 5: VIDEO (Prompt Crafting + Generation)

### Trigger
Phase 4 approved — all frames composed, all dialogue audio generated, timeline aligned. User clicked "Approve All & Continue".

### Owner
**Director** orchestrates. **Video Agent** (Opus CLI session) crafts motion prompts and generates video clips. VA is a single persistent session that handles both prompt crafting and API calls sequentially.

### Pre-conditions
- Every frame in `manifest.frames[]` has `generatedImagePath` and `status: "audio_aligned"`
- Every dialogue line has audio at `audio/dialogue/{dialogueId}.mp3` with timestamps
- `logs/production_coordinator/timeline.json` exists with all frame timing
- Director session is alive

### What Happens

Director spawns Video Agent CLI session. VA's system prompt includes:
- Role: "You are the Video Agent. You craft video generation prompts for every frame and generate video clips via the Replicate API."
- State folder: `logs/video_agent/`
- Full Replicate API instructions for both p-video and grok-video (detailed below in the Video Generation API Reference section)
- Full video prompt engineering guidelines (detailed below)
- Instruction to read manifest, timeline, visual_analysis, onboarding_config, dialogue.json, and all frame metadata
- Concurrency limit: **3 parallel Replicate predictions at a time, queue the rest**

---

**Step 1 — Initialization**

VA reads all inputs and builds a generation work plan:

```json
{
  "projectId": "sw_a3f8c1e9_the-last-garden",
  "totalFrames": 47,
  "dialogueFrames": 18,
  "nonDialogueFrames": 29,
  "generationOrder": [
    {
      "frameId": "f_001",
      "sceneId": "scene_01",
      "formulaTag": "F07",
      "targetApi": "grok-video",
      "duration": 4,
      "inputImagePath": "frames/composed/f_001_gen.png",
      "inputAudioPath": null,
      "narrativeBeat": "Establishing the greenhouse — morning light, Sarah's world",
      "castPresent": ["cast_001_sarah"],
      "locationId": "loc_001_greenhouse",
      "propIds": [],
      "dialogueIds": []
    },
    {
      "frameId": "f_005",
      "sceneId": "scene_01",
      "formulaTag": "F04",
      "targetApi": "p-video",
      "duration": null,
      "inputImagePath": "frames/composed/f_005_gen.png",
      "inputAudioPath": "audio/dialogue/d_003.mp3",
      "inputAudioDuration": 6.2,
      "narrativeBeat": "Sarah speaks to James for the first time",
      "castPresent": ["cast_001_sarah"],
      "locationId": "loc_001_greenhouse",
      "propIds": ["prop_001_leather_journal"],
      "dialogueIds": ["d_003"]
    }
  ]
}
```

**Generation order follows timeline sequence** — frames are processed in the order they appear in `timeline.json` so that output files sort correctly by filename. Each frame gets a zero-padded sequence index in the output filename.

VA writes work plan to `logs/video_agent/work_plan.json`.

---

**Step 2 — Prompt Crafting (per frame)**

For every frame, VA reads the frame's full context and assembles a structured video prompt. This is the agent's primary creative contribution — translating static frame metadata into temporal motion instructions.

**VA reads per frame:**
- Frame metadata from manifest: `formulaTag`, `narrativeBeat`, `sourceText`, `castIds`, `locationId`, `propIds`, `dialogueIds`
- Cast profiles: `physicalDescription`, `wardrobe`, `personality` (for character descriptions in prompt)
- Location profile: `description`, `atmosphere` (for environment descriptions)
- Prop profiles: `description`, `narrativeSignificance` (for object interaction cues)
- Scene visual tone from `visual_analysis.json` → `visualTonePerAct`
- `onboarding_config.json` → `mediaType`, `stickinessLevel`, `style`, `genre`, `mood`
- Timeline data: frame duration, position in scene, adjacent frames (for continuity)
- Dialogue text and bracket directions (for dialogue frames — emotional cues inform motion)

**Prompt assembly structure:**

Every prompt is assembled from these ordered components:

```
[STYLE_PREFIX]        — locked per project, derived from mediaType + style + genre + mood
                        Example: "Cinematic anime, shallow depth of field, warm golden-hour lighting, dreamlike atmosphere"

[SHOT_TYPE]           — derived from formulaTag
                        F01 → "Medium close-up portrait"
                        F04 → "Close-up dialogue shot"
                        F07 → "Wide establishing shot"
                        (see full formula-to-shot table below)

[CAMERA_MOTION]       — ONE camera instruction maximum
                        Static, slow push in, gentle pan left, tracking alongside, etc.
                        Stickiness 1-2: static camera only
                        Stickiness 3: subtle movement (slow push, gentle drift)
                        Stickiness 4-5: full cinematic discretion (dolly, crane, orbit)

[SUBJECT_ACTION]      — what characters DO in this moment
                        Active verbs with temporal flow: "turns slowly", "reaches for", "looks up from"
                        Maximum 1-2 actions per clip (one action per 2-3 seconds of duration)
                        Derived from narrativeBeat + sourceText
                        For dialogue frames: emotional delivery + body language, NOT mouth movements

[BACKGROUND_EVENTS]   — detailed description of what happens in the background
                        Other people moving, environmental activity, atmospheric effects
                        "A figure crosses the distant path", "Cars pass on the street behind"
                        "Leaves drift across the frame", "Steam rises from the mug on the table"
                        This section adds visual depth and life to every frame

[ENVIRONMENTAL_MOTION] — wind, water, light, particles, weather
                        "Gentle breeze rustles the leaves", "Dust motes drift through light shaft"
                        "Rain streaks down the window", "Shadows shift as clouds pass"
                        Free dynamism — always include for non-static scenes

[AUDIO: section]      — (grok-video ONLY) detailed background soundscape per frame
                        Describe diegetic sounds: footsteps, wind, water, birds, traffic, objects
                        NO background music. NO score. Only sounds that exist in the scene.
                        "AUDIO: soft wind through greenhouse glass, distant birdsong,
                         gentle rustle of plant leaves, Sarah's footsteps on tile floor"
```

**Formula tag → shot type + camera defaults:**

| Formula | Shot Type | Default Camera | Motion Focus |
|---|---|---|---|
| F01 (Single portrait) | Medium close-up | Static or very slow push | Character expression, subtle body language |
| F02 (Two-char interaction) | Medium two-shot | Static | Character-to-character dynamics, gestures |
| F03 (Group scene) | Wide group shot | Slow pan or static | Group movement, spatial relationships |
| F04 (Close-up dialogue) | Close-up | Static, subtle drift | Speaking character emotional delivery, breathing |
| F05 (Over-shoulder dialogue) | Over-shoulder | Static | Speaker in background, listener reaction |
| F06 (Wide dialogue) | Medium wide | Static or gentle tracking | Both characters + environment context |
| F07 (Establishing) | Wide/extreme wide | Slow pan or gentle crane up | Environmental motion, atmosphere, scale |
| F08 (Detail/atmosphere) | Extreme close-up | Static or very slow push | Texture, light, object detail |
| F09 (Transition) | Medium | Tracking or dolly | Movement through space, directional energy |
| F10 (Character in motion) | Medium or wide | Tracking alongside | Full body locomotion, dynamic energy |
| F11 (Prop interaction) | Medium close-up | Static, push into detail | Hands + object, character-prop relationship |
| F12 (Time passage) | Variable | Time-lapse suggestion | Light shift, symbolic change |
| F13 (Flashback) | Close-up or medium | Gentle drift, soft focus | Dreamlike quality, slow subtle movement |
| F14 (Music: beat-synced) | Variable | Dynamic, beat-matched | High energy, bold motion |
| F15 (Music: lyric visual) | Variable | Creative | Abstract or literal lyric-driven motion |
| F16 (Music: performance) | Medium or wide | Tracking, orbit | Performance energy, stage presence |
| F17 (Narrative transition) | Medium | Slow, liminal | Bridge motion, half-state |
| F18 (Cinematic emphasis) | Close-up or dramatic angle | Slow push or crane | Dramatic weight, gravity of moment |

**Stickiness influences motion complexity:**
- **Stickiness 1-2:** Minimal motion. Static camera. 1 subtle action maximum. Environmental motion is gentle (breeze, not storm). Literal translation of narrative beat.
- **Stickiness 3:** Balanced. Subtle camera moves allowed. 1-2 actions. Environmental motion adds life. Follow narrative but allow cinematic framing.
- **Stickiness 4-5:** Full cinematic discretion. Dynamic camera work. Expressive character motion. Rich environmental motion. Dramatic angles, symbolic movements, creative interpretation.

**Key prompt engineering rules (baked into VA system prompt):**

1. **Always include at least one verb of motion.** No verb = static image output, wasted generation.
2. **ONE camera move + ONE to TWO subject actions per clip.** More than that degrades quality.
3. **Prompt describes what CHANGES from the starting frame, not the scene from scratch.** The composed image IS the first frame — don't re-describe what's already visible.
4. **Lock style prefix + canonical character descriptions across all frames** in a sequence for visual consistency.
5. **Match action count to clip duration:** ~1 action per 2-3 seconds. 3s clip = 1 action. 5s clip = 1-2 actions. 10s clip = 2-3 actions.
6. **Prefer medium shots as default.** Go tighter only for emotional beats, wider only for establishing context.
7. **Environmental motion is free dynamism.** Wind, water, light, particles — these add life without risking character artifacts.
8. **For dialogue frames (p-video):** Focus on emotional delivery and body language. The model handles lip-sync from the audio input. Don't describe mouth movements.
9. **For grok-video frames:** The `AUDIO:` section MUST describe the soundscape positively. Grok ignores negative prompts. Say what you WANT to hear, not what you don't.
10. **Keep prompts 40-70 words** (excluding style prefix). Overloading degrades quality.
11. **For sequential frames in the same scene:** reference spatial continuity — "continuing from the same angle," "same lighting." Use the previous frame's composed image as visual memory.
12. **When in doubt, choose less motion.** Subtle, well-executed motion looks far more professional than ambitious motion that breaks down.

**Prompt output per frame:**

VA writes to `video/prompts/{sequenceIndex}_{frameId}_prompt.json`:
```json
{
  "sequenceIndex": 1,
  "frameId": "f_001",
  "sceneId": "scene_01",
  "targetApi": "grok-video",
  "modelId": "xai/grok-imagine-video",
  "prompt": "Wide establishing shot. Camera pans slowly right across the greenhouse interior. Morning light streams through the glass panels, casting long warm shadows across rows of potted plants. Sarah stands in the middle distance, her back to camera, tending to a vine. Leaves sway gently in the draft from an open vent. A watering can catches the light on a nearby shelf. AUDIO: soft hum of greenhouse ventilation, distant birdsong outside the glass, gentle rustle of leaves, faint drip of water from an irrigation line",
  "duration": 4,
  "resolution": "720p",
  "aspectRatio": "auto",
  "inputImagePath": "frames/composed/f_001_gen.png",
  "inputAudioPath": null,
  "inputAudioDuration": null,
  "fps": 24,
  "seed": null,
  "promptUpsampling": true,
  "draft": false
}
```

For dialogue frames:
```json
{
  "sequenceIndex": 5,
  "frameId": "f_005",
  "sceneId": "scene_01",
  "targetApi": "p-video",
  "modelId": "prunaai/p-video",
  "prompt": "Close-up dialogue shot. Static camera, subtle natural drift. Sarah speaks earnestly, her expression shifting from hesitation to quiet determination. She leans slightly forward. Warm greenhouse light softens her features. In the background, out of focus, a hanging fern sways gently in the air current.",
  "duration": null,
  "resolution": "720p",
  "aspectRatio": null,
  "inputImagePath": "frames/composed/f_005_gen.png",
  "inputAudioPath": "audio/dialogue/d_003.mp3",
  "inputAudioDuration": 6.2,
  "fps": 24,
  "seed": null,
  "promptUpsampling": true,
  "saveAudio": true,
  "draft": false
}
```

VA writes each prompt file as it's crafted, then proceeds to generation. No separate gate between crafting and generation — it's one continuous flow.

---

**Step 3 — Video Generation**

VA processes the generation queue in **timeline order**, max **3 concurrent Replicate predictions at a time**. Queue pattern:

```
Queue: [f_001, f_002, f_003, f_004, f_005, ...]
Active: [f_001 (grok), f_002 (grok), f_003 (grok)]    ← 3 slots max
Waiting: [f_004, f_005, ...]
As each completes → next item from queue takes the slot
```

VA polls each prediction via `GET https://api.replicate.com/v1/predictions/{id}` until `status: "succeeded"` or `"failed"`.

**Step 3a — File Upload to Replicate**

Both APIs require HTTPS URLs for image/audio inputs. Before making predictions, VA uploads files to Replicate's file hosting:

```
POST https://api.replicate.com/v1/files
Authorization: Bearer {REPLICATE_API_TOKEN}
Content-Type: multipart/form-data

file: {binary file data}
```

Returns `{ "urls": { "get": "https://replicate.delivery/..." } }`. VA uses the returned URL as input.

Files to upload per frame:
- Composed frame PNG (always)
- Dialogue audio MP3 (dialogue frames only)

VA caches uploaded file URLs to avoid re-uploading the same file for retries or chunked continuations.

**Step 3b — grok-video Generation (non-dialogue frames)**

```
POST https://api.replicate.com/v1/predictions
Authorization: Bearer {REPLICATE_API_TOKEN}
Content-Type: application/json
Prefer: wait

{
  "model": "xai/grok-imagine-video",
  "input": {
    "prompt": "{assembled prompt with AUDIO: section}",
    "image": "{Replicate-hosted URL to composed frame PNG}",
    "duration": {frame duration from timeline, 1-15},
    "resolution": "720p",
    "aspect_ratio": "auto"
  }
}
```

Response: `{ "output": "https://replicate.delivery/.../.mp4" }`

VA downloads the MP4 immediately (temporary URL) and saves to canonical path.

**grok-video audio handling:** The generated clip includes native audio based on the `AUDIO:` prompt section. This audio contains ONLY diegetic background sounds — no music, no score. The `AUDIO:` section must be explicit and positive (describe what IS heard, never what isn't — grok ignores negative prompts).

**Safety net:** If grok-video's native audio is unacceptable for a specific frame, VA flags it. Phase 6 export strips the audio track via `ffmpeg -i input.mp4 -an -c:v copy output.mp4` and replaces with silence or a separate ambient source.

**Step 3c — p-video Generation (dialogue frames)**

```
POST https://api.replicate.com/v1/predictions
Authorization: Bearer {REPLICATE_API_TOKEN}
Content-Type: application/json
Prefer: wait

{
  "model": "prunaai/p-video",
  "input": {
    "prompt": "{assembled motion prompt — no AUDIO section}",
    "image": "{Replicate-hosted URL to composed frame PNG}",
    "audio": "{Replicate-hosted URL to dialogue MP3}",
    "resolution": "720p",
    "fps": 24,
    "save_audio": true,
    "draft": false,
    "prompt_upsampling": true
  }
}
```

**Duration is driven by audio length** — when `audio` is provided, the `duration` parameter is ignored. The generated clip matches the audio duration. Max single call: **20 seconds**.

**Audio chunking for long dialogue:** When a dialogue audio segment exceeds 20 seconds (p-video's max):

1. VA splits the audio into chunks at natural pause points (using timestamp data from `{dialogueId}_timestamps.json` to find silence gaps between lines):
   - Chunk 1: 0s → 18s (trim at a line boundary before 20s)
   - Chunk 2: 18s → 35s (or end)
   - Chunk 3: if needed

2. **First chunk:** Composed frame + chunk 1 audio + prompt describing the opening of the scene
   → Generates clip 1

3. **Continuation chunks:** VA extracts the **last frame** of the previous clip (via `ffmpeg -sseof -0.04 -i clip.mp4 -frames:v 1 last_frame.png`). Then:
   - Upload last frame as new `image` input
   - Upload next audio chunk as `audio` input
   - Write a **new continuation prompt** describing what happens next in the scene (VA reads the next dialogue lines' bracket directions and narrative beat for this)
   → Generates clip 2

4. Repeat until all audio is consumed.

5. All chunks are saved as sequential files:
   - `video/clips/005_f_005_c001.mp4`
   - `video/clips/005_f_005_c002.mp4`
   - Manifest records all chunk paths in order

**Step 3d — Evaluation**

VA evaluates each generated clip:

| Check | Dialogue (p-video) | Non-dialogue (grok-video) |
|---|---|---|
| Lip sync | Mouth movement matches audio timing? | N/A |
| Motion quality | Natural movement, no morphing/melting? | Natural movement, no warping? |
| Visual consistency | Character appearance matches composed frame? | Scene matches composed frame? |
| Duration accuracy | N/A (audio-driven) | Within ±0.5s of target? |
| Background audio | N/A (dialogue audio is input) | Matches AUDIO: section? Diegetic only? |
| Background events | Visual background matches prompt description? | Visual background matches prompt description? |
| Artifacts | Extra limbs, flickering, identity drift? | Extra limbs, flickering, geometry warping? |

**Pass** → save to canonical path, update manifest.
**Fail** → retry with adjusted prompt (max 3 retries per frame).

Retry strategy:
- Retry 1: Simplify the motion — reduce actions, make camera static
- Retry 2: Reduce motion further, increase environmental motion instead
- Retry 3: Minimal motion prompt — "Subtle movement, gentle environmental drift"
- After 3 failures: flag frame as `video_failed`, continue to next frame. Failed frames surfaced in approval gate.

**Step 3e — Write Video Clip**

Output path: `video/clips/{sequenceIndex}_{frameId}.mp4`
- Example: `video/clips/001_f_001.mp4`, `video/clips/005_f_005.mp4`
- Chunked: `video/clips/005_f_005_c001.mp4`, `video/clips/005_f_005_c002.mp4`

The `sequenceIndex` is zero-padded to 3 digits, matching the frame's position in the timeline. This ensures `ls` and file managers sort clips in playback order.

**Step 3f — Manifest Micro-Update**

VA writes to `dispatch/manifest_queue/`:
```json
{
  "updates": [{
    "target": "frame",
    "frameId": "f_001",
    "set": {
      "videoClipPath": "video/clips/001_f_001.mp4",
      "videoChunks": null,
      "videoVersion": 1,
      "status": "video_complete"
    }
  }]
}
```

For chunked frames:
```json
{
  "updates": [{
    "target": "frame",
    "frameId": "f_005",
    "set": {
      "videoClipPath": "video/clips/005_f_005_c001.mp4",
      "videoChunks": [
        "video/clips/005_f_005_c001.mp4",
        "video/clips/005_f_005_c002.mp4"
      ],
      "videoVersion": 1,
      "status": "video_complete"
    }
  }]
}
```

**Hot insertion**: Backend detects new MP4 in `video/clips/`. Pushes WebSocket:
```json
{
  "event": "asset_created",
  "phase": 5,
  "assetType": "video_clip",
  "entityId": "f_001",
  "path": "video/clips/001_f_001.mp4",
  "metadata": { "sceneId": "scene_01", "formulaTag": "F07", "targetApi": "grok-video", "duration": 4.0 }
}
```

---

**Step 4 — Live UI During Generation**

Events push via WebSocket as work progresses:

| Event | UI Update |
|---|---|
| Phase 5 starts | Progress bar: "0/47 clips generated". Queue status showing active (3) + waiting. |
| Clip f_001 complete | Frame card 1 shows video thumbnail + play button + duration badge. Progress: "1/47". |
| Clip f_002 complete | Frame card 2 updates. Progress: "2/47". |
| Scene boundary | Scene divider label updates: "Scene 1: 5/5 clips ✓" |
| All clips complete | Progress: "47/47 clips". "Review & Approve" button enables. |
| Clip failed (after 3 retries) | Frame card shows warning badge. Failed clip count visible. |

---

**Step 5 — Approval Gate**

VA signals completion to Director. Director writes gate file: `dispatch/updates/gate_phase5_video.json`:
```json
{
  "type": "gate",
  "phase": 5,
  "gate": "user_approval_video",
  "status": "pending",
  "summary": "All video clips generated and ready for review.",
  "stats": {
    "clipsGenerated": { "pvideo": 18, "grokVideo": 29, "total": 47 },
    "clipsFailed": { "total": 0 },
    "chunkedFrames": { "total": 2, "frameIds": ["f_005", "f_023"] },
    "totalClipDuration": "5:18",
    "estimatedCost": "$8.40"
  },
  "failedItems": [],
  "timestamp": "ISO-8601"
}
```

**UI — Video Preview Gallery:**
- Scrollable clip-by-clip view organized by scene, in timeline order
- Each clip card: video player (inline play) + frameId + scene label + formula tag badge + API badge (p-video/grok-video) + duration
- Playback modes:
  - **Individual clip:** tap to play single clip
  - **Scene playback:** play all clips in a scene sequentially
  - **Full sequence:** play all clips in timeline order (rough cut preview)
- Side panel per clip: source composed image, prompt used, generation stats (retries, cost)
- Timeline bar at bottom: all clips in sequence with proportional widths, scene dividers
- Failed clip cards show warning + "Regenerate" button

**Per-clip actions during review:**
- **"Regenerate"** (with optional text notes) → VA re-crafts prompt with adjusted approach, re-generates. Prior clip archives to `video/clips/archive/{sequenceIndex}_{frameId}_v{n}.mp4`.
- **"Regenerate with Different Motion"** → VA rewrites the prompt with fundamentally different camera/motion approach (e.g., swap from tracking to static, change from character motion to environmental motion).
- **"Ken Burns Fallback"** → for persistently failing clips, use the composed frame with a simple Ken Burns pan/zoom effect generated via ffmpeg. No API call needed. This is the degraded path but ensures every frame has a clip.
- Max 3 regeneration rounds per clip. After 3: "Would you like to use Ken Burns fallback or accept the current best version?"

**"Approve All & Continue"** button — enables when:
- Every frame has `videoClipPath` (non-null) and `status: "video_complete"`
- No items in `failedItems` (or user has explicitly resolved them via regen or Ken Burns fallback)

**On approval:**
- Backend writes: `gate_phase5_video.json` → `status: "approved"`
- Director reads → updates manifest via ManifestReconciler:
  - `phases.phase_5.status` → `"complete"`
  - `phases.phase_5.completedAt` → ISO-8601
  - `phases.phase_6.status` → `"ready"`
  - `version` incremented
- Director sends termination to VA: "Phase 5 complete. Session closing."
- VA session exits
- Director proceeds to Phase 6

**On per-clip rejection:**
- User clicks "Regenerate" on specific clips with notes
- VA handles the regen (new prompt + new API call)
- Only affected clip regenerates, everything else stays
- Cards update live when new clip is ready
- Archival: `video/clips/archive/{sequenceIndex}_{frameId}_v{n}.mp4`

---

### Video Generation API Reference (for agent instructions)

This section MUST be included in the Video Agent's system prompt. VA is a CLI session with terminal capabilities and makes HTTP requests via `curl` or the Replicate client.

**Authentication:**
All Replicate API calls require the header: `Authorization: Bearer {REPLICATE_API_TOKEN}`

The `REPLICATE_API_TOKEN` environment variable is injected into agent sessions by the backend at spawn time.

---

**Endpoint 1 — p-video (Pruna AI) — Dialogue Frames**

Model: `prunaai/p-video`

Used for: frames with dialogue audio (F04, F05, F06). Takes composed frame as first frame + dialogue audio for lip-sync.

```
POST https://api.replicate.com/v1/predictions

{
  "model": "prunaai/p-video",
  "input": {
    "prompt": "string (required) — motion/animation description",
    "image": "string (URL) — composed frame PNG as first frame",
    "audio": "string (URL) — dialogue MP3 for lip-sync",
    "duration": 5,              // int, 1-20 seconds. IGNORED when audio provided (audio length = clip length)
    "resolution": "720p",       // "720p" or "1080p"
    "fps": 24,                  // 24 or 48
    "draft": false,             // true = 4x faster, lower quality
    "prompt_upsampling": true,  // auto-enhance prompt
    "save_audio": true,         // include audio track in output
    "seed": null                // int or null, for reproducibility
  }
}
```

**Key behaviors:**
- When `audio` is provided, `duration` is IGNORED — clip duration matches audio length
- When `image` is provided, `aspect_ratio` is IGNORED — inherits from image
- Audio accepts: flac, mp3, wav (as HTTPS URL)
- Image accepts: jpg, jpeg, png, webp (as HTTPS URL)
- Max duration: 20 seconds per call. Longer audio requires chunking (see Step 3c).
- Lip-sync is automatic from audio input. Degrades above 2 speakers in frame.
- `last_frame_image` parameter available for end-frame anchoring (optional)

**Response:**
```json
{
  "id": "prediction-id",
  "status": "succeeded",
  "output": "https://replicate.delivery/.../.mp4"
}
```

**Pricing:** $0.02/sec at 720p, $0.04/sec at 1080p. Draft: $0.005/sec at 720p.

---

**Endpoint 2 — grok-video (xAI) — Non-Dialogue Frames**

Model: `xai/grok-imagine-video`

Used for: all frames WITHOUT dialogue audio. Takes composed frame as first frame. Generates native audio from the `AUDIO:` prompt section.

```
POST https://api.replicate.com/v1/predictions

{
  "model": "xai/grok-imagine-video",
  "input": {
    "prompt": "string (required) — motion description + AUDIO: soundscape description",
    "image": "string (URL) — composed frame PNG as first frame",
    "duration": 5,              // int, 1-15 seconds
    "resolution": "720p",       // "720p" or "480p"
    "aspect_ratio": "auto"      // "auto", "16:9", "9:16", "4:3", etc. Auto = inherits from image
  }
}
```

**Key behaviors:**
- Max duration: 15 seconds per call
- No `audio` input parameter — audio is generated natively by the model
- Audio controlled via `AUDIO:` section at end of prompt. Describe diegetic sounds only.
- **Negative prompts are ignored.** Always describe what you WANT, not what you don't want.
- No seed parameter — non-reproducible
- No FPS parameter — model default
- No explicit audio toggle — to ensure zero music, describe only ambient/diegetic sounds in the `AUDIO:` section. Phase 6 export strips audio via ffmpeg as safety net if needed.

**Response:**
```json
{
  "id": "prediction-id",
  "status": "succeeded",
  "output": "https://replicate.delivery/.../.mp4"
}
```

**Pricing:** $0.05/sec at 720p. 5s clip = $0.25.

---

**Endpoint 3 — Replicate File Upload**

For uploading composed frames and audio to get HTTPS URLs:

```
POST https://api.replicate.com/v1/files
Authorization: Bearer {REPLICATE_API_TOKEN}
Content-Type: multipart/form-data

file: {binary data}
content-type: image/png (or audio/mpeg)
```

Response:
```json
{
  "id": "file-id",
  "name": "f_001_gen.png",
  "urls": {
    "get": "https://replicate.delivery/..."
  }
}
```

Use `urls.get` as the input URL for prediction calls. Files are temporary — valid for the session.

---

**Replicate rate limits:**
- Predictions: 600 requests/minute
- All other endpoints: 3,000 requests/minute
- VA limits itself to 3 concurrent predictions (queue pattern)

---

### Video Agent State Files
- `logs/video_agent/state.json` — progress tracking (updated per completed clip)
- `logs/video_agent/work_plan.json` — generation order, prompt summaries, API routing
- `logs/video_agent/events.jsonl` — structured JSONL telemetry
- `logs/video_agent/context.json` — resumability checkpoint (last completed frame, queue position)

### Files In
| File | Location | Purpose |
|---|---|---|
| `project_manifest.json` | Project root | Frames array with composed image paths, audio paths, timeline data |
| `dialogue.json` | Project root | All dialogue with bracket directions (for prompt crafting cues) |
| `logs/production_coordinator/timeline.json` | PC logs | Frame durations, positions, audio mappings |
| `logs/scene_coordinator/visual_analysis.json` | SC logs | Visual tone per act (for style prefix) |
| `source_files/onboarding_config.json` | Source files | Media type, stickiness, style/genre/mood |
| `cast/*.json` | Cast profiles | Character descriptions for prompt crafting |
| `locations/*.json` | Location profiles | Environment descriptions for prompt crafting |
| `props/*.json` | Prop profiles | Object descriptions for prompt crafting |
| `frames/composed/{frameId}_gen.png` | Composed frames | First frame images for video generation |
| `audio/dialogue/{dialogueId}.mp3` | Dialogue audio | Audio input for p-video lip-sync |
| `audio/dialogue/{dialogueId}_timestamps.json` | Dialogue timestamps | For audio chunking split points |
| `config/api_keys.json` or env `REPLICATE_API_TOKEN` | Config | Replicate authentication |

### Files Created / Modified
| File | Location | Purpose |
|---|---|---|
| `{sequenceIndex}_{frameId}_prompt.json` | `video/prompts/` | Prompt + metadata per frame |
| `{sequenceIndex}_{frameId}.mp4` | `video/clips/` | Generated video clips (one per frame) |
| `{sequenceIndex}_{frameId}_c{nnn}.mp4` | `video/clips/` | Chunked clips for long dialogue |
| `gate_phase5_video.json` | `dispatch/updates/` | Approval gate |
| `phase5_status.json` | `dispatch/updates/` | Live progress for UI |
| Manifest micro-updates | `dispatch/manifest_queue/` | Queued updates for ManifestReconciler |
| `state.json` | `logs/video_agent/` | VA progress tracking |
| `work_plan.json` | `logs/video_agent/` | Generation queue and prompt summaries |
| `events.jsonl` | `logs/video_agent/` | JSONL telemetry |
| `context.json` | `logs/video_agent/` | Resumability checkpoint |
| Archived clips | `video/clips/archive/` | Prior versions of regenerated clips |

### Approval Gates (1)
**Video Approval Gate** (Step 5) — All clips generated. User reviews the video preview gallery with per-clip playback and full sequence preview. This is the sole gate for Phase 5.

### Exit Conditions
- Every frame in `manifest.frames[]` has `videoClipPath` (non-null) and `status: "video_complete"`
- All video clips exist at their canonical paths in `video/clips/`
- All prompt files exist in `video/prompts/`
- `logs/video_agent/work_plan.json` exists with full generation log
- `phases.phase_5.status` → `"complete"`
- VA session closed
- Director session remains alive for Phase 6

### Music Video Pipeline — Phase 5 Divergence

**Dialogue frames (if any):** Same p-video flow for spoken lines.

**Music frames (F14, F15, F16):**
- All routed to grok-video (no dialogue audio to lip-sync)
- Duration driven by beat intervals from `audio/analysis/beat_map.json`
- `AUDIO:` section describes performance sounds: instrument hits, crowd energy, stage ambience
- Camera motion is beat-synced: cuts and motion align to beat boundaries
- Higher motion intensity — F14 especially benefits from dynamic camera work

**Frame timing:** Beat-driven, not narrative-driven. The music track's beat map determines clip boundaries, not arbitrary duration tables.

### Handoff to Phase 6
Director is already running. On Phase 5 completion, Director reads the updated manifest with all video clips. All frames now have video at their canonical paths. Phase 6 (Export) is programmatic — the backend stitches clips via ffmpeg concat, normalizes audio with loudnorm, verifies with ffprobe, and closes the manifest.

---

## PHASE 6: EXPORT (Stitch + Render + Close)

### Trigger
Phase 5 approved — all video clips generated. User clicked "Approve All & Continue".

### Owner
**App backend (FastAPI)** — no agent CLI session. This is a deterministic, programmatic phase handled entirely by backend code. No LLM calls. The backend reads the manifest and timeline, builds an ffmpeg command chain, renders the final video, and updates the manifest.

### Pre-conditions
- Every frame in `manifest.frames[]` has `videoClipPath` (non-null) and `status: "video_complete"`
- All video clips exist at their canonical paths in `video/clips/`
- `logs/production_coordinator/timeline.json` exists with frame ordering and durations
- `project_manifest.json` has complete frame array with all paths

### What Happens

No agent is spawned. The backend executes a deterministic render pipeline via ffmpeg.

---

**Step 1 — Build Clip List**

Backend reads `manifest.frames[]` in timeline order (sorted by `timelineStart`). For each frame, resolves the video clip path(s):

- Single clip frames: `video/clips/{sequenceIndex}_{frameId}.mp4`
- Chunked frames: `video/clips/{sequenceIndex}_{frameId}_c001.mp4`, `...c002.mp4` (in order)

The list is purely in timeline order. Chunked clips appear consecutively — they are sequential pieces of the same frame's content.

---

**Step 2 — Normalize Clips (Mandatory)**

AI video generation APIs (p-video, grok-video) produce clips with varying codecs, timebases, pixel formats, SAR values, and audio sample rates — even when given identical output parameters. The ffmpeg concat demuxer (`-c copy`) requires every clip to have identical stream parameters. Rather than attempting stream-copy and falling back on failure, the backend runs a mandatory normalization pass on every clip before concatenation.

For each clip in the list:

```bash
ffmpeg -i video/clips/{original_clip}.mp4 \
  -c:v libx264 -preset fast -crf 18 \
  -r 24 -video_track_timescale 24000 \
  -vf "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1" \
  -c:a aac -ar 48000 -ac 2 \
  -movflags +faststart \
  video/clips/normalized/{sequenceIndex}_{frameId}.mp4
```

**Normalization targets:**
| Parameter | Target |
|---|---|
| Video codec | H.264 (libx264) |
| Frame rate | 24 fps |
| Resolution | 1280×720 (padded if aspect ratio differs) |
| SAR | 1:1 |
| CRF | 18 (visually lossless) |
| Audio codec | AAC |
| Audio sample rate | 48000 Hz |
| Audio channels | Stereo (2) |

Overhead: ~2–3 seconds per 15-second clip at `-preset fast`. Negligible compared to the cost of debugging desync issues from codec mismatches.

---

**Step 3 — Stitch via FFmpeg**

Backend writes an ffmpeg concat file from the normalized clips: `video/assembled/concat_list.txt`:
```
file '../clips/normalized/001_f_001.mp4'
file '../clips/normalized/002_f_002.mp4'
file '../clips/normalized/003_f_003.mp4'
file '../clips/normalized/004_f_004.mp4'
file '../clips/normalized/005_f_005_c001.mp4'
file '../clips/normalized/005_f_005_c002.mp4'
file '../clips/normalized/006_f_006.mp4'
...
```

Backend runs ffmpeg concat demuxer — `-c copy` is now safe because all clips share identical stream parameters:

```bash
ffmpeg -f concat -safe 0 -i video/assembled/concat_list.txt \
  -c copy \
  -movflags +faststart \
  video/assembled/project_{slug}_draft.mp4
```

`-c copy` = no re-encoding at this stage. The normalization was already done in Step 2. Concatenation is fast (seconds).

---

**Step 4 — Audio Normalization**

Backend normalizes the assembled video's audio to broadcast-safe levels:

```bash
ffmpeg -i video/assembled/project_{slug}_draft.mp4 \
  -af loudnorm=I=-16:TP=-1.5:LRA=11 \
  -c:v copy \
  -movflags +faststart \
  video/export/project_{slug}_final.mp4
```

Target: **-16 LUFS integrated loudness** (broadcast standard). This ensures dialogue and background audio are at consistent, comfortable levels throughout.

---

**Step 5 — Verification**

Backend runs ffprobe to verify the export:

```bash
ffprobe -v error -show_entries format=duration,size,bit_rate \
  -show_entries stream=codec_name,width,height,r_frame_rate \
  -of json video/export/project_{slug}_final.mp4
```

Verification checks:
- File exists and is readable
- Duration is within ±2s of expected total timeline duration
- Video stream present (codec, resolution, frame rate)
- Audio stream present (codec, sample rate)
- File size is reasonable (not 0 bytes, not truncated)

If verification fails: backend logs the error, marks phase as `failed`, surfaces error in UI.

---

**Step 6 — Manifest Close**

Backend updates `project_manifest.json`:

```json
{
  "phases": {
    "phase_6": {
      "status": "complete",
      "completedAt": "ISO-8601"
    }
  },
  "project": {
    "status": "complete",
    "completedAt": "ISO-8601",
    "exportPath": "video/export/project_{slug}_final.mp4",
    "exportDuration": 312.4,
    "exportFileSize": "248MB",
    "exportCodec": "h264/aac",
    "exportResolution": "1280x720"
  },
  "costSummary": {
    "elevenLabsTTS": "$1.18",
    "fluxImageGen": "$4.70",
    "pvideoGen": "$3.60",
    "grokVideoGen": "$7.25",
    "totalApiCost": "$16.73"
  },
  "version": 47
}
```

Director session (if still alive) receives the completion signal. Director writes final event log entry and exits. All agent sessions are now closed.

---

**Step 6 — UI: Export Complete**

Backend pushes WebSocket event:
```json
{
  "event": "project_complete",
  "phase": 6,
  "exportPath": "video/export/project_{slug}_final.mp4",
  "duration": "5:12",
  "fileSize": "248MB"
}
```

**UI shows:**
- **Final Video Player** — full project playback with play/pause/seek controls
- **Download button** — saves to user's chosen location (native Electron save dialog)
- **Project stats panel:**
  - Total duration
  - Scene count, frame count, clip count
  - Total API cost breakdown (TTS, image gen, video gen)
  - Export file size and codec info
- **"Export Complete"** confirmation banner
- **"Back to Projects"** button — returns to landing page

**No approval gate.** This phase is deterministic — the output is exactly the approved clips stitched together. If the user wants changes, they go back to a previous phase from the landing page (project status shows `complete`, but user can re-open and the Director routes them to the appropriate phase for revisions).

---

### Files In
| File | Location | Purpose |
|---|---|---|
| `project_manifest.json` | Project root | Frame array with clip paths, timeline ordering |
| `{sequenceIndex}_{frameId}.mp4` | `video/clips/` | All generated video clips |
| `{sequenceIndex}_{frameId}_c{nnn}.mp4` | `video/clips/` | Chunked clips for long dialogue frames |
| `logs/production_coordinator/timeline.json` | PC logs | Frame ordering and duration data |

### Files Created
| File | Location | Purpose |
|---|---|---|
| `concat_list.txt` | `video/assembled/` | FFmpeg concat input file |
| `project_{slug}_draft.mp4` | `video/assembled/` | Intermediate stitched video (pre-normalization) |
| `project_{slug}_final.mp4` | `video/export/` | Final deliverable video |
| `project_manifest.json` | Project root | Updated with export metadata, status: complete |

### Exit Conditions
- `video/export/project_{slug}_final.mp4` exists and passes ffprobe verification
- `project.status` → `"complete"` in manifest
- `phases.phase_6.status` → `"complete"`
- All agent sessions closed
- UI shows export complete screen

### Music Video Pipeline — Phase 6 Divergence
No difference. The render pipeline is identical — clips are clips regardless of content type. The music track's audio is already baked into the grok-video clips. Stitching + normalization works the same way.

---

## AGENT SPECIFICATIONS

---

### DIRECTOR

**Agent ID:** `director`
**Model:** `claude-opus-4-6`
**Lifecycle:** Persistent — active for the entire project lifetime

**Activation:** Launched when a project is created. Stays running (or is re-invoked per phase) as the orchestration spine. The Director is NOT a background daemon — it is invoked at each phase transition and at each approval gate. Between phases, it is dormant (no token cost). The UI/orchestration layer handles phase transitions by re-activating the Director with the current project state.

**Responsibilities:**
1. Onboarding orchestration (Phase 0)
2. Agent dispatch and checkpoint communication (all phases)
3. QA review with stickiness-aware rubrics (all approval gates)
4. User feedback translation (rejection → agent-specific directives)
5. Cost tracking and budget monitoring
6. Error escalation (receives failure reports from all agents)
7. Phase advancement decisions

**Communication (via CLI Skills — see Core Architecture § Skill Registry):**
- Reads: `sw_read_manifest` for current project state, agent `events.jsonl` files, user feedback from UI
- Dispatches agents: `sw_dispatch_agent --agent [agent_name] --directive "[text]"` (pipes to target agent's stdin via Process Manager)
- Creates gates: `sw_write_gate --phase [n] --name [str] --summary "[text]"` (drops approval gate JSON for UI)
- Asks user: `sw_ask_user --questions "[q1|q2]"` (drops clarification payload into UI queue)
- Updates state: `sw_queue_update` for manifest micro-updates, `sw_update_state` for own state changes

**Standard Context Package:** The Director gets EVERYTHING — full manifest, all agent status, cost data, user preferences.

---

### CREATIVE COORDINATOR

**Agent ID:** `creative_coordinator`
**Model:** `claude-opus-4-6`
**Lifecycle:** Active during Phase 1 only. Dispatched by Director, runs 3-phase pipeline, reports completion.

**Activation:** Director writes context package → dispatches CC. CC runs autonomously through its 3 sub-phases with Director checkpoints between each.

**Failure Handling:**
- CC Phase 1 fails (outline generation): Director retries with simplified constraints. If still failing: surface to user ("The story concept may be too complex for a single outline pass — could you provide more structure in your source material?")
- CC Phase 2 fails mid-sequence (e.g., at scene 8 of 15): Resume from last successful scene outline. Context is accumulative, so scene 8 gets scenes 1–7 as context.
- CC Phase 3 worker fails: Re-dispatch that specific scene's worker. Other workers are unaffected.
- Assembly fails: Re-run assembly only. Prose is already generated.

**Full spec:** See RESTRUCTURE_PLAN.md Section C (retained as reference detail).

---

### DECOMPOSER

**Agent ID:** `decomposer`
**Model:** `claude-opus-4-6`
**Lifecycle:** Active during Phase 2 only. Spawned by Director, exits on completion.

**Activation:** Director spawns Decomposer with instructions to read creative output + onboarding config and produce structured data (frames, profiles, dialogue).

**Failure Handling:**
- Decomposer crash mid-run: Director detects exit, reads `logs/decomposer/context.json` for last checkpoint, re-spawns from that point.
- Decomposition quality issue: Director reviews output at Phase 2 completion. If frames/profiles are malformed, Director re-spawns Decomposer with adjusted instructions.

---

### SCENE COORDINATOR

**Agent ID:** `scene_coordinator`
**Model:** `claude-opus-4-6`
**Lifecycle:** Active during Phase 3 only. Generates visual references for cast, locations, and props.

**Activation:** Director spawns SC with role document and instructions to read all entity profiles + onboarding config. SC has full file access, `--dangerously-skip-permissions`, zero timeout.

**Failure Handling:**
- Flux 2 Pro generation fails after 3 retries: SC adjusts prompt approach (not just word tweaks — rethinks the visual concept). If still failing: flag to Director with analysis and suggestion ("Character description may be too complex — consider splitting into simpler reference images").
- SC agent crashes mid-run: Director detects exit, reads `logs/scene_coordinator/context.json` for persistent state, re-spawns from last completed asset.

---

### VOICE DIRECTOR

**Agent ID:** `voice_director`
**Model:** `claude-opus-4-6`
**Lifecycle:** Active during Phase 3 only. Creates voice profiles and test dialogue audio for each speaking character.

**Activation:** Director spawns VD with context package containing cast profiles, dialogue.json, onboarding config, and the full ElevenLabs API reference.

**Key Decisions:**
- **Voice description crafting:** For each character, VD reads their personality, dialogue patterns, age, emotional range, and constructs a voice description with audio quality prefix (media-type-dependent) for the ElevenLabs design endpoint.
- **Preview presentation:** VD generates voice previews and presents all options to the user for selection (not auto-selection).
- **Test dialogue generation:** After voice confirmation, VD generates one test dialogue line per character using the single-voice TTS endpoint with bracket notation.

**Failure Handling:**
- ElevenLabs API failure: Retry 3x with backoff. If persistent: flag to Director. Director can offer user the option to skip voice for now and continue with silent video.
- Voice quality rejection (VD's own eval or user feedback): Adjust voice description and re-run design endpoint. Max 3 regeneration rounds per character.
- Character has no dialogue: Skip entirely — no voice creation needed.

---

### PRODUCTION COORDINATOR

**Agent ID:** `production_coordinator`
**Model:** `claude-opus-4-6`
**Lifecycle:** Active during Phase 4 only. Spawned after SC and VD are killed post-Phase 3.

**Activation:** Director spawns PC with full project context — manifest, all voice profiles, all visual assets, dialogue.json, creative output, visual analysis. PC is the 8th canonical agent.

**Key Decisions:**
- **Scene-batched TTS:** PC calls the ElevenLabs text-to-dialogue endpoint once per scene, batching all lines for that scene with their assigned voice_ids. Combined audio is sliced into per-line files using ffmpeg + voice_segments timestamps.
- **Scene-level stability:** PC sets `settings.stability` per-scene based on emotional range (calm scenes higher, intense scenes lower). Individual line emotion is handled by bracket notation in the text.
- **Frame composition:** PC crafts narrative-driven composition prompts per frame, using formula tags to determine shot structure, and calls Flux 2 Pro with narrative prompts describing the frame's present cast, location, and props.
- **Frame-audio alignment:** After both workstreams, PC assigns duration and timeline position to every frame.
- **Concurrency strategy:** Scene TTS calls and frame compositions run in parallel. Scene calls parallelize across scenes up to rate limit. Frame compositions parallelize independently.

**Failure Handling:**
- Dialogue endpoint fails for a scene: Retry 3x. If still failing: fall back to individual `/v1/text-to-speech/{voice_id}/with-timestamps` calls per line (degraded path, loses conversational flow).
- Flux 2 Pro composition fails: Retry 3x with adjusted prompt. After 3: mark frame as failed, surface in approval gate.
- PC crash: Director detects exit, reads `logs/production_coordinator/context.json`, re-spawns. Completed scenes/frames are not re-done — PC resumes from checkpoint.

---

### VIDEO AGENT

**Agent ID:** `video_agent`
**Model:** `claude-opus-4-6`
**Lifecycle:** Active during Phase 5 (prompt crafting + video generation).

**Activation:** Director dispatches with frame array, all composed images, all audio segments, scene context.

**Key Decisions:**
- **API routing per frame:** `isDialogue: true` → p-video (needs audio for lip sync). `isDialogue: false` → grok-video (image-to-video, no audio input).
- **Motion prompt crafting:** This is the Video Agent's core creative work. Each prompt must describe:
  - Camera movement (static, pan, dolly, zoom, rack focus)
  - Character motion (gesture, expression change, body movement)
  - Environmental motion (wind, water, light, particles)
  - Temporal arc (what changes from start to end of the clip)
- **Duration management:** p-video duration is determined by audio length. grok-video duration comes from Phase 4 alignment. Video Agent ensures prompts target the right duration.
- **Batch strategy:** Can parallelize across frames. Groups by API (all p-video calls, then all grok-video, or interleaved). Respects API rate limits.

**Failure Handling:**
- p-video fails (lip sync issues): Retry with adjusted timing parameters. If lip sync is structurally broken: fallback to grok-video (no lip sync) + audio overlay via ffmpeg in Phase 6 export.
- grok-video fails (artifacts, warping): Retry with simplified motion prompt. Fallback: ken-burns effect (zoom/pan on static frame) generated via FFmpeg.
- Both APIs down: Queue frames, report to Director. Director pauses pipeline and notifies user.

---

---

> **Note — Phase 6 (Export) is programmatic.** There is no `post_fx` agent. The backend runs ffmpeg concat → loudnorm → ffprobe verification → manifest close. See Phase 6 for full specification.

---

## CROSS-CUTTING CONCERNS

---

### ERROR RECOVERY FRAMEWORK

**Principle:** Every phase produces checkpoint data. Every agent can resume from its last checkpoint.

**Checkpoint strategy:**
| Agent | Checkpoint File | What It Saves |
|---|---|---|
| Director | `project_manifest.json` | Phase status, all structural data |
| Creative Coordinator | `logs/creative_coordinator/context.json` | Current sub-phase, completed scene outlines, accumulated context pointer |
| Decomposer | `logs/decomposer/context.json` | Completed profiles, frame extraction progress |
| Scene Coordinator | `logs/scene_coordinator/context.json` | Generation plan, completed assets, current entity |
| Voice Director | `logs/voice_director/context.json` | Completed voice profiles, generated previews, current character |
| Production Coordinator | `logs/production_coordinator/context.json` | Completed scene TTS calls, composed frames, alignment status |
| Video Agent | `logs/video_agent/context.json` | Completed prompts, generated clips, current frame |
| *(Phase 6 is programmatic — no agent checkpoint)* | | |

**Recovery process:**
1. Agent crashes or times out → Sentinel detects via dual-signal heartbeat monitor (state.json mtime >5min OR events.jsonl write gap >5min — see Core Architecture § Sentinel)
2. Agent Process Manager kills zombie PID if still alive, drops `AGENT_STALL_FLAG` or `AGENT_CRASH_FLAG` in `dispatch/flags/` (see Core Architecture § Flag Protocol)
3. Director is awakened via stdin pipe, reads the flag, re-dispatches the agent with same role document
4. Agent reads its `context.json` → resumes from last checkpoint (see Core Architecture § context.json Schema for structure)
5. If `context.json` is corrupted: agent starts from the beginning of its current phase (not the whole pipeline)

**Manifest integrity:**
- ManifestReconciler validates all micro-updates before writing to manifest (see Core Architecture § Manifest Reconciler)
- Manifest has a `version` field incremented on every write (optimistic locking)
- If two agents try to write simultaneously: ManifestReconciler queues writes (single-writer pattern)
- Malformed micro-updates → `dispatch/manifest_queue/dead_letters/` + `MANIFEST_PARSE_FLAG`

---

### COST GOVERNANCE

**Per-project cost tracking:**
```json
// In project_manifest.json → cost
{
  "cost": {
    "estimate": {
      "llm": 15.00,
      "imageGen": 45.00,
      "videoGen": 80.00,
      "tts": 12.00,
      "total": 152.00
    },
    "actual": {
      "llm": 8.50,
      "imageGen": 32.00,
      "videoGen": 0.00,
      "tts": 9.00,
      "total": 49.50
    },
    "budget_cap": null,
    "warnings": []
  }
}
```

**Cost estimation (Phase 0):**
After onboarding, Director estimates total project cost based on: scene count (from source material length estimate), stickiness level (higher = more LLM tokens), resolution/duration targets. Presents estimate to user before starting.

**Runtime cost tracking:**
- Layer 1 Programmatic Gateways intercept every external API call and calculate its cost before returning to the agent (see Core Architecture § Dual-Layer Execution Model)
- Each API call's cost is logged to the agent's events.jsonl and included in the micro-update to the ManifestReconciler
- ManifestReconciler aggregates costs on each manifest update
- Director checks cost against estimate at each phase transition

**Budget alerts:**
- At 80% of estimate: Director logs warning, continues
- At 100% of estimate: Director notifies user via UI ("Project cost has reached the original estimate. Continue?")
- If user sets a hard budget cap: Director pauses at cap and asks user whether to continue or stop

**Retry cost awareness:**
- Each retry is logged with its cost
- After 3 retries on an expensive operation (video gen), Director calculates the cumulative retry cost and factors it into the budget

---

### MUSIC VIDEO PIPELINE BRANCHING

The music video pipeline diverges from story/pitch at specific phases:

**Phase 0 — Onboarding differences:**
- Upload: audio track (MP3/WAV) + optional lyrics text
- Additional UI fields: BPM (auto-detected if not provided), visual style references, performance vs conceptual toggle
- Stickiness default: 3 (Enhance — interpret the music visually)

**Phase 1 — Narrative differences:**
- CC receives: audio track + lyrics (if provided) + user's visual direction
- CC Phase 1 output is a "visual screenplay" not a traditional story outline:
  - Beat map: timestamps of musical sections (intro, verse 1, chorus 1, bridge, etc.)
  - Visual concept per section (what the audience sees during verse 1, chorus 1, etc.)
  - Character/performer roster (if applicable)
  - Location roster per section
  - Mood/energy arc mapped to the music's dynamics
- CC Phase 2: sequential visual outlines per section (not "scenes" — sections aligned to music structure)
- CC Phase 3: detailed visual descriptions per section (not prose narrative — visual direction documents)

**Phase 3 — Voice differences:**
- No dialogue TTS — the audio track IS the audio
- Voice Director's role: audio analysis only
  - Beat detection and timestamp mapping
  - Lyric timing alignment (which word at which timestamp)
  - Energy/dynamics mapping (quiet sections, builds, drops)
  - Output: `audio/analysis/beat_map.json`, `audio/analysis/lyric_timing.json`

**Phase 2 — Decomposition differences:**
- Frames map to musical timestamps, not narrative beats
- Frame count determined by: BPM × section duration × visual density setting
- Fast sections (chorus, high energy): more frames (rapid cuts)
- Slow sections (verse, bridge): fewer frames (longer holds)
- Beat drops: hard cut aligned to exact beat timestamp

**Phase 4 — Production differences:**
- TTS workstream skipped entirely (no dialogue) — unless spoken performer lines exist
- Frame composition workstream runs normally with F14/F15/F16 formula tags
- Alignment uses beat_map.json and lyric_timing.json for frame durations
- Audio segments are slices of the original track, not silence
- No silence — the track plays continuously

**Phase 5 — Video gen differences:**
- All frames go to grok-video (no dialogue shots, no lip sync needed)
- Unless: performance shots with a visible singer → p-video with vocal audio for lip sync
- Motion prompts emphasize rhythm: camera movement synced to BPM, cuts on beats

**Phase 6 — Export differences:**
- No audio mix needed — the track is the audio (just normalize levels via loudnorm)
- Concat order follows beat-aligned clip boundaries
- No transitions — straight cuts on beat boundaries (music video convention)

---

### DIRECTOR LIFECYCLE — DETAILED

The Director is NOT a single long-running process. It's an Opus agent that is invoked at specific moments:

**Invocation points:**
1. **Project creation** (Phase 0): Director runs onboarding logic, initializes project
2. **Phase transitions**: Orchestration layer calls Director to dispatch the next agent
3. **Checkpoint reviews**: When an agent hits a checkpoint (CC Phase 1 done, CC Phase 2 done, etc.), Director is invoked to review
4. **Approval gates**: When the UI sends user approval/rejection, Director is invoked to process it
5. **Error escalation**: When an agent flags a failure, Director is invoked to decide next steps
6. **User mid-project requests**: When user sends feedback via Director chat, Director is invoked to process it

**Between invocations:** Director is dormant. No token cost. The orchestration layer (PipelineRouter + event handlers) manages the event loop.

**Context preservation:** Director reads `project_manifest.json` + `logs/director/events.jsonl` at each invocation to reconstruct full project state. No need for persistent memory — the manifest IS the memory.

**Cost implication:** Director is invoked ~15–25 times over a full pipeline run. Each invocation is a focused task (review this output, dispatch this agent, process this feedback). Total Director LLM cost: ~$2–5 for a typical project.

---

### REJECTION FLOW SUMMARY

| Approval Gate | What User Sees | Rejection Scope | Max Retries | Fallback |
|---|---|---|---|---|
| Phase 1 (Creative) | Full text viewer | Whole output or specific scenes | 3 full cycles | "Adjust stickiness or provide more direction" |
| Phase 3 (Visual & Voice) | Card gallery | Per-card or bulk | 3 per asset | "Upload your own reference" |
| Phase 4 (Production) | Frame gallery + audio | Per-frame image, per-scene/line audio | 3 per item | "Accept current or upload reference" |
| Phase 5 (Video) | Video player | Per-clip or bulk | 3 per clip | "Use Ken Burns fallback" |
| Phase 6 (Export) | Final player + download | No gate — deterministic | N/A | Re-open previous phase from landing |

---

### CANONICAL ID, TAGGING & NAMING SYSTEM

Every entity, file, status, relationship, and reference in the project follows predictable, parseable patterns. This allows:
- Any agent to derive file paths from IDs without being told where things are
- The UI to render cards, galleries, players, and progress indicators by iterating manifest arrays
- The API to expose RESTful endpoints that map 1:1 to entity IDs
- Any component to find all references to an entity by searching for its ID string
- Deterministic file path resolution — given an ID, the path is always knowable

#### ID Format Rules

All IDs follow the pattern: `{type_prefix}_{zero_padded_number}_{optional_slug}`

- **Type prefix**: identifies the entity type. Always lowercase, always present.
- **Number**: zero-padded, globally sequential within its type. Assigned by the Decomposer (Phase 2) or by the creating agent.
- **Slug**: lowercase, hyphens for spaces, stripped of special characters. Present on entities that have human-readable names. Derived from the entity's display name.

#### Entity ID Table

| Entity | Prefix | Digits | Slug | Full ID Example | Generated By | When |
|---|---|---|---|---|---|---|
| Project | `sw` | 8 (uuid) | yes | `sw_a3f8c1e9_the-last-garden` | App Backend | Phase 0, Modal 1 |
| Scene | `scene` | 2 | no | `scene_01` | Decomposer | Phase 2 |
| Frame | `f` | 3 | no | `f_001` | Decomposer | Phase 2 |
| Cast Member | `cast` | 3 | yes | `cast_001_sarah` | Decomposer | Phase 2 |
| Location | `loc` | 3 | yes | `loc_001_greenhouse` | Decomposer | Phase 2 |
| Prop | `prop` | 3 | yes | `prop_001_leather_journal` | Decomposer | Phase 2 |
| Dialogue Line | `d` | 3 | no | `d_001` | Decomposer | Phase 2 |
| Mood Board | `mood` | 3 | no | `mood_001` | Scene Coordinator | Phase 5 |
| Formula Tag | `F` | 2 | no | `F07` | Decomposer | Phase 2 |
| Gate | `gate` | — | yes | `gate_phase1_creative` | Director | Per phase |
| Directive | `dir` | — | yes | `dir_cc_proceed_skeleton` | Director | Per directive |
| Agent Session | — | — | — | `creative_coordinator` | Orchestrator | On spawn |
| Batch (parallel workers) | `batch` | 3 | no | `batch_001` | CC / any orchestrator | Phase 1 sub-phase 3, etc. |
| Section (music video) | `section` | 2 | yes | `section_01_verse1` | Decomposer | Phase 2 (music video only) |

#### ID Parsing Rules

Any component can determine entity type from the prefix:

```
sw_*          → project
scene_*       → scene
f_*           → frame
cast_*        → cast member
loc_*         → location
prop_*        → prop
d_*           → dialogue line
mood_*        → mood board
F*            → frame formula tag
gate_*        → approval gate
dir_*         → agent directive
batch_*       → parallel worker batch
section_*     → music video section
```

#### File Path Derivation

Given an entity ID, the file path is always deterministic. No lookups needed.

**Profile files (JSON):**
| Entity | ID | Derived Path |
|---|---|---|
| Cast | `cast_001_sarah` | `cast/cast_001_sarah.json` |
| Location | `loc_001_greenhouse` | `locations/loc_001_greenhouse.json` |
| Prop | `prop_001_leather_journal` | `props/prop_001_leather_journal.json` |

**Generated image files:**
| Asset Type | ID | Derived Path |
|---|---|---|
| Cast composite | `cast_001_sarah` | `cast/composites/cast_001_sarah_ref.png` |
| User-uploaded cast ref | `cast_001_sarah` | `cast/user_references/cast_001_sarah_user.png` |
| Location primary | `loc_001_greenhouse` | `locations/primary/loc_001_greenhouse.png` |
| Location derived view | `loc_001_greenhouse` + view | `locations/derived/loc_001_greenhouse_{view}.png` |
| Prop generated | `prop_001_leather_journal` | `props/generated/prop_001_leather_journal.png` |
| Prop user reference | `prop_001_leather_journal` | `props/user_references/prop_001_leather_journal_user.png` |
| Mood board | `mood_001` | `assets/active/mood/mood_001.png` |
| Composed frame | `f_001` | `frames/composed/f_001_gen.png` |

**Video files:**
| Asset Type | ID(s) | Derived Path |
|---|---|---|
| Video prompt | `f_001` (seq 001) | `video/prompts/001_f_001_prompt.json` |
| Video clip | `f_001` (seq 001) | `video/clips/001_f_001.mp4` |
| Video clip (chunked) | `f_005` (seq 005, chunk 1) | `video/clips/005_f_005_c001.mp4` |
| Draft assembly | project slug | `video/assembled/project_{slug}_draft.mp4` |
| Final export | project slug | `video/export/project_{slug}_final.mp4` |

**Audio files:**
| Asset Type | ID | Derived Path |
|---|---|---|
| Dialogue line audio | `d_001` | `audio/dialogue/d_001.mp3` |
| Dialogue line timestamps | `d_001` | `audio/dialogue/d_001_timestamps.json` |
| Scene combined dialogue | `scene_01` | `audio/dialogue/scenes/scene_01_dialogue.mp3` |
| Narration segment | `scene_01` | `audio/narration/scene_01_narration.mp3` |
| Frame audio segment | `f_001` | `audio/segments/f_001_audio.mp3` |
| Beat map (music video) | — | `audio/analysis/beat_map.json` |
| Lyric timing (music video) | — | `audio/analysis/lyric_timing.json` |

**Prompt files:**
| Asset Type | ID | Derived Path |
|---|---|---|
| Video prompt | `f_001` | `frames/prompts/f_001_video_prompt.json` |

**Agent state files:**

Each agent folder always contains: `state.json`, `events.jsonl`, `context.json`. Orchestrator agents also have: `agent_comms.json`, `user_messages.json`. Director also has: `project_brief.md`. CC also has: `directive.json`.

| Agent | State Folder |
|---|---|
| Director | `logs/director/` |
| Creative Coordinator | `logs/creative_coordinator/` |
| Decomposer | `logs/decomposer/` |
| Scene Coordinator | `logs/scene_coordinator/` |
| Voice Director | `logs/voice_director/` |
| Production Coordinator | `logs/production_coordinator/` |
| Video Agent | `logs/video_agent/` |
| *(Phase 6 — programmatic, no agent logs)* | |

**Gate and directive files:**
| Type | Derived Path |
|---|---|
| Gate file | `dispatch/updates/gate_{phase}_{name}.json` |
| Directive file | `logs/{agent_id}/directive.json` |
| User feedback | `dispatch/updates/user_feedback_{phase}.json` |
| Clarification | `dispatch/updates/director_clarification.json` |
| Clarification response | `dispatch/updates/director_clarification_response.json` |

#### Status Tags

Every entity that tracks progress uses a canonical status value. These are the ONLY valid status strings.

**Phase status** (in `project_manifest.json` → `phases.phase_N.status`):
| Status | Meaning |
|---|---|
| `pending` | Phase has not started and is not yet ready to start |
| `ready` | Previous phase is complete, this phase can begin |
| `in_progress` | Phase is actively running (agent session alive) |
| `awaiting_review` | Agent work complete, awaiting Director or user review |
| `complete` | Phase is done, all outputs verified |
| `failed` | Phase encountered an unrecoverable error |

**Valid phase status transitions:**
```
pending → ready → in_progress → awaiting_review → complete
                                    ↓
                               in_progress (revision cycle)
                                    ↓
pending → ready → in_progress → failed
```

**Frame status** (in `project_manifest.json` → `frames[].status`):
| Status | Meaning |
|---|---|
| `pending` | Frame exists in manifest, no work done yet |
| `image_composing` | Scene Coordinator is generating the composed image |
| `image_composed` | Composed image exists at `generatedImagePath` |
| `audio_aligned` | Audio segment assigned and timing set |
| `video_prompting` | Video Agent is crafting the motion prompt |
| `video_prompted` | Motion prompt written to `frames/prompts/` |
| `video_generating` | Video API call in progress |
| `video_complete` | Video clip exists at `videoClipPath` |
| `failed` | Generation failed after max retries |

**Valid frame status transitions:**
```
pending → image_composing → image_composed → audio_aligned → video_prompting → video_prompted → video_generating → video_complete
Any state → failed
```

**Cast/Location/Prop asset status** (in manifest arrays):
| Status | Meaning |
|---|---|
| `profile_only` | Profile JSON exists, no visual asset yet |
| `generating` | Image generation in progress |
| `generated` | Generated image exists |
| `user_uploaded` | User provided their own reference image |
| `approved` | User has approved the visual asset |
| `regenerating` | User requested regeneration |

**Dialogue line status** (in `dialogue.json`):
| Status | Meaning |
|---|---|
| `pending` | Direction written, no audio yet |
| `generating` | ElevenLabs API call in progress |
| `generated` | Audio file exists at `audio/dialogue/{dialogueId}.mp3` |
| `approved` | User approved the voice performance |
| `regenerating` | User requested re-generation with notes |

#### Cross-Reference Convention

When entities reference each other, they ALWAYS use the full canonical ID. Never a display name, never a partial reference, never an index.

**Frame referencing other entities:**
```json
{
  "frameId": "f_003",
  "sceneId": "scene_01",
  "formulaTag": "F04",
  "castIds": ["cast_001_sarah"],
  "locationId": "loc_001_greenhouse",
  "propIds": ["prop_001_leather_journal"],
  "dialogueRef": "d_001"
}
```

**Dialogue referencing frame and cast:**
```json
{
  "dialogueId": "d_001",
  "sceneId": "scene_01",
  "frameId": "f_003",
  "castId": "cast_001_sarah"
}
```

**Cast profile referencing scenes and relationships:**
```json
{
  "castId": "cast_001_sarah",
  "scenesPresent": ["scene_01", "scene_02", "scene_07"],
  "relationships": [
    {"castId": "cast_002_james", "relationship": "ex-partner"}
  ]
}
```

**Location referencing scenes and mood per scene:**
```json
{
  "locationId": "loc_001_greenhouse",
  "scenesUsed": ["scene_01", "scene_06", "scene_12"],
  "moodPerScene": {
    "scene_01": "discovery",
    "scene_06": "confrontation",
    "scene_12": "resolution"
  }
}
```

#### UI Rendering Rules

The UI renders all entities by iterating manifest arrays. ID patterns enable predictable card building:

**Cast card**: Read `manifest.cast[]` → for each entry, resolve `profilePath` to load full profile, resolve `compositePath` to load thumbnail (or show placeholder if null), display `name` and summary from profile.

**Location card**: Same pattern with `manifest.locations[]`.

**Prop card**: Same pattern with `manifest.props[]`.

**Frame card**: Read `manifest.frames[]` → resolve `generatedImagePath` for thumbnail, resolve `dialogueRef` to `dialogue.json` to show dialogue text, display `formulaTag` as badge, show `status` as progress indicator.

**Timeline view**: Iterate `manifest.frames[]` in order → each frame's `frameId` maps to a clip in `video/clips/`. Audio from `audioSegmentPath`. Duration from frame timing data.

**Status badges** use the canonical status strings with consistent color mapping:
| Status | Color | Icon |
|---|---|---|
| `pending` | gray | circle-outline |
| `ready` | blue | play-circle |
| `in_progress` | amber | spinner |
| `awaiting_review` | purple | eye |
| `complete` | green | check-circle |
| `failed` | red | x-circle |
| `generating` | amber | spinner |
| `generated` | green | check |
| `approved` | green-bold | check-double |
| `regenerating` | orange | refresh |
| `user_uploaded` | blue | upload |
| `profile_only` | gray | file-text |

#### API Endpoint Mapping

Entity IDs map directly to RESTful API routes:

```
GET  /api/project/{projectId}                     → project manifest
GET  /api/project/{projectId}/frames              → all frames
GET  /api/project/{projectId}/frames/{frameId}    → single frame
GET  /api/project/{projectId}/cast                → all cast
GET  /api/project/{projectId}/cast/{castId}       → single cast profile
GET  /api/project/{projectId}/locations            → all locations
GET  /api/project/{projectId}/locations/{locId}    → single location profile
GET  /api/project/{projectId}/props               → all props
GET  /api/project/{projectId}/props/{propId}      → single prop profile
GET  /api/project/{projectId}/dialogue            → full dialogue.json
GET  /api/project/{projectId}/dialogue/{dId}      → single dialogue entry
GET  /api/project/{projectId}/gates               → all gate statuses
POST /api/project/{projectId}/gates/{gateId}      → approve/reject gate
PUT  /api/project/{projectId}/cast/{castId}       → update cast profile (user edit)
PUT  /api/project/{projectId}/locations/{locId}    → update location profile
PUT  /api/project/{projectId}/props/{propId}      → update prop profile
```

All endpoints accept and return JSON. Entity IDs in URLs match manifest IDs exactly.

#### Agent Session Registry

| Agent ID | Display Name | Role | Session Persistence |
|---|---|---|---|
| `director` | Director | Orchestrator, QA, user communication | Persistent for project lifetime |
| `creative_coordinator` | Creative Coordinator | Narrative writing, prose orchestration | Persistent for Phase 1 |
| `decomposer` | Decomposer | Screenplay → structured data | Exits on completion (Phase 2) |
| `scene_coordinator` | Scene Coordinator | Image generation, visual assets | Persistent for Phase 3 |
| `voice_director` | Voice Director | Voice profiling, TTS generation | Persistent for Phase 3 |
| `production_coordinator` | Production Coordinator | Bulk TTS, frame composition, alignment | Persistent for Phase 4 |
| `video_agent` | Video Agent | Video prompts, video generation | Persistent for Phase 5 |

All agents run with `--dangerously-skip-permissions` and zero timeouts. Sessions are managed by the Agent Process Manager (see Core Architecture § Module C). Agents interact with external APIs exclusively through CLI Skills (see Core Architecture § Skill Registry) — never via raw HTTP calls. Sessions are killed by the Process Manager on phase close or project close.

#### Formula Tag Reference (F01–F18)

| Tag | Type | Description | Duration Method |
|---|---|---|---|
| `F01` | Character | Single character focus, emotional portrait | Fixed 2-4s |
| `F02` | Character | Two-character interaction | Fixed 3-5s |
| `F03` | Character | Group scene (3+ characters) | Fixed 3-6s |
| `F04` | Dialogue | Close-up speaking shot (single) | Audio-driven |
| `F05` | Dialogue | Over-shoulder dialogue exchange | Audio-driven |
| `F06` | Dialogue | Wide dialogue (characters + environment) | Audio-driven |
| `F07` | Environment | Establishing shot (full location) | Fixed 3-5s |
| `F08` | Environment | Detail/atmosphere shot | Fixed 2-3s |
| `F09` | Environment | Transition shot (moving between spaces) | Fixed 1-2s |
| `F10` | Action | Character in motion | Fixed 2-4s |
| `F11` | Action | Interaction with prop/object | Fixed 2-4s |
| `F12` | Time | Time passage montage frame | Fixed 1-3s |
| `F13` | Time | Flashback/memory frame | Fixed 2-4s |
| `F14` | Music Video | Beat-synced visual | Beat-driven |
| `F15` | Music Video | Lyric visualization | Lyric-driven |
| `F16` | Music Video | Performance shot | Fixed 2-5s |
| `F17` | Transition | Narrative transition (scene bridge) | Fixed 1-2s |
| `F18` | Cinematic | Cinematic emphasis (slow push, rack focus, dramatic reveal) | Fixed 2-5s |

Formula tags determine:
- Which video generation API to use (dialogue F04-F06 → p-video with audio; all others → grok-video)
- Duration calculation method (audio-driven vs fixed vs beat-driven)
- Composition approach for the Scene Coordinator
- Motion prompt strategy for the Video Agent

#### Music Video Tag Differences

In the music video pipeline:
- `scene_` prefix is replaced by `section_` (e.g., `section_01_verse1`, `section_02_chorus1`)
- F14/F15/F16 are heavily used; F04-F06 only used if the video has spoken performer lines
- Dialogue entries in `dialogue.json` are marked with `"type": "lyric"` instead of `"type": "dialogue"`
- Frame timing is beat-driven rather than narrative-driven

#### Naming Convention Summary

| Thing | Convention | Example |
|---|---|---|
| Entity IDs | `{prefix}_{zero_padded}_{slug}` | `cast_001_sarah` |
| All project paths | snake_case | `cast/composites/cast_001_sarah_ref.png` |
| TypeScript/JSON fields | camelCase | `castIds`, `frameId`, `dialogueRef` |
| Agent IDs | snake_case | `scene_coordinator` |
| Agent display names | Title Case | Scene Coordinator |
| Status values | snake_case | `awaiting_review`, `image_composed` |
| Formula tags | `F` + zero-padded 2 digits | `F07` |
| Gate IDs | `gate_{phase}_{name}` | `gate_phase1_creative` |
| Phase references | `phase_{n}` | `phase_2` |
| Section IDs (music video) | `section_{nn}_{slug}` | `section_01_verse1` |
| Agent model | `claude-opus-4-6` | All 7 agents |
| Sub-agent model | `claude-sonnet-4-6` | Prompt crafting workers only |

---

### CANONICAL DIRECTORY STRUCTURE

Every project directory follows this exact structure. Scaffolded at Phase 0, Modal 1.

```
{project_id}_{slug}/
├── source_files/                                   ← ALL user input + onboarding_config.json
│   ├── onboarding_config.json
│   ├── {uploaded_files}
│   ├── pitch_input.txt                             ← pitch_idea pipeline only
│   └── music_direction.txt                         ← music_video pipeline only
├── config/
├── creative_output/
│   ├── outline_skeleton.md                         ← CC sub-phase 1
│   ├── scene_outlines/
│   │   └── scene_{nn}_outline.md                   ← CC sub-phase 2 (one per scene)
│   ├── scenes/
│   │   └── scene_{nn}_draft.md                     ← CC sub-phase 3 worker drafts
│   └── creative_output.md                          ← THE narrative (screenplay/novel hybrid)
├── cast/
│   ├── cast_{nnn}_{slug}.json                      ← profile (Decomposer)
│   ├── composites/
│   │   └── cast_{nnn}_{slug}_ref.png               ← generated composite (Scene Coordinator)
│   └── user_references/
│       └── cast_{nnn}_{slug}_user.png              ← user-uploaded override
├── locations/
│   ├── loc_{nnn}_{slug}.json                       ← profile (Decomposer)
│   ├── primary/
│   │   └── loc_{nnn}_{slug}.png                    ← primary view (Scene Coordinator)
│   └── derived/
│       └── loc_{nnn}_{slug}_{view}.png             ← alternate views
├── props/
│   ├── prop_{nnn}_{slug}.json                      ← profile (Decomposer)
│   ├── generated/
│   │   └── prop_{nnn}_{slug}.png                   ← generated image (Scene Coordinator)
│   └── user_references/
│       └── prop_{nnn}_{slug}_user.png              ← user-uploaded override
├── assets/
│   └── active/
│       └── mood/
│           └── mood_{nnn}.png                      ← mood boards (Scene Coordinator)
├── frames/
│   ├── composed/
│   │   └── f_{nnn}_gen.png                         ← composed frame image (Scene Coordinator)
│   └── prompts/
│       └── f_{nnn}_video_prompt.json               ← motion prompt (Video Agent)
├── audio/
│   ├── dialogue/
│   │   └── d_{nnn}.mp3                             ← per-line TTS audio (Voice Director)
│   ├── narration/
│   │   └── scene_{nn}_narration.mp3                ← narration audio (Voice Director)
│   ├── segments/
│   │   └── f_{nnn}_audio.mp3                       ← per-frame audio segment (alignment)
│   └── analysis/                                   ← music_video pipeline only
│       ├── beat_map.json
│       └── lyric_timing.json
├── video/
│   ├── clips/
│   │   ├── scene_{nn}_clip_f_{nnn}.mp4             ← per-frame video clip
│   │   └── normalized/                             ← codec-normalized clips for Phase 6 concat
│   ├── assembled/
│   │   └── project_{slug}_draft.mp4                ← stitched draft (Phase 6)
│   └── export/
│       └── project_{slug}_final.mp4                ← final deliverable
├── dialogue.json                                   ← ALL dialogue with [bracket] directions (Decomposer)
├── logs/
│   ├── director/
│   │   ├── state.json
│   │   ├── project_brief.md
│   │   ├── user_messages.json
│   │   ├── agent_comms.json
│   │   ├── events.jsonl
│   │   └── context.json
│   ├── creative_coordinator/
│   │   ├── state.json
│   │   ├── directive.json
│   │   ├── agent_comms.json
│   │   ├── events.jsonl
│   │   └── context.json
│   ├── decomposer/
│   │   ├── state.json
│   │   ├── events.jsonl
│   │   └── context.json
│   ├── scene_coordinator/
│   │   ├── state.json
│   │   ├── directive.json
│   │   ├── events.jsonl
│   │   ├── context.json
│   │   └── visual_analysis.json
│   ├── voice_director/
│   │   ├── state.json
│   │   ├── directive.json
│   │   ├── events.jsonl
│   │   └── context.json
│   ├── video_agent/
│   │   ├── state.json
│   │   ├── directive.json
│   │   ├── events.jsonl
│   │   └── context.json
├── dispatch/
│   ├── updates/
│   │   ├── gate_{phase}_{name}.json                ← approval gate files
│   │   ├── user_feedback_{phase}.json              ← user revision feedback
│   │   └── director_clarification.json             ← clarification Q&A
│   ├── manifest_queue/                             ← micro-update files for ManifestReconciler
│   │   └── dead_letters/                           ← malformed micro-updates (parse failures)
│   └── flags/                                      ← circuit breaker flag files (Sentinel)
└── project_manifest.json                           ← THE project spine (all structured data)
```

All file/folder names are snake_case. All paths in the manifest are relative to the project root. Agent IDs are the canonical 7: `director`, `creative_coordinator`, `decomposer`, `scene_coordinator`, `voice_director`, `production_coordinator`, `video_agent`. Phase 6 (Export) is programmatic — no agent.

---

### STICKINESS QUICK REFERENCE

| Level | Label | Permission (stored in `stickinessPermission`) |
|---|---|---|
| 1 | Preserve | "Do not alter the original concept or content; only format, structure, and organize as-is." |
| 2 | Polish | "Preserve all original content; you may smooth transitions, tighten phrasing, and add minor stage directions." |
| 3 | Enhance | "Follow the original direction; you may add transitional scenes, flesh out environments, and apply full literary craft." |
| 4 | Expand | "Use the original as a foundation; you may add scenes, develop characters, build subplots, and restructure arcs." |
| 5 | Create | "Full creative freedom; use the source as a seed and build an original work from it." |

**Defaults by pipeline:** `story_upload` → 2 (Polish), `pitch_idea` → 5 (Create), `music_video` → 3 (Enhance)

---

*End of Master Operations Plan. This is the single source of truth for the ScreenWire AI pipeline. All previous planning documents are retained as historical reference but this document governs.*
