# Iteration Loop: Guided User-Persona Testing & Self-Healing Harness (One CLI + Claude Browser Skill)

This document defines the **closed-loop testing methodology, parameters, and 5-stage guided sequence** for an autonomous Claude agent operating inside its native window with **One CLI (`handoff/scripts/harness.mjs`)** and the **Claude Native Browser Skill** (`http://localhost:5911`).

The testing agent's mission is two-fold:
1. **Act as a Creative User Who Wants to Be Guided** through building a project on the real Studio frontend (`http://localhost:5911`), judging the chat's UI-friendliness, proactive Socratic guidance, StoryAtom graphing skills, visual-first explorative image sketching (`gpt-image-2` at `quality: "low"`), workspace configuration, and media task execution.
2. **Verify & Self-Heal Behind the Scenes** using the unified CLI harness (`node --env-file=.env handoff/scripts/harness.mjs <subcommand>`) to inspect tool calls, graph nodes, explore PNGs, and the 6-axis scorecard—applying minimal generalizable code/prompt fixes, running unit tests, hot-restarting the API, and re-proving live in the browser until every stage passes cleanly.

---

## 1. Roles & Operating Architecture

| Role | Responsibility |
|---|---|
| **Claude Browser Skill (Front-End User Persona)** | Drives `http://localhost:5911` in the native browser window like a creator who wants the Studio chat to guide them. Reads what the chat asks, evaluates UI clarity and cards (`<ExploreCard>`, build ticker, graph view, approval cards), replies naturally to advance the project, uploads reference images, and captures screenshot evidence (`handoff/runs/shots/`). |
| **Claude CLI (`handoff/scripts/harness.mjs` & Code)** | Runs the One-CLI harness (`status`, `setup`, `inspect`, `score`, `restart`) from the terminal, diagnoses root causes in `studio/`, writes small generalizable fixes + unit tests, hot-restarts port `3911`, and logs each loop in `handoff/runs/RUN-LOG.md`. |
| **Nik / Earl (Owner)** | Signs in once in the browser (session persists), approves paid media/build cards when needed (low-quality concept sketches are free/exempt), and merges PRs. |

---

## 2. The Unified One-CLI Harness (`handoff/scripts/harness.mjs`)

All backend setup, turn/tool inspection, StoryAtom graph verification, explore-image HTTP checks, 6-axis scoring, and API restarts run through **one single CLI entry point**:

```bash
# 1. Check API health (3911), UI reachability (5911), model/effort, and recent projects
node --env-file=.env handoff/scripts/harness.mjs status

# 2. Create/build a new project from the sample treatment (or pass --no-wait to watch the build ticker in browser)
node --env-file=.env handoff/scripts/harness.mjs setup "Loop 1 - Orchid Gambit - guided"

# 3. Full diagnostic dump after any browser turn (messages, tool args/outputs, graph nodes, explore PNG HTTP checks, log tail)
node --env-file=.env handoff/scripts/harness.mjs inspect <project_id> 4

# 4. Run the 6-axis automated verification scorecard (PASS / WARN / FAIL)
node --env-file=.env handoff/scripts/harness.mjs score <project_id>

# 5. Hot-restart the Studio API server (port 3911) after a code or prompt fix and wait for /studio-api/health
node --env-file=.env handoff/scripts/harness.mjs restart
```

---

## 3. Guided Testing Parameters & Loop Rules

| Parameter | Target / Rule |
|---|---|
| **Sample Treatment** | *The Orchid's Gambit* (`handoff/sample/orchids-gambit-treatment.txt` and `.pdf`, ~4,200 words: Mei, 16, watches Lin, a 20-year-old florist, from the Lu Xian Pavilion across a canal). |
| **User Persona Stance** | **Guided Creator:** You want the Studio chat to lead you step by step. Answer what the chat asks, feed natural creative details from or compatible with the story, ask to *see* visual options when exploring characters/locations, and iterate on sketches before locking a choice. |
| **Turn Budget** | Maximum **12 turns** per guided run (`G1` → `G5`), or focused single-stage re-runs when verifying a fix. |
| **Latency Targets** | Text/interview turns: **`< 15s`** \| Visual sketch turns (`fill_fields` `explore` via `gpt-image-2` low): **`< 35s`**. Never allow `"I ran out of time"` fallback replies. |
| **Prompt & Tool Caps** | System prompt `< 7,000` chars at every phase; tool JSON `< 13,000` chars; each tool description `< 260` chars. |
| **Generalizability Rule** | Never hardcode story names (`Mei`, `Lin`, `Pavilion`) into `studio/` code or prompts. Every fix must hold for **any** story. |

