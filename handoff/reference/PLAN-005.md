---
id: PLAN-005
title: "Morpheus Studio: Socratic Chat Agent, Visual-First Explore-Image Loop & 4-Pillar Workspace-Conversation Architecture"
domain: Business
project: MorpheusWire
status: active
drafted_by: Claret (Antigravity / Gemini)
reviewed_by: [Nik, Eve]
related_tasks: ["[[Business/Projects/MorpheusWire/Tasks/TASK-215-chat-prompt-tune]]", "[[Business/Projects/MorpheusWire/Tasks/TASK-216-socratic-workspace-chat]]"]
related_experiments: ["[[Business/Projects/MorpheusWire/Experiments/EXP-016-graph-notebook]]", "[[Business/Projects/MorpheusWire/Experiments/EXP-017-exploration-media]]", "[[Business/Projects/MorpheusWire/Experiments/EXP-018-socratic-workspace-harness]]"]
created_at: 2026-10-25
updated_at: 2026-10-25
---

# PLAN-005: Socratic Chat Agent, Visual-First Explore-Image Loop & Workspace-Conversation Architecture

## 1. Core Product Law (Nik's Directives `D-20261025-004` & `D-20261025-005`, 2026-10-25)

1. **Workspaces Own Conversations (`1 Workspace = 1 Conversation`):**
   - Each workspace in a project is represented as its own conversation thread, named dynamically by what it builds (e.g., `Film · 16:9`, `Trailer · 16:9`, `Comic · 2:3`, `Music video · 9:16 · Anime`).
   - **Auto-Continue on Open:** Opening a project automatically resumes the **last active workspace/conversation** the user was working in (`updated_at` order). Users doing quick one-off shots never have to manage workspace menus manually.
   - **Safe Rollout Gate:** Multi-conversation UI and routes stay gated behind `STUDIO_CONVERSATIONS_ENABLED=true` until the Supabase migrations (`20261025230525` + `20261025231536`) are applied in production.
   - **Shared Story Graph, Isolated Media & Transcript State:** All workspaces in a project share the single canonical StoryAtom Graph (characters, locations, props, time points), allowing a user to build a full film and then immediately reuse that graph to cut trailers, comics, or alternate visual treatments.
2. **The 4-Pillar Boundary (What Creates a New Workspace / Conversation):**
   - Keep workspace branching simple and deterministic. A new workspace (and its paired conversation) is created **only** when one of the **4 Core Pillars** changes:
     1. **Output Type (`output`):** `film` | `trailer` | `social` | `comic` | `music_video`.
     2. **Aspect Ratio (`aspect_ratio`):** `16:9` | `9:16` | `1:1` | `4:5` | `2:3` | `3:2` | `21:9` | `4:3` | `3:4`.
     3. **Scope (`time_points[]` & `runtime_seconds`):** Full story spine vs. a specific scene subset or target runtime duration (e.g., cutting a 60s trailer from a full film, or expanding a trailer into a full film). Note: `story_atom_workspace` stores `name`, `output`, `aspect_ratio`, `time_points[]`, and `media_style` (node ID), while the Studio conversation row stores `conversation_id`, `runtime_seconds`, `media_style` label, and `scope_label`.
     4. **Media Style (`media_style`):** A major visual style shift (e.g., `Photorealistic Live-Action` -> `Comic Book` or `Anime`) that alters the existing generated media wholesale.
3. **Chat Deferral / Spawning a New Workspace Conversation:**
   - If the user is talking inside an established workspace (e.g., `Film · 16:9`) and asks for work that crosses any of the 4 pillars (e.g., *"Let's cut a trailer from this"* or *"Let's do an anime version"*), the chat agent **defers to a new workspace conversation**:
     - Preserves the current workspace and its media intact.
     - Creates the new StoryAtom workspace + linked Studio conversation.
     - Emits a `conversation_switched` SSE event that automatically switches the Studio UI into the new conversation/workspace and picks up the interview seamlessly against the existing graph materials.
