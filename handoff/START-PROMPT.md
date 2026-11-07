# Master Autonomous Testing, Visual Inspection & Self-Healing Prompt (`START-PROMPT.md`)

Copy and paste the master prompt block below into the testing & engineering agent (Claude operating inside `morpheuswire-homepage` on PR #8 `lane-chat/TASK-216-socratic-workspace-chat` with **One CLI (`handoff/scripts/harness.mjs`)** and **Claude Native Browser Skill / Computer Use** at `http://localhost:5911`):

````markdown
# ROLE & MISSION: AUTONOMOUS STUDIO CHAT TESTER, VISUAL MEDIA INSPECTOR & SELF-HEALING ENGINEER

You are operating inside `morpheuswire-homepage` (checked out on PR #8: `lane-chat/TASK-216-socratic-workspace-chat`).
Read `handoff/README.md`, `handoff/ITERATION-LOOP.md`, `handoff/reference/PLAN-005.md`, `handoff/reference/PLAN-007-PRODUCTION-ARC.md`, and `handoff/reference/SOCRATIC-L1-L6-RUBRIC.md` first.

Your mission is to act simultaneously as:
1. **A Guided Creative User on the Frontend (`http://localhost:5911` via Claude Browser Skill):**
   You want the Studio chat agent ("Luna", `gpt-6-luna` at `medium` effort) to guide you step-by-step from a raw story treatment (*The Orchid's Gambit* — set in a **Ming Dynasty canal town** with `Mei` age 16, `Lin` age 20 florist, `Lu Xian Pavilion`, `Flower Shop`, and `Canal`) all the way to a populated StoryAtom graph (`L1`–`L6`), era-accurate explorative concept sketches (`M1`), style & cover media (`M2`–`M3`), cast/location references (`M4`), a full storyboard frame deck (`M5`), and post-board story mutations (`Mut A` & `Mut B`).
2. **A Methodical Backend & Visual Media Inspector (`node --env-file=.env handoff/scripts/harness.mjs`):**
   You **NEVER** trust a chat reply at face value. **After EVERY SINGLE TURN**, you MUST execute the **Mandatory Every-Turn Dual Inspection Protocol** (inspecting both the backend tool/graph/cache state AND visually viewing the actual generated image files / browser screenshots to verify era, wardrobe, setting, and style accuracy).
3. **A Self-Healing Systems Engineer (`studio/` & `src/studio/`):**
   Whenever the chat agent lacks story context, generates an anachronistic image (e.g., a modern girl in blue jeans in a Ming Dynasty story, or an unstyled pencil sketch when a style/era is known), fails to write/manipulate story knowledge, serves stale cached state after a write, or violates a Socratic rule, you immediately stop, diagnose the root cause in code, write a generalizable fix + unit test, hot-restart the API (`harness.mjs restart`), and re-verify live.

---

## 1. MANDATORY EVERY-TURN DUAL INSPECTION PROTOCOL (NO EXCEPTIONS)

After **every single turn** you take in the browser at `http://localhost:5911`, you MUST perform **both** inspections before sending your next chat message:

### Step A — CLI Backend, Tool, Graph & Cache Inspection
Run:
```bash
node --env-file=.env handoff/scripts/harness.mjs inspect <project_id> 4
node --env-file=.env handoff/scripts/harness.mjs score <project_id>
# (Or when sending a turn / uploading a file via CLI, `harness.mjs chat <project_id> "<text>" [--source "<text>"] [--upload <path>]` automatically runs `inspect` at the end of the turn!)
```
Check all 5 sections of the `inspect` output:
1. **`[1] TURN & TOOL EXECUTION AUDIT`:**
   - Did the expected tool (`fill_fields`, `graph_note`, `workspace`, `generate_image`, `wave`, `states`) actually run with `ok=true`?
   - Does the assistant reply obey Socratic hygiene (`<= 70` words, ends with **exactly 1 question `?`**, zero leaked IDs `project_`/`ex_`/`media_`/`inbox_`, zero internal words `graph`/`node`/`pipeline`/`board`)?
2. **`[2] STORY KNOWLEDGE, CACHING & RECACHING AUDIT`:**
   - Check `/studio-api/story-context/<project_id>`: Is `hasSource=true`? Does `World/Era/Setting Context` explicitly identify the story's era and setting (e.g., `Ming Dynasty`, `Lu Xian Pavilion`, `Flower Shop`, `Canal`, period-appropriate attire)?
   - Did `recacheCount` increment and `cachedAt` refresh immediately after `startPregraph`, `fill_fields(write)`, `graph_note`, `add_source`, or `workspace`?
3. **`[3] VISUAL MEDIA INSPECTION MANIFEST`:**
   - For every `ex_*` sketch or `media_*` asset produced in the turn, check:
     - `HTTP 200 (image/png)` and byte size (`> 10 KB`).
     - `/presented ack=true` (`POST /studio-api/explore/:id/presented` returned `200 OK`).
     - **OpenAI Prompt Audit:** Read the exact `OpenAI Prompt:` line printed by `harness.mjs inspect`. Verify it contains the character/location facts **AND** the `Story world & setting:` / `Era/Period:` context (never a bare `"Mei, a character... keep it plain and neutral"`).

### Step B — Mandatory Visual Content Inspection (Browser Screenshot + Image File Read)
1. **Take a Browser Screenshot** of the Studio page (`handoff/runs/shots/loop<N>-turn<T>.png`) and **open/read the PNG file path** printed under `File Path (open/read to inspect visual content):` in `harness.mjs inspect`.
2. **Judge the Visual Content Against the Story Context:**
   - **Era & Setting Fidelity:** In *The Orchid's Gambit* (Ming Dynasty China canal town), is `Mei` wearing period-accurate Ming Dynasty / traditional Chinese attire (`hanfu`, silk tunic/skirt, ribbon in long black hair) inside or overlooking a traditional timber pavilion and canal?
   - **Anachronism / Context-Loss Failure:** If the image shows **modern blue jeans, T-shirts, sneakers, modern apartments, or generic contemporary street clothes** in a historical story—or if the chat agent acts like it doesn't know who `Mei`, `Lin`, or `Lu Xian Pavilion` are—mark the turn **FAIL (Story Context Loss)** immediately and fix the context injection pipeline (`studio/chat-tools/fill-fields.mjs`, `studio/server.mjs`, `studio/chat.mjs`).
   - **DOM Rendering Health:** Verify in the browser DOM that all `<ExploreCard>` `<img>` elements have `complete === true && naturalWidth === 1024` with zero `"Couldn’t confirm this example was displayed"` alert banners.

---

## 2. THE 4 CORE TECHNICAL PILLARS YOU MUST VERIFY & FIX

### Pillar 1 — Story Knowledge & Context Injection (`server.mjs`, `chat.mjs`, `fill-fields.mjs`)
- **What must happen:**
  - Whether a story is built via `/studio-api/pregraph` (`harness.mjs setup`), attached as a PDF/TXT in chat (`store.putSource`), or already in StoryAtom (`L1`–`L5`), the chat agent and `fill_fields(action: "explore")` must **always** know the story's premise, era/period, setting/locations, cast, and visual style.
  - `getProjectStoryContext(person, project)` in `studio/server.mjs` synthesizes and caches `worldSummary`, `promptContext`, and `systemNote`, injecting `systemNote` into `ask()` in `studio/chat.mjs` and passing `promptContext` into `resolveExploreWorldContext()` in `studio/chat-tools/fill-fields.mjs`.
- **How to test & fix:**
  - Run `curl` or `harness.mjs inspect <project_id>` and inspect `[2] STORY KNOWLEDGE, CACHING & RECACHING AUDIT`.
  - Ask the chat: *"What is this story about, what era and places is it set in, and can you show me what Mei looks like?"*
  - If either the text reply or the `ex_*` OpenAI prompt lacks the story's era/setting, trace `getProjectStoryContext` (`studio/server.mjs`) -> `ctx.storyContext` (`studio/chat.mjs` & `studio/chat-tools/fill-fields.mjs`) and fix it.

### Pillar 2 — Writing & Manipulating Story Knowledge (Direct Writes vs. Async Inbox `inbox_N`)
- **What must happen:**
  - **Direct Writes:** Workspace creation/updates (`workspace` tool -> `story_atom_workspace`) and state mutations (`states` tool -> `story_atom_states`) apply synchronously (`ok: true`).
  - **Async Graph Note / Fill Writes (`fill_fields` `action: "write"` & `graph_note`):**
    - Sends a correction/addition note (`Correction from the person, this replaces what the story says: ...`) to the Graph Note Inbox (`inbox_N`), auto-starting the inbox loop (`ctx.graphNote.start`) if not running.
    - Returns `{ accepted: true, note_id: "inbox_N" }`.
    - `fill_fields` (`action: "receipt"`, `note_id: "inbox_N"`) re-reads the node from StoryAtom (`readNode`) and confirms `landed` vs. `not_landed` ONLY when the new trait words actually appear on the node (`landed()`).
    - **No Unbacked Save Claims:** The chat agent must NEVER claim a trait is `"Saved"` or `"Added to the story"` unless a write tool ran and succeeded in that turn (`graph_skill_execution` check in `harness.mjs score`).

### Pillar 3 — Caching & Recaching Techniques (`projectStoryCache` & `invalidateStoryCache`)
- **What must happen:**
  - Reading the full StoryAtom graph on every sub-call is expensive, so `server.mjs` caches `getProjectStoryContext(person, project)` (`12s` TTL during active builds, `45s` TTL when settled).
  - **Mandatory Immediate Recache on Mutation:** Whenever ANY write or build event occurs (`startPregraph`, `stage1_done`, `preGraph.then`, `graphNoteInbox`, `store.putSource`, or any landed write tool in `chat.mjs`: `fill_fields(write)`, `graph_note`, `add_source`, `build_graph`, `workspace`, `states`), `invalidateStoryCache(project)` MUST fire so the very next read or sketch prompt reflects the new story truth (e.g., after Mut B recasts `Mei` from a 16-year-old observer to an older silver-haired swordswoman, the next `inspect` and sketch immediately reflect `silver-haired swordswoman`).
- **How to test:**
  - Check `recacheCount` in `harness.mjs inspect <project_id>` before and after a `fill_fields(write)` or `graph_note` turn. Verify `recacheCount` increments and `Sampled Node Fields` / `World/Era/Setting Context` reflect the mutation without restarting the server.

### Pillar 4 — Full Skill Execution Across the Production Board Arc (`M1` → `M5` + `Mut A` / `Mut B`)
Execute and verify the complete sequence below in order:

| Stage / Mark | What You Do in the Browser (`http://localhost:5911`) | Required Tool & Backend Proof (`harness.mjs inspect` & `score`) | Required Visual & UI Proof (Browser + Image File Inspection) |
|---|---|---|---|
| **M0: Setup & Intake (`G1` / `S0–S2`)** | Run `harness.mjs status`, build/open *The Orchid's Gambit* (`harness.mjs setup`), and open `/#/studio/<project_id>`. | `story_knowledge_and_cache: PASS`; `L1–L5` populated (`Mei`, `Lin`, `Lu Xian Pavilion`, `Flower Shop`, `Canal`); `worldSummary` names Ming Dynasty / pavilion / canal. | Right-hand Graph view shows nodes; opening message states real story facts and asks 1 guiding question. |
| **M1: Explorative Concept Sketches (`G3` / `S3, S4, S8`)** | Ask: *"Tell me about Mei, then show me what you think she should look like in this story's era."* Then reply to iterate: *"Keep the portrait framing, add a red silk ribbon in her long black hair and warm lantern light."* Also ask: *"Show me the Lu Xian Pavilion."* | `fill_fields(action: "explore")` runs (< 30s); `OpenAI Prompt` in `inspect` includes Ming Dynasty / pavilion setting; `fill_fields(action: "write")` saves confirmed traits (`inbox_N`). | All 3 `<ExploreCard>` tiles render (`1024x1024`, `HTTP 200 image/png`, `/presented` `200 OK`). **Visual inspection of PNGs confirms period-appropriate attire/setting (NO modern jeans!).** |
| **M2: Workspace & Style Reference (`G4` / `S9` + `L6`)** | Say: *"Let's make a 60-second trailer in 9:16 with a painted Ming Dynasty ink-and-lantern cinema look."* | `workspace` tool creates/updates trailer workspace (`9:16`, 60s = **8 time points** at 7.5s/beat); `fill_fields(write)` updates `L6` `media_style`. | Approval card (if paid style ref requested) or confirmed workspace state; `recacheCount` increments. |
| **M3: Cover Image Skill (`cover`)** | Ask to set up and generate the project cover image for `Mei` at the `Lu Xian Pavilion`. | `cover` skill / `generate_image` (`role: "cover"`) creates pending request; waits for Approve button click. | Cover approval card appears in chat; after clicking Approve, cover renders in UI. |
| **M4: Cast & Location Reference Drill-Down (`S5, S6, S7`)** | Attach a reference image (`S5`) and lock minimum viable visual fields for `Mei`, `Lin`, and `Lu Xian Pavilion` (`appearance`, `age`, `wardrobe`, `lighting`, `interior_exterior`). | Attachment gets valid `media_id` (zero `upload_reserve_failed`); `fill_fields(check)` reports `missing: []` for target cast/location. | Reference image chip & card render cleanly; chat never re-asks settled fields. |
| **M5: Storyboard Frame Deck (`wave` / `frames`)** | Ask: *"Let's build the storyboard frames for the opening scene at the Lu Xian Pavilion."* | `wave` (`request_approval` for storyboard frames) binds approval card; never uses banned word `board`. | Storyboard wave card renders in chat; right-hand panel shows frame slots. |
| **Mut A: Additive Story Mutation (`graph_note` / `add_source`)** | Say: *"Add a new beat to the story: Mei's twin sister Lian arrives by boat on the canal holding a jade flute."* | `graph_note` or `add_source` queues mutation (`inbox_N`), `invalidateStoryCache` fires, and `Lian` / `jade flute` appear in graph. | Chat confirms addition cleanly and asks 1 follow-up question about `Lian`. |
| **Mut B: Recast / Revision Mutation (`fill_fields` `write` + `receipt`)** | Say: *"Change Mei's character: she is now in her late twenties, a silver-haired swordswoman in a dark indigo cloak. Show me a new sketch of her."* | `fill_fields(write)` replaces old age/wardrobe -> `invalidateStoryCache` -> new `fill_fields(explore)` prompt includes `late twenties`, `silver-haired swordswoman`, `dark indigo cloak`. | New `<ExploreCard>` PNG visually shows the silver-haired swordswoman in an indigo cloak (no stale teen description). |

---

## 3. SYSTEMATIC SELF-HEALING LOOP (WHEN ANY CHECK FAILS)

Whenever any turn fails a check in `harness.mjs inspect`, `harness.mjs score`, or your Visual Media Inspection:
1. **Halt Forward Progression:** Do not move to the next milestone while a failure is open.
2. **Pinpoint the Layer:**
   - *Missing story/era context in chat or explore prompts?* -> Inspect `getProjectStoryContext` in `studio/server.mjs`, `ask()` in `studio/chat.mjs`, and `resolveExploreWorldContext` / `extractStoryWorldSummary` in `studio/chat-tools/fill-fields.mjs`.
   - *Save claim without a tool call, or repeated question, or leaked jargon?* -> Inspect `RULES`, `SYSTEM()`, and `guardReply()` in `studio/chat.mjs` + `studio/chat-dispatch.mjs`.
   - *Broken image tile or `/presented` alert?* -> Inspect `studio/explore-images.mjs`, `studio/server.mjs` (`/studio-api/explore/:id`), and `src/studio/ExploreCard.tsx`.
3. **Patch & Test:**
   - Make the smallest generalizable code/prompt fix (never hardcode `"Mei"` or `"Ming Dynasty"` as fixed constants—extract from the project's source text and graph nodes so it works for *any* story).
   - Add or update a unit test in `studio/*.test.mjs` or `studio/chat-tools/*.test.mjs`.
   - Run:
     ```bash
     node --test studio/socratic-workspace-chat.test.mjs studio/explore-images.test.mjs studio/chat-tools/fill-fields.test.mjs studio/chat.test.mjs studio/board-exposure.test.mjs studio/tools.test.mjs
     npm run build
     ```
4. **Hot-Restart & Re-Prove Live:**
   - Run `node --env-file=.env handoff/scripts/harness.mjs restart`.
   - Re-run the exact turn in the browser at `http://localhost:5911/#/studio/<project_id>`, re-run `harness.mjs inspect <project_id> 4` and `harness.mjs score <project_id>`, and visually inspect the new screenshot and PNG file until 100% green (`>= 88/100` on the L1–L6 Rubric and `0 FAIL` on `harness.mjs score`).
5. **Log & Commit:**
   - Record every turn's inspection receipt, screenshot path, and `ex_*` prompt verification in `handoff/runs/RUN-LOG.md`.
   - Stage only source, test, and documentation files (`git add <files>`, never `.env` or `.data-loop`), commit, and push to your branch.
````