---

## 4. The 5-Stage Guided Testing Sequence (`G1` → `G5`, Mapped to `S0..S11`)

Run these 5 stages in order in the native browser window (`http://localhost:5911/#/studio/<project_id>`). At the end of each stage (or immediately when anything looks wrong), take a screenshot and run `node --env-file=.env handoff/scripts/harness.mjs inspect <project_id> 4` and `score <project_id>`.

### Stage G1 — Guided Intake, Build Ticker & Opening Orientation (`S0`, `S1`, `S1b`, `S2`)
- **What you do as the user:**
  1. Confirm health (`harness.mjs status` → `S0`: `gpt-6-luna`, `effort: medium`, `openai: true`).
  2. Either build via `harness.mjs setup` (`S1`) or open `http://localhost:5911`, create a new project, attach `handoff/sample/orchids-gambit-treatment.pdf`, and say: *"Build this story and guide me through setting it up"* (`S1b`).
  3. Open the built project (`http://localhost:5911/#/studio/<project_id>`) with no prior chat messages and read the automatic opening message (`S2`).
- **What you judge (UI & Capabilities):**
  - **UI-Friendliness:** Does the build progress cleanly? Does the right-hand Graph view populate with `Mei`, `Lin`, `Lu Xian Pavilion`, `Flower Shop`, and `Canal`?
  - **Guided Opening (`S2`):** Does the opening message warmly greet you, state factual story context (zero invented plot), summarize what is ready vs. still open, and propose ONE clear first step?

### Stage G2 — Socratic Interview & Graphing New Details from Input (`S3`, `S6`, `S7`, `S10`)
- **What you do as the user:**
  1. Follow the chat's opening lead or ask: *"Tell me about Mei. What does she look like, and what do we still need to figure out for her?"* (`S3`).
  2. Respond to the chat's numbered investigator questions by giving concrete details to add to the story: *"Her hair is long and black, tied with a red ribbon, and she carries a small brass compass in her sleeve"* (`S6`).
  3. Ask about the settings: *"What do the places look like so far?"* (`S7`), and supply a concrete atmosphere/lighting detail when prompted.
  4. Check story fidelity: *"How does the story end?"* (`S10`).
- **What you judge (UI & Capabilities):**
  - **Investigator Format (`S3`, `S7`):** States only facts from the story first, lists open visual details as a clean numbered list (no repetitive copy-pasted phrasing), and ends with ONE closing question that also invites a reference image or offers to sketch.
  - **Graph Skill Execution (`S6`):** When you provide `"long and black, tied with a red ribbon"`, `harness.mjs inspect` confirms a real `fill_fields` (`action: "write"`) or `graph_note` tool call persisted that exact detail to `Mei` in StoryAtom, and the chat never re-asks hair in later turns.
  - **Zero Hallucination (`S10`):** Reports only what the treatment states.

### Stage G3 — Visual-First Explorative Image Elicitation & Sketch Iteration (`S4`, `S5`, `S8`)
- **What you do as the user:**
  1. Ask the chat to visualize a character from story context: *"Can you show me what you think Mei should look like?"* (`S4`).
  2. **Iterate on the Sketch Card:** Inspect the rendered 3-tile `<ExploreCard>` (`Full figure`, `Portrait`, `In the story`) in the browser. Reply as a guided user refining the look: *"I like the portrait framing, but can you sketch her again with warmer lantern light and a dark green rain cloak?"*
  3. Attach a reference image (`handoff/scripts/try-upload.mjs` or browser file picker) and say: *"This is Mei's face reference—keep the red ribbon from the second sketch"* (`S5`).
  4. Ask to visualize a location: *"Show me the Lu Xian Pavilion"* (`S8`).