4. **Visual-First Socratic Elicitation via Explorative Images (`gpt-image-2` Low-Quality Concept Sketches):**
   - **Showcase Through Images Instead of Harsh Questioning:** Instead of interrogating the creator with dry text questions first, the chat agent proactively generates low-quality concept sketches from whatever story context exists so far (`fill_fields` `action: "explore"`, calling OpenAI `gpt-image-2` with `quality: "low"` and no daily cap), displays them on `<ExploreCard>`, and asks a warm Socratic question anchored to that image:
     - **Character Look:** *"Okay, for **[Character]**, I generated a quick concept sketch from what we have so far—is this close to what you're picturing, or what parts of their look, style, or lighting would you change?"*
     - **Visual Style & Lighting:** *"I generated a quick concept sketch in this visual style from our story context—is this style close to what you want, or should we try another look or adjust the lighting?"*
   - **Iterative Low-Quality Refinement & Multi-Scene Concept Exploration:**
     - The creator can iterate on the **same character or subject at low quality** (e.g., tweaking jacket color, age, hair, lighting, or visual style via `mode: "iterate"`) or generate **new exploratory concept sketches across different scenes** (`mode: "scene"` / `mode: "lighting"`) before locking confirmed details into the StoryAtom Graph via `fill_fields` (`action: "write"`).

---

## 2. Grounding Against Existing Codebase Contracts

| Architectural Layer | Verified Files (`worktree-TASK-216` & `storyatom-cloud-mcp`) | Status |
| :--- | :--- | :--- |
| **Canonical Workspace Contract** | `storyatom-cloud-mcp/service/sa/workspaces.mjs`: accepts `name`, `output`, `aspect_ratio`, `time_points[]`, `media_style` (node ID) and returns `id`. Studio conversation rows persist `runtime_seconds`, `media_style` label, and `scope_label`. | Verified (`conversation-runtime.mjs`) |
| **Visual-First Explore Sketches** | `studio/explore-images.mjs` (`makeExploreImages`, `buildContextualExplorePrompts`), `studio/chat-tools/fill-fields.mjs` (`sketchOptions`, `explore`), `studio/socratic-workspace-chat.mjs` (`buildExplorePromptsFromContext`) | Verified (`explore-images.test.mjs`, `fill-fields.test.mjs`, `socratic-workspace-chat.test.mjs`) |
| **Conversation <-> Workspace Service** | `studio/store.mjs`, `studio/conversation-runtime.mjs`, `supabase/migrations/20261025230525_studio_conversations_and_scoped_state.sql`, `20261025231536_studio_conversations_pillars.sql` | Verified (`conversation-runtime.test.mjs`, `multiple-conversations.test.mjs`) |
| **Studio UI Selector & ExploreCard** | `src/studio/StudioRoom.tsx`, `src/studio/ExploreCard.tsx` | Verified (`npm run build` 0 errors) |
| **Hub-and-Spoke Prompting** | `studio/socratic-prompts/00_HUB.md` + 4 lazy Spokes (`SPOKE_WORKSPACE_INTAKE.md`, `SPOKE_CHARACTER_LOOKS.md`, `SPOKE_LOCATIONS_PROPS.md`, `SPOKE_MEDIA_READINESS.md`) | Verified (`socratic-workspace-chat.test.mjs`) |

---

## 3. Visual-First Socratic & 4-Pillar Workspace State Machine

