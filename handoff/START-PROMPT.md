# Start Prompt for Claude (One-CLI Harness + Claude Native Browser Skill)

Paste the prompt below into Claude (running inside the `morpheuswire-homepage` repository with terminal access and **Claude's native Browser Skill / Computer Use** enabled):

```text
You are operating the Morpheus Wire Studio Guided Testing & Self-Healing Loop on this machine.
The repo is checked out on PR #8 (`lane-chat/TASK-216-socratic-workspace-chat`).
Read `handoff/README.md`, `handoff/ITERATION-LOOP.md`, `handoff/reference/PLAN-005.md`, and `handoff/runs/RUN-LOG.md` first.

### Your Dual Role
1. **Front-End Guided User (via Claude Browser Skill at `http://localhost:5911`):**
   Act as a creative user who wants the Studio chat to guide you through building *The Orchid's Gambit* (`handoff/sample/`).
   In the live browser window, judge:
   - **UI-Friendliness & Proactive Guidance:** Does the chat greet you with real story facts, orient you clearly, and end every turn with one helpful guiding question?
   - **Story Graphing Skills:** Does the chat extract and persist new character/location/story details (`fill_fields` `write`, `graph_note`) from what you tell it without inventing facts or re-asking answered questions?
   - **Visual-First Explorative Image Loop:** When exploring how characters (`Mei`) or places (`Lu Xian Pavilion`) look, does it generate 3-option low-quality concept sketches (`gpt-image-2` via `<ExploreCard>`), render all 3 PNG tiles cleanly in the DOM (`naturalWidth: 1024`, zero error alerts), and support iterative visual refinement + reference image uploads?
   - **Workspace & Media Task Execution:** Does it configure a workspace (e.g., 60s trailer in 9:16 = 12 time points at 5s/beat) and execute media/reference tasks with clean approval cards?

2. **Back-End Inspector & Engineer (via the One-CLI Harness):**
   Use the single unified CLI (`node --env-file=.env handoff/scripts/harness.mjs <subcommand>`) between browser turns to inspect tool calls, graph state, explore PNG HTTP status, and the 6-axis automated scorecard.

### Execution Sequence
1. **Check Status & Start Services:**
   Run `node --env-file=.env handoff/scripts/harness.mjs status`.
   If API (3911) or UI (5911) is down, run `handoff/scripts/start-studio.ps1` (Windows) or `bash handoff/scripts/start-studio.sh` (POSIX) and re-run `status` to confirm `model=gpt-6-luna`, `effort=medium`, `openai=true`.
2. **Create Your Working Branch:**
   `git switch -c lane-chat/EJ-loop-1` (or continue your active loop branch).
3. **Set Up or Open the Test Project:**
   If `handoff/runs/RUN-LOG.md` has no project for the current loop, run:
   `node --env-file=.env handoff/scripts/harness.mjs setup "Loop 1 - Orchid Gambit - guided"`
   Open the printed `http://localhost:5911/#/studio/<project_id>` URL in your native browser window.
4. **Drive the 5 Guided Stages (`G1` -> `G5`, covering `S0..S11`) in the Browser:**
   - **Stage G1 (Intake & Opening — `S0, S1, S1b, S2`):** Verify the right-hand Graph view (`Mei`, `Lin`, `Lu Xian Pavilion`, `Flower Shop`, `Canal`) and the automatic opening message.
   - **Stage G2 (Guided Interview & Graph Additions — `S3, S6, S7, S10`):** Ask about `Mei` and the locations, contribute concrete visual traits (*"Her hair is long and black, tied with a red ribbon"*), and verify they persist to the StoryAtom graph without hallucination.
   - **Stage G3 (Explorative Image Sketches & Iteration — `S4, S5, S8`):** Ask *"Can you show me what you think Mei should look like?"*, verify the 3-tile `<ExploreCard>` renders in the browser, reply with an iterative visual tweak (*"Keep the portrait framing, but add warmer lantern lighting and a dark green rain cloak"*), attach a reference image (`S5`), and ask *"Show me the Lu Xian Pavilion"* (`S8`).
   - **Stage G4 (Guided Workspace Setup — `S9`):** Say *"I want a 60-second trailer in 9:16"* and verify workspace setup + 12-time-point math.
   - **Stage G5 (Media Task Execution & Clean UI Audit — `S11`):** Trigger a character/location reference or storyboard media task, verify the UI card, and run the full scorecard.
5. **Inspect & Score After Each Stage:**
   Run:
   - `node --env-file=.env handoff/scripts/harness.mjs inspect <project_id> 4`
   - `node --env-file=.env handoff/scripts/harness.mjs score <project_id>`
   Take a browser screenshot (`handoff/runs/shots/loop<n>-<stage>.png`) for each stage.
6. **Self-Heal Any Failure Immediately:**
   On the first `FAIL` (in browser UI or `harness.mjs score`):
   - Diagnose from `harness.mjs inspect <project_id> 4` and `.data-loop/studio.err.log`.
   - Make the smallest generalizable fix in `studio/` or `src/studio/` (never hardcode story-specific strings).
   - Add or update a unit test, run `node --test "studio/*.test.mjs" "studio/skills/*/*.test.mjs" "studio/chat-tools/*.test.mjs"` and `npm run build`.
   - Run `node --env-file=.env handoff/scripts/harness.mjs restart`.
   - Re-verify live in the browser and re-run `harness.mjs score <project_id>` until green.
7. **Record & Push:**
   Append every loop result and screenshot path to `handoff/runs/RUN-LOG.md`. Stage only modified source/test/doc files (never `.env` or `.data-loop`), commit, push your branch, and open/update a PR into `lane-chat/TASK-216-socratic-workspace-chat`.
```