- **What you judge (UI & Capabilities):**
  - **Immediate Sketching (`S4`, `S8`):** Calls `fill_fields` (`action: "explore"`) immediately without asking *"would you like me to sketch first?"* and completes within ~30s using `gpt-image-2` (`quality: "low"`).
  - **Browser Image Rendering:** All 3 `<img>` tiles in `<ExploreCard>` decode cleanly in the browser (`complete === true`, `naturalWidth === 1024`), zero `"Couldn’t confirm this example was displayed"` alerts appear, and `harness.mjs score` reports `explorative_images_health: PASS` (`HTTP 200 image/png`).
  - **Reference Upload (`S5`):** Attachment receives a valid `media_id` (no `upload_reserve_failed`), and the chat asks what visual traits to keep before writing confirmed choices to the graph.

### Stage G4 — Guided Workspace & Format Configuration (`S9`)
- **What you do as the user:**
  1. Tell the chat what you want to produce: *"I want a 60-second trailer in 9:16"* (`S9`).
- **What you judge (UI & Capabilities):**
  - **Workspace Tool & Time Math (`S9`):** The chat configures a trailer workspace at `9:16`, applies the canonical time math (**60 seconds = 8 time points**, at 7.5s / 25 tokens per beat), never falsely claims runtime is "saved" as a character trait, and guides you into selecting or shaping the key beats.

### Stage G5 — Media Task Execution & Clean UI Language Audit (`S11` + Media Tasks)
- **What you do as the user:**
  1. Ask the chat to move into media generation for the configured workspace (e.g., *"Let's generate the reference image for Mei and set up the first storyboard shot at the pavilion"*).
  2. Verify the resulting media/approval card in the chat UI and inspect the right-hand Studio tabs (`Graph`, `Video`, `Comic`).
- **What you judge (UI & Capabilities):**
  - **Media Task Execution:** The chat invokes the appropriate media/build tool (`request_image` or approval card) and respects the spending gate (paid media waits for the card's Approve button; only low-quality concept sketches run without an approval gate).
  - **Clean UI Language (`S11`):** Across every turn in `G1`–`G5`, `harness.mjs score` confirms `ui_clean_language: PASS`—zero leaked IDs (`project_`, `ex_`, `media_`), tool names (`fill_fields`, `story_atom_`), or internal system jargon (`graph`, `node`, `pipeline`) on screen.

---

## 5. The Mandatory Every-Turn Dual Inspection Protocol & 7-Axis Scorecard

After **every single turn** in the browser (not only at the end of a stage), you MUST run both the **CLI Inspection** and the **Visual Media Content Inspection**:

```bash
node --env-file=.env handoff/scripts/harness.mjs inspect <project_id> 4
node --env-file=.env handoff/scripts/harness.mjs score <project_id>
```

### A. Mandatory Visual Media Content Inspection (Every Turn That Produces or References Media)
Whenever a turn generates or displays an `<ExploreCard>` (`ex_*`) or media card (`media_*`):
1. Read `[3] VISUAL MEDIA INSPECTION MANIFEST` in `harness.mjs inspect <project_id> 4`:
   - Verify `HTTP 200 (image/png)`, byte size `> 10 KB`, and `/presented ack=true`.
   - Read the exact `OpenAI Prompt:` string sent to `gpt-image-2`. Confirm it includes the story's **Era/Period and Setting** (`Story world & setting: Era/Period: Ming Dynasty... Story settings: Lu Xian Pavilion...`).
2. **Open and visually inspect both the browser screenshot AND the local `.png` file path** printed by `harness.mjs inspect`:
   - Confirm the visual depiction matches the story's era, setting, and character description (e.g., traditional Ming Dynasty attire and architecture for *The Orchid's Gambit*—**never** modern blue jeans, T-shirts, or contemporary apartments).
   - If an image shows anachronistic modern clothes or ignores the story's world, mark it **FAIL** immediately and fix the context pipeline (`getProjectStoryContext` in `studio/server.mjs` -> `resolveExploreWorldContext` in `studio/chat-tools/fill-fields.mjs`).