```mermaid
flowchart TD
    ProjectOpen["User Opens Project"] --> ResumeLast["Load Last Active Workspace / Conversation"]
    ResumeLast --> UserTurn["User Sends Message"]
    UserTurn --> Harvest["1. Harvest Intent & 4 Pillars (Output, Aspect, Scope, Media Style) + Story Facts"]

    Harvest --> CheckState{"Is Current Conversation Bound to a Workspace?"}
    CheckState -->|"No (Unbound 'New chat')"| BindInPlace["Bind Current Conversation in Place -> Create StoryAtom Workspace & Auto-Title"]
    CheckState -->|"Yes (Already Bound)"| CheckPillars{"Did User Request a Change to Output, Aspect, Scope, or Media Style?"}

    CheckPillars -->|"No (Same Workspace)"| AuditGap["2. Two-Horizon Gap Audit (Character / Style / Lighting / Scene)"]
    CheckPillars -->|"Yes (New Treatment / Cut / Style)"| DeferBranch["Defer to New Workspace: Spawn New Workspace + Conversation, Keep Existing Graph"]

    BindInPlace --> AuditGap
    DeferBranch --> SwitchUI["Emit SSE conversation_switched -> UI Switches Active Conversation & Workspace"]
    SwitchUI --> AuditGap

    AuditGap --> ExploreSketch["3. Showcase via Low-Quality Concept Sketch (gpt-image-2 low via fill_fields explore)"]
    ExploreSketch --> AskVisual["4. Ask Warm Socratic Question Anchored to Image ('Is this close to what you picture?')"]
    AskVisual --> IterateOrWrite{"User Feedback: Tweak / Try New Scene OR Confirm?"}
    IterateOrWrite -->|"Iterate on Same Image / New Scene"| ExploreSketch
    IterateOrWrite -->|"Confirmed"| MutateGraph["Commit Confirmed Details via fill_fields write / graph_note"]
```

---

## 4. Hub-and-Spoke Prompt Topology (`studio/socratic-prompts/`)

| File | Token Target | Mounted When | Responsibility |
| :--- | :--- | :--- | :--- |
| `00_HUB.md` | ~600 tokens | **Every turn** | Creative partner voice, 4-Pillar Workspace deferral rule, Visual-First Explore-Image Socratic loop (`gpt-image-2` low), Two-Horizon questioning, single-question closer. |
| `SPOKE_WORKSPACE_INTAKE.md` | ~400 tokens | Unbound chat OR 4-pillar change detected | Elicits missing pillars (`output`, `aspect_ratio`, `runtime_seconds`/scope, `media_style`); applies time math (`1 beat = 25 tokens = 7.5s = 1 time point`) and visual style sketches for bare ideas. |
| `SPOKE_CHARACTER_LOOKS.md` | ~450 tokens | Active gap is a character node | Generates low-quality character concept sketches from context (`explore`), asks *"Is this close to what you're picturing?"*, supports iterative low-quality refinement on the same character or across scenes, then writes confirmed traits. |
| `SPOKE_LOCATIONS_PROPS.md` | ~400 tokens | Active gap is a location or prop | Generates low-quality environment and lighting sketches (`explore`), iterates on lighting/mood/style, and resolves location hierarchy (`parent` nesting) and prop relations (`held_by`, `positioned_at`). |
| `SPOKE_MEDIA_READINESS.md` | ~450 tokens | Workspace slice ready for media | Checks cover, cast/place/prop references, storyboard frame wave, and final cut readiness for the active workspace. |

---

## 5. Experiment & Validation Structure: `EXP-018-socratic-workspace-harness`

Validated in [[Business/Projects/MorpheusWire/Experiments/EXP-018-socratic-workspace-harness]]:
1. **Test 1 — First-Contact Auto-Bind & Last-Workspace Resume:** Verified (`routeTurnWorkspace` + `service.list` auto-resume by `updated_at`).
2. **Test 2 — 4-Pillar Deferral (Spawning a New Workspace from Chat):** Verified (`deferOrConfigure` spawns a new workspace + conversation and emits `conversation_switched` while preserving the original conversation).
3. **Test 3 — Visual-First Explorative Image Socratic Loop (`gpt-image-2` low):** Verified (`buildContextualExplorePrompts`, `buildExplorePromptsFromContext`, and `fill_fields` `action: "explore"` synthesize grounded low-quality sketches for character, style, lighting, scene, and iterative refinement with `SKETCH_WAIT_MS` budget protection).
