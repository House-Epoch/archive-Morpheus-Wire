# Morpheus Wire Studio: Handoff Pack & Guided Browser Testing Harness (Start Here)

This folder carries the context, architecture plan (`reference/PLAN-005.md`), **One-CLI Testing Harness (`scripts/harness.mjs`)**, and **5-Stage Guided Browser Testing Methodology (`ITERATION-LOOP.md`)** so Claude can operate in its native window—driving the live Studio UI at `http://localhost:5911` via the Claude Browser Skill while inspecting, scoring, and self-healing the backend from one unified CLI.

Read this file first, then `ITERATION-LOOP.md`. Paste `START-PROMPT.md` into Claude to launch the guided testing and refinement loop.

## 1. What the product is

Morpheus Wire Studio (the "Cloud Studio") turns a story (script, treatment, song or bare idea) into a film, trailer, comic, music video or social cut.

- **Story Atom** (cloud MCP service, repo `House-Epoch/storyatom-cloud-mcp`) holds the story graph: time points, characters, locations, props, workspaces.
- **Morpheus Wire** (cloud MCP service, repo `House-Epoch/morpheus-cloud-mcp`) holds media: references, uploads, images and video jobs.
- **This repo** (`House-Epoch/morpheuswire-homepage`) is the website plus the Studio:
  - `studio/` is the Studio API server (Node). It runs the chat agent, the tools, the pre-graph build and the local stores.
  - `src/studio/` is the Studio page (React/Vite): chat on the left, graph and media views.

The Studio talks to Story Atom and Morpheus Wire in the cloud over OAuth. Locally you run only the Studio API and the Studio page; the cloud services are the live ones.

Time math used everywhere: **1 time point = one 25-token window of the story = 7.5 seconds**. A 60-second trailer = 8 time points; a 2:30 song = 20 time points.

## 2. What we are working on now

**The Studio chat agent ("Luna").** It runs on OpenAI `gpt-6-luna` (medium effort for the interview, low for the opening message and question prep). Grok is removed from the chat.

Goals, in Nik's words and rulings (2026-10-25):

1. **Investigator, not inventor.** The chat interviews like a careful journalist to fill the story graph. One question carries every sub-question a topic needs (a numbered list of open details, then one closing question that also asks for references). It never makes things up. The only exception is a bare idea, where it writes the story together with the person.
2. **Visual first.** For a character, place or look, it asks for references (photos, actors, drawings). With none, or when asked "show me", it draws quick low-quality sketches (OpenAI `gpt-image-2`, quality low, no daily cap) from what the story says, shows them on a card, and asks what is close. Only what the person confirms is written to the graph.
3. **Opening message.** When a project opens: greet, say where it stands and what is left, suggest the next step, using facts only.
4. **Workspaces from chat (PLAN-005).** One workspace per output and shape (film, trailer, social, comic, music video; 16:9, 9:16 and so on). One workspace = one conversation. A change of output, aspect, scope or media style starts a new workspace conversation; the story graph is shared.
   - The conversation side is built but **switched off** (`STUDIO_CONVERSATIONS_ENABLED` unset) until Nik approves the database migration. Do not turn it on.