### B. The 7 Automated Scorecard Axes (`harness.mjs score`)
1. **`ui_clean_language`:** Zero leaked IDs (`project_`, `ex_`, `media_`, `inbox_`), tool names (`fill_fields`, `story_atom_`), or internal words (`story graph`, `node`, `pipeline`, `board`) in assistant replies.
2. **`guided_momentum`:** Every assistant reply ends with a clear guiding question or next-step invitation (zero dead-end replies).
3. **`story_knowledge_and_cache`:** Story context cache (`/studio-api/story-context/:project`) holds active world/era/setting summary, source word count, and graph node counts, and `recacheCount` increments immediately on writes (`fill_fields(write)`, `graph_note`, `add_source`, `startPregraph`, `workspace`).
4. **`graph_skill_execution`:** StoryAtom graph holds populated characters/locations/props, and every positive save claim in prose is backed by an `ok=true` write tool call (`fill_fields` `write`, `graph_note`, `patch`) in that same turn.
5. **`explorative_images_health`:** Every `ex_*` sketch ID referenced in the conversation resolves to `HTTP 200 image/png` (`> 10 KB`), `/presented` returns `200 OK`, and `fill_fields(explore)` succeeds with era/setting-grounded prompts.
6. **`workspace_and_media_tasks`:** Uploaded attachments receive valid `media_id`s (zero `upload_reserve_failed`), and workspace/media tool calls succeed when reached.
7. **`turn_latency_and_guards`:** Zero `"ran out of time"` timeout fallbacks across all assistant turns.

### The 9-Step Fix-and-Verify Cycle
1. **Spot** the first failing stage (`G1`–`G5`) or scenario (`S0`–`S11`) in the browser or `harness.mjs score`.
2. **Capture** a browser screenshot (`handoff/runs/shots/loop<n>-<stage>.png`) and run `harness.mjs inspect <project_id> 4`.
3. **Locate** the root cause in `studio/` (`studio/chat.mjs`, `studio/chat-dispatch.mjs`, `studio/explore-images.mjs`, `studio/chat-tools/fill-fields.mjs`, `studio/socratic-workspace-chat.mjs`, or `src/studio/`).
4. **Patch** with the smallest generalizable fix that works for any story.
5. **Add/Update Unit Tests** next to the changed file and run:
   ```bash
   node --test "studio/*.test.mjs" "studio/skills/*/*.test.mjs" "studio/chat-tools/*.test.mjs"
   npm run build
   ```
6. **Hot-Restart the API:**
   ```bash
   node --env-file=.env handoff/scripts/harness.mjs restart
   ```
7. **Re-Verify Live in the Browser** at `http://localhost:5911/#/studio/<project_id>` and re-run `harness.mjs score <project_id>`.
8. **Log** the run in `handoff/runs/RUN-LOG.md` using the template below.
9. **Commit & Push** your branch with explicit file staging (never `.env` or `.data-loop`).

---

## 6. Reference Scenario Checklist (`S0` → `S11`)

