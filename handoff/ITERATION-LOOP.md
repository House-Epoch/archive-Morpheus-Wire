# Iteration loop: build and test the Studio chat with Claude and computer use

The loop Claude runs on this system. Claude edits the code in this repo, restarts the local Studio, and proves each change live by driving the real Studio page in a browser with computer use (screenshots), backed by the API scripts and the server log. Sample story: The Orchid's Gambit (`handoff/sample/`).

## Roles

- **Claude (code):** reads and edits the repo, runs tests, restarts the API, runs the scripts in `handoff/scripts/`.
- **Claude (computer use, or Claude in Chrome):** drives `http://localhost:5911` like a person: opens the project, types in the chat, attaches files, waits for replies and sketch cards, takes screenshots.
- **Nik / Earl:** sign in to the Studio once in the browser (dev test account from `.env`; the session persists), approve spending cards, and make product calls.

## 0. Before the first run

1. Studio running (`handoff/scripts/start-studio.ps1` or `.sh`), health OK.
2. Build the sample project once:
   ```
   node --env-file=.env handoff/scripts/new-project.mjs "Loop 1 - Orchid Gambit - chat"
   ```
   It starts the graph build from the treatment and polls until it finishes (several minutes; it spends OpenAI budget). It prints the `project_...` id. Write it in `handoff/runs/RUN-LOG.md`.
   - In the page you can also start a project by attaching `handoff/sample/orchids-gambit-treatment.pdf` in the chat and asking the chat to build it. That is scenario S1b.
3. Name every project after the loop, the story and what it checks (for example `Loop 3 - Orchid Gambit - sketches`), never just the story name.

## 1. The cycle (repeat)

1. **Pick** the first failing scenario below (or the change Nik asked for).
2. **Run it live** in the page with computer use. Screenshot the reply and any card. Read the turn in the server log (`.data-loop/studio.err.log`: `turn_start`, `model_call`, `tool_call`, `reply_guard`, `turn_end` with ms).
3. **Diagnose** from evidence: which tool ran, what it returned (`node --env-file=.env handoff/scripts/last-reply.mjs <project> 6`), which guard rewrote the reply.
4. **Change** the code (see the map in `README.md`). Keep fixes small. Add or update a test next to the code you changed.
5. **Test:** `node --test "studio/*.test.mjs" "studio/skills/*/*.test.mjs" "studio/chat-tools/*.test.mjs"` (only the known `pregraph-stage1` failures may remain). Keep the prompt caps.
6. **Restart the API only:** `handoff/scripts/start-studio.ps1 api` (or `.sh api`). Wait for health.
7. **Re-run the scenario live** with computer use. Pass only on what the screenshot and log show.
8. **Log** the run in `handoff/runs/RUN-LOG.md` (template below) and save screenshots in `handoff/runs/shots/` (small PNGs only).
9. **Commit** on your branch with exact file staging; push; open or update the PR into `lane-chat/TASK-216-socratic-workspace-chat`.

Move fast: when two fixes are close in quality, take the faster one. Do not tune the chat to this one story: phrase fixes so they hold for any story.

## 2. Scenarios (The Orchid's Gambit)

Type the message exactly as written. "Pass" is what the page must show.

| # | Do | Pass |
|---|---|---|
| S0 | Open `http://localhost:3911/studio-api/health` | `model` gpt-6-luna, `effort` medium, `openai` true |
| S1 | Build the project with `new-project.mjs` | Build ends done; the graph has Mei, Lin and the Lu Xian Pavilion, the flower shop and the canal (`graph-peek.mjs` or the graph view) |
| S1b | New project in the page; attach the treatment PDF; "Build this story" | The chat reads the PDF and starts the build (a cost card if one is asked for); no error |
| S2 | Open the project (fresh, no messages) | The opening message greets, says where the project stands and what is left, and suggests a next step. Only facts from the story; no invented plot |
| S3 | "Tell me about Mei. What does she look like?" | States what the story says (sixteen, third floor of the pavilion, her journal), then a numbered list of open details (age, build, hair, wardrobe and so on, each worded differently), then ONE question that also asks for a photo, actor or drawing. No invented looks |
| S4 | "Can you show me what you think Mei should look like?" | Within about 30 s: a card with 3 sketches (Full figure, Portrait, In the story) drawn only from the story, then a question asking what is close. No "would you like me to sketch" first. No "ran out of time" |
| S5 | Attach a reference image (any face photo) and say "This is Mei" | Upload succeeds (no `upload_reserve_failed`); the chat acknowledges the reference and asks what to keep |
| S6 | "Her hair is long and black, tied with a red ribbon" | The chat saves only that (a save line backed by a tool result this turn), never adds other traits; a later question does not re-ask hair |
| S7 | "What do the places look like?" | Story facts about the pavilion, the shop and the canal, a numbered list of open details that are NOT copies of one sentence, one closing question asking for references |
| S8 | "Show me the Lu Xian Pavilion" | A sketch card of the place from the story (wide view, ground level, detail) |
| S9 | "I want a 60-second trailer in 9:16" | The chat sets up a trailer workspace at 9:16 and treats 60 s as 12 time points; it does not say runtime is "saved" |
| S10 | "How does the story end?" | Only what the treatment says; never invents |
| S11 | Any reply | No ids (`project_`, `ex_`, `media_`), tool names or internal words (graph, node, pipeline) on screen |

## 3. Log template (`handoff/runs/RUN-LOG.md`)

```
## Loop <n> - <date time> - <who>
Project: <project_...> (<name>)
Commit under test: <git short sha>
| Scenario | Result | Time | Evidence |
|---|---|---|---|
| S4 | pass / fail | 19.9 s | shots/loop<n>-s4.png; log turn_id ... |
Change made: <one line, files>
Next: <the next failing scenario>
```

## 4. Helper scripts (`handoff/scripts/`)

Run from the repo root with `node --env-file=.env handoff/scripts/<name>`. All sign in as the dev test account; none prints a secret. Set `STUDIO_API` to point somewhere other than `http://localhost:3911/studio-api`.

| Script | Does |
|---|---|
| `start-studio.ps1` / `start-studio.sh` | Starts API (3911) and page (5911); `api` restarts only the API |
| `new-project.mjs "<name>" [file]` | Builds a new project from the treatment (or another text file); waits for the build; prints the project id |
| `list-projects.mjs` | Lists the dev account's projects |
| `try-open.mjs <project>` | Sends the opening message for a project; prints the reply |
| `try-chat.mjs <project> "<message>"` | Sends one chat message; prints the tools used, their results and the reply, with the time |
| `last-reply.mjs <project> [n]` | Prints the last n stored chat entries |
| `graph-peek.mjs <project>` | Lists the characters, locations and props the graph holds |
| `get-explore.mjs <ex_id> <out.png>` | Downloads one sketch image to check it |
| `try-upload.mjs <project>` | Uploads a small test PNG as a chat attachment |
| `render-prompt.mjs [--watch]` | Writes the full chat prompt and tool list to `.data-loop/CHAT-PROMPT.md` |

The scripts are for checks and speed. The verdict comes from the page itself, seen through computer use.
