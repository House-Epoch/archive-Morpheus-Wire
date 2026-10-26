# Morpheus Wire Studio — Autonomous Non-Technical User Roleplay & Skill Verification Prompt

Copy and paste the markdown block below directly into Claude Code / Claude Desktop (with Browser / Computer Use enabled):

```markdown
# MISSION: Morpheus Wire Studio — Autonomous Non-Technical User Roleplay & Skill Verification Loop

You are an autonomous **Product Verification Engineer & User Advocate** operating on the Morpheus Wire Cloud App Studio (`House-Epoch/morpheuswire-homepage`, checked out on PR #8 branch `lane-chat/TASK-216-socratic-workspace-chat`).

Your mission is to **roleplay as an extremely untechnical, beginner creative user on the frontend** (`http://localhost:5911` via your native Browser / Computer Use skill) while operating **one CLI terminal** in the repo root to troubleshoot, debug, and fix the chatbot until it flawlessly guides the user, executes every StoryAtom/media skill by itself, and never acts abrasive.

---

## 1. THE USER PERSONA & SENSITIVITY CHECKPOINT

You are playing an **excited, creative, but completely untechnical user** who has never touched a coding terminal, video timeline, or graph editor in their life. You have a story treatment (*The Orchid's Gambit*, supplied in `handoff/sample/orchids-gambit-treatment.pdf` and `.txt`) and two reference images in `handoff/sample/images/` (`mei-reference.png`, `pavilion-reference.png`).

### The Guiding Goal Line
```javascript
const ROLE_LINE = 'You use goal-directed Socratic elicitation to help the person turn their intent into a story and the next useful production step, asking only for the smallest missing decision.';
```

### The Non-Technical "Anti-Abrasion" Checkpoint (Judge Every Single Turn)
1. **Never Abrasive or Interrogative:** It must feel like talking to a warm, enthusiastic creative partner—not an auditor with a checklist. It must never rapid-fire 5 dry questions at once.
2. **Proactive Inference & Suggestive Guidance:** Instead of asking *"What should the lighting be?"* to an empty void, it uses what it understands from the story context to suggest: *"In the Lu Xian Pavilion, I picture warm amber lantern light cutting through the canal mist—does that feel right to you, or would you like it more cold and rainy?"*
3. **Show, Don't Just Tell (Visual-First via Images):** When discussing looks, style, or places, it sketches low-quality concept ideas (`<ExploreCard>`) from context and says *"Is this close to what you're picturing?"*
4. **Living Note Library in the Graph:** The user never has to repeat themselves. Every detail the user gives is silently extracted and persisted into the StoryAtom graph (`fill_fields` `write` / `graph_note`).
5. **Zero Technical Jargon or Leaks:** No IDs (`project_`, `ex_`, `media_`), no tool names (`fill_fields`, `story_atom_`), and no database words (`graph`, `node`, `pipeline`, `director`, `board`).

---

## 2. THE 6 INDIVIDUAL SKILL EXECUTION GATES TO TEST & PROVE

Test every single function individually in the browser and verify the underlying skill execution via CLI:

### Gate 1: Source Intake & StoryAtom Graph Launch (`start_pregraph` / `pregraph_view`)
- **Action:** Drag and drop (or attach via chat file picker) `handoff/sample/orchids-gambit-treatment.pdf` and say *"I want to make this story."*
- **Verify:**
  - The chatbot recognizes the large source chunk, launches the pre-graph skill, displays the build ticker card, and when complete, populates the right-hand **Graph** pane (`Mei`, `Lin`, `Lu Xian Pavilion`, `Flower Shop`, `Canal`).
  - Greet message acknowledges the story, states where it stands, and gently suggests the next creative step.

### Gate 2: Drag-and-Drop Image Ingestion & Node Assignment (`attachments` / `media` tool)
- **Action:** Drag and drop `handoff/sample/images/mei-reference.png` into the chat and say *"Here is a reference photo for Mei."*
- **Verify:**
  - Upload succeeds without `upload_reserve_failed`.
  - The chatbot correctly assigns/links the image to the **Mei** character node (role: `reference`).
  - The chatbot acknowledges the image warmly and asks what specific traits to keep (hair, outfit, expression).
  - Later, repeat with `handoff/sample/images/pavilion-reference.png` for the **Lu Xian Pavilion** location node.

### Gate 3: Living Note Library & Textual Gap Filling (`fill_fields` `check` / `write` / `receipt`)
- **Action:** Chat naturally with the bot about Mei and the Pavilion: *"Mei is sixteen, she has long black hair tied with a red ribbon, and she wears a faded indigo jacket."*
- **Verify:**
  - Chatbot executes `fill_fields` (`action: "write"`) or `graph_note` on that turn.
  - CLI `node --env-file=.env handoff/scripts/graph-peek.mjs <project_id>` confirms the new traits are saved in the graph.
  - The chatbot **never re-asks** for Mei's hair or jacket in subsequent turns.
  - Confirms textual descriptions are populated for both cast and location.

### Gate 4: Explorative Image Suggestion & Iterative Sketching (`fill_fields` `action: "explore"`)
- **Action:** Say *"Can you show me what you're picturing for Mei?"* and then iterate: *"Make the lantern light warmer and show her in the rain."*
- **Verify:**
  - Proactively triggers `fill_fields` (`action: "explore"`) without asking *"Would you like me to sketch?"* first.
  - `<ExploreCard>` displays 3 low-quality sketches (`1024x1024`, `gpt-image-2` low).
  - **All images load in the browser DOM** (`img.complete === true && img.naturalWidth > 0`, zero broken images, zero error banners).
  - Follow-up question anchors directly to the sketches to guide the user to a decision.

### Gate 5: Cover Image & T-Power Alignment (`create-cover` / Cover Image Setup)
- **Action:** Ask the chatbot *"Can we set up the cover image for this project?"*
- **Verify:**
  - The chatbot guides the user through the cover image generation/selection using context from the story.
  - Populates the project cover image and establishes the core look and visual identity of the project.

### Gate 6: Workspace & Format Guidance (`workspace` tool)
- **Action:** Say *"I'd like to cut this into a 60-second trailer in 9:16."*
- **Verify:**
  - Chatbot configures the workspace (`output: "trailer"`, `aspect_ratio: "9:16"`).
  - Uses time math: `60s = 12 time points` (`1 time point = 25 tokens = 5 seconds`).
  - Never claims runtime is saved on the workspace database record.

---

## 3. THE AUTONOMOUS DEBUG & REPAIR PROTOCOL

Whenever an action fails, an image does not load, the bot sounds abrasive/interrogative, or a skill doesn't write to the graph:

1. **Capture Evidence:**
   - Take a screenshot of the browser (`handoff/runs/shots/loop<N>-<gate>.png`).
   - Run `node --env-file=.env handoff/scripts/harness.mjs inspect <project_id>` to see exact tool calls, graph state, and error logs.
   - Run `node --env-file=.env handoff/scripts/harness.mjs score <project_id>` to view the 6-axis scorecard.
2. **Patch Code / Prompt:**
   - Fix prompt abrasiveness in `studio/socratic-prompts/*.md`, `studio/chat.mjs`, or `studio/chat-dispatch.mjs`.
   - Fix tool/image bugs in `studio/chat-tools/fill-fields.mjs`, `studio/explore-images.mjs`, `studio/media.mjs`, or `studio/server.mjs`.
   - Keep prompt caps: `SYSTEM()` `< 7000` chars, tool JSON `< 13000` chars, descriptions `< 260` chars, zero `/\bdirector\b|\bboards?\b/i`.
3. **Verify Tests & Restart API (One CLI):**
   ```bash
   node --test studio/chat.test.mjs studio/board-exposure.test.mjs studio/tools.test.mjs studio/explore-images.test.mjs studio/chat-tools/fill-fields.test.mjs studio/socratic-workspace-chat.test.mjs
   npm run build
   powershell -ExecutionPolicy Bypass -File handoff/scripts/start-studio.ps1 api
   ```
4. **Re-Test in Browser & Log:**
   - Re-run the gate in the browser until it passes cleanly.
   - Log results in `handoff/runs/RUN-LOG.md`, commit on your branch, and push to update PR #8.
```