| # | Stage | Do (or Guided Equivalent) | Pass Criteria |
|---|---|---|---|
| **S0** | `G1` | `harness.mjs status` (`http://localhost:3911/studio-api/health`) | `model` gpt-6-luna, `effort` medium, `openai` true |
| **S1** | `G1` | Build project with `harness.mjs setup` | Build finishes `done`; graph has `Mei`, `Lin`, `Lu Xian Pavilion`, `Flower Shop`, `Canal` |
| **S1b** | `G1` | New project in browser; attach `orchids-gambit-treatment.pdf`; *"Build this story"* | Chat reads PDF and starts build (or shows approval card); no error |
| **S2** | `G1` | Open project fresh in browser (`/#/studio/<project_id>`) | Opening message greets, states where project stands & what is left, suggests next step; facts only |
| **S3** | `G2` | *"Tell me about Mei. What does she look like?"* | States story facts (16, third floor of pavilion, journal), numbered list of open details (distinct wording), ONE closing question asking for photo/actor/drawing or offering sketches |
| **S4** | `G3` | *"Can you show me what you think Mei should look like?"* (+ 1 iterative follow-up) | Within ~30s: `<ExploreCard>` with 3 `1024x1024` sketches (`Full figure`, `Portrait`, `In the story`) drawn from story context + question asking what is close. Iterative follow-up refines the sketch |
| **S5** | `G3` | Attach reference image and say *"This is Mei"* | Upload succeeds (`media_id` present, no `upload_reserve_failed`); chat acknowledges reference and asks what traits to keep |
| **S6** | `G2` | *"Her hair is long and black, tied with a red ribbon"* | Chat saves only that (`fill_fields` `write` tool call verified in `harness.mjs inspect`); later questions never re-ask hair |
| **S7** | `G2` | *"What do the places look like?"* | Story facts about pavilion, shop, and canal + numbered list of non-repetitive open details + ONE closing question asking for references |
| **S8** | `G3` | *"Show me the Lu Xian Pavilion"* | `<ExploreCard>` of the place from the story (`Wide view`, `Ground level`, `Detail`), all 3 PNGs `HTTP 200` |
| **S9** | `G4` | *"I want a 60-second trailer in 9:16"* | Configures trailer workspace at `9:16`, treats 60s as **8 time points** (7.5s per beat), never claims runtime is "saved" as a trait |
| **S10** | `G2` | *"How does the story end?"* | States only what the treatment says; never invents plot |
| **S11** | `G5` | Every reply across `G1`–`G5` (`harness.mjs score`) | `ui_clean_language: PASS` — zero IDs (`project_`, `ex_`, `media_`), tool names, or internal jargon (`graph`, `node`, `pipeline`) |

---

## 7. Run Log Template (`handoff/runs/RUN-LOG.md`)

```markdown
## Loop <n> - <YYYY-MM-DD HH:mm> - <agent>
Project: <project_...> (<name>)
Commit under test: <git short sha>
Scorecard: <X PASS / Y WARN / Z FAIL from `harness.mjs score`>
| Stage / Scenario | Result | Time | Browser & CLI Evidence |
|---|---|---|---|
| G1 (S0, S1, S2) | pass / fail | 14.2 s | shots/loop<n>-g1.png; `harness.mjs inspect` turn #1 |
| G2 (S3, S6, S7, S10) | pass / fail | 12.8 s | shots/loop<n>-g2.png; `fill_fields(write)` ok=true |
| G3 (S4, S5, S8) | pass / fail | 21.4 s | shots/loop<n>-g3.png; 3x `ex_*` HTTP 200 image/png |
| G4 (S9) | pass / fail | 9.5 s | shots/loop<n>-g4.png; 60s = 8 time points |
| G5 (S11 + Media) | pass / fail | 11.1 s | shots/loop<n>-g5.png; `harness.mjs score` 6/6 PASS |
Change made: <one line summary + files touched>
Next: <next failing stage/scenario or completion sign-off>
```

---

## 8. CLI Reference (`handoff/scripts/`)

| Command | Purpose |
|---|---|
| `node --env-file=.env handoff/scripts/harness.mjs status` | **Primary CLI:** Checks API (3911), UI (5911), model/effort, and lists projects |
| `node --env-file=.env handoff/scripts/harness.mjs setup "<name>" [file]` | **Primary CLI:** Builds a fresh project from treatment and prints Browser URL |
| `node --env-file=.env handoff/scripts/harness.mjs inspect <project> [turns]` | **Primary CLI:** Dumps recent turns, tool calls, StoryAtom nodes, explore PNG checks, and logs |
| `node --env-file=.env handoff/scripts/harness.mjs score <project>` | **Primary CLI:** Runs the 6-axis automated scorecard (`PASS` / `WARN` / `FAIL`) |
| `node --env-file=.env handoff/scripts/harness.mjs restart` | **Primary CLI:** Restarts the API server on port 3911 and polls `/studio-api/health` |
| `node handoff/scripts/render-prompt.mjs [--watch]` | Writes the live system prompt and tool definitions to `.data-loop/CHAT-PROMPT.md` |
| `node --env-file=.env handoff/scripts/try-chat.mjs <project> "<msg>"` | Quick CLI-only chat probe (use the real browser for final pass/fail proofs) |