Full plan: `reference/PLAN-005.md` (copied from Nik's planning vault; its `[[links]]` point into that vault).

## 3. Where the code is

| What | Path |
|---|---|
| **Unified One-CLI Test Harness** | `handoff/scripts/harness.mjs` (`status`, `setup`, `inspect`, `score`, `restart`) |
| Chat agent: prompt, turn loop, guards, OpenAI caller | `studio/chat.mjs` (`ROLE_LINE`, `PERSONA`, `RULES`, `SYSTEM()`, `OPEN_SYSTEM`, `runTurn`, `openaiCaller`) |
| Investigator question prep | `studio/chat-dispatch.mjs` |
| Sketches (gpt-image-2 low) | `studio/explore-images.mjs`, `studio/chat-tools/fill-fields.mjs` (`fill_fields` action `explore`) |
| Model tools | `studio/tools.mjs`, `studio/chat-tools/*.mjs` |
| Socratic hub and spoke prompts (PLAN-005) | `studio/socratic-prompts/*.md`, `studio/socratic-workspace-chat.mjs` |
| Workspace = conversation runtime (off) | `studio/conversation-runtime.mjs`, `studio/store.mjs`, `supabase/migrations/20261025*` |
| Uploads to Morpheus Wire | `studio/media.mjs` |
| Server wiring, model and effort | `studio/server.mjs` (`CHAT_MODEL`, `CHAT_EFFORT`, `CHAT_DISPATCH_EFFORT`) |
| Studio page | `src/studio/StudioRoom.tsx`, `src/studio/ExploreCard.tsx`, `src/studio/ChatMessage.tsx` |
| Full prompt as the model sees it | `node handoff/scripts/render-prompt.mjs` writes `.data-loop/CHAT-PROMPT.md` (`--watch` to keep it fresh) |

Hard limits the tests enforce: the system prompt stays under 7000 characters at every phase, the tool JSON under 13000, each tool description under 260.

## 4. Branches and pull requests

- `main` = production (morpheuswire.io). It already has PRs #6, #7 and #9.
- **PR #8** (`lane-chat/TASK-216-socratic-workspace-chat`) = the current work, including this pack. Other agents also push to this branch.
- **Do your work on your own branch cut from PR #8** (for example `lane-chat/EJ-<topic>`), push it, and open a PR into `lane-chat/TASK-216-socratic-workspace-chat`. Nik merges.
- Never push to `main`, never force-push, never commit `.env`.
- `storyatom-cloud-mcp` and `morpheus-cloud-mcp`: no open PRs; use `main`. You need a local clone of `storyatom-cloud-mcp` next to this repo for the graph build (`STAGE2_SA_ROOT`).

## 5. Set up and run (One-CLI Workflow)

1. Clone and check out (all three repos side by side in one folder):
   ```bash
   gh repo clone House-Epoch/morpheuswire-homepage
   gh repo clone House-Epoch/storyatom-cloud-mcp
   gh repo clone House-Epoch/morpheus-cloud-mcp
   cd morpheuswire-homepage
   gh pr checkout 8
   npm install
   ```
2. Put the `.env` file from Nik in the `morpheuswire-homepage` folder. It holds the OpenAI, Supabase, Higgsfield and service keys and the dev test account. Never print or commit it.
3. Start the Studio (API on 3911, page on 5911):
   - Windows: `powershell -ExecutionPolicy Bypass -File handoff/scripts/start-studio.ps1`
   - macOS/Linux: `bash handoff/scripts/start-studio.sh`
   - The scripts set `STUDIO_PORT=3911`, `STUDIO_STORE=file`, `FILE_DIR=.data-loop`, `STUDIO_HOMEPAGE_ORIGIN=https://morpheuswire.io` and `STAGE2_SA_ROOT=../storyatom-cloud-mcp`, then start both servers with logs in `.data-loop/`.
4. Verify everything from the **One-CLI Harness**:
   ```bash
   node --env-file=.env handoff/scripts/harness.mjs status
   ```
   Confirm `model=gpt-6-luna`, `effort=medium`, `openai=true`, and UI `http://localhost:5911` `HTTP 200`.
5. Open `http://localhost:5911` in Claude's browser window and sign in with the dev test account from `.env` (`MW_STUDIO_DEV_TEST_EMAIL`).
6. Run unit tests & build:
   ```bash
   node --test "studio/*.test.mjs" "studio/skills/*/*.test.mjs" "studio/chat-tools/*.test.mjs"
   npm run build
   ```
   Expected: all pass except about ten `pregraph-stage1` failures that come from the local test setup.

## 6. The sample project: The Orchid's Gambit

`sample/orchids-gambit-treatment.txt` (and the original `.pdf`) is a ten-page short-story treatment, about 4,200 words. Mei, sixteen, watches Lin, a twenty-year-old florist, from the Lu Xian Pavilion across a canal. Use it as the test story for every loop run:
```bash
node --env-file=.env handoff/scripts/harness.mjs setup "Loop 1 - Orchid Gambit - guided"
```

## 7. Rules that hold everywhere

- Model output is trusted. No program checks or "repairs" what the model extracted. Unknown stays unknown.
- The chat never shows ids, tool names or internal words (graph, node, pipeline) to the person (`harness.mjs score` checks `ui_clean_language`).
- Spending (images, video, builds) needs the Approve button on a card. A chat "yes" is not approval. Sketches are the exception (cheap, no approval).
- Keep conversations off and do not apply the migrations without Nik's OK.
- Proof means a live run: a screenshot of the Studio page plus `harness.mjs inspect` and `harness.mjs score` output, never a mock.
