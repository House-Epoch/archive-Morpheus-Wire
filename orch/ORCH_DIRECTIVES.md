# Directives from Nik (authoritative, read before every phase)

1. Must be proven and fully operational on its own, independent of the local app.
2. Built on the new Story Atom (new schema, new saving system) working with Morpheus Wire cloud.
3. Graph navigator: use ONLY the pre-built graph navigator SDK that ships with the Story Atom cloud MCP (design + node physics + display). Embed and display it. Do not build or substitute any other graph view.
4. Layout: left-side chat; the rest is graph view, plus a video editor tab. Similar display structure to the local app, but not identical.
5. Operates through the APIs directly (not the MCP servers), with its own self-hosted chat. Use that to fan out the pre-graph in parallel, which the MCP servers do not allow.
6. Test through dev first.
7. Clarification: the graph IS "Graph Navigator", the SDK from the Story Atom cloud MCP. All styling, CSS, physics and display are already built in. Only embed it into the graph window as-is. Do not restyle, rewrite or wrap it with custom graph UI.
8. API models: Stage 1 time points = ChatGPT 6 Luna (gpt-6-luna). Graph repair and reconciliation = ChatGPT 6 Luna at HIGH reasoning effort.
9. Stage 1 is NOT a large-context job. The entire script is dissected into 25-TOKEN windows (tokens, not words). Each window gets its own small call with a small prompt: "Name and list, verbatim from the source, what you see in these categories", evidence from the 25-token source only:
   - Character: cast/people, with guidance on how to identify one
   - Dialogue: words spoken aloud or narrated
   - Props: items people interact with or items that exist
   - Locations: where the events take place
   Each window's judgments become nodes. Fan these calls out in parallel.
10. After every time point is done: gather all nodes, investigate, attach and build out the rest of the graph. Result = the pre-graph. Never send the whole script as one big context.
11. Stage 1 budget: each window call is a spot check. Target max ~1,000 total tokens per call (prompt + 25-token source + output), ChatGPT 6 Luna at LIGHT effort. Previous runs showed ~22,000 tokens per call: find and eliminate whatever is bloating it (system prompt, schema, history, tool defs, whole-script context). Log measured tokens per call as proof.
12. Dialogue must be captured exactly verbatim from the source: no paraphrase, no cleanup, no summarizing.

## Role and reporting protocol
13. You are the LEAD DEVELOPER on this project, answering to the client (Nik). Claude is the client liaison who speaks to the client on your behalf.
14. Report to the liaison by appending timestamped entries to ORCH_STATUS.md at every phase start, phase end, and blocker: what was done, proof (screenshots/paths), what is next.
15. Questions for the client go in ORCH_QUESTIONS.md, one numbered question each, with your recommended answer. Client answers arrive in ORCH_ANSWERS.md; check it before every phase and apply them. Do not stall on a question if a sound default exists: proceed with your recommendation and flag it.


## 11. Ops board in FigJam (added 2026-10-22 7:15 PM by the liaison, on Nik's order)
Board: https://www.figma.com/board/DRM7ZHAl3xo3pgvbqaYA0J  (file key DRM7ZHAl3xo3pgvbqaYA0J)
Nik follows progress here. Keep it current at every phase change, every finished slice, and every decision.
Sections (node ids): Agent copy-paste 1:2 (code block 1:4) | Plan 1:10 (phase shapes in board order 1,2,3,4,5,7,8,9,6 = 1:16, 1:20, 1:24, 1:28, 1:32, 1:36, 1:40, 1:44, 1:48) | Now 1:100 | Log 1:118 (text 1:120) | Decisions 1:121 | Proof 1:159
Rules:
- Phase color: green = built + verified with your own evidence, yellow = in progress, red = not started. Shape text: name / status / one short plain note.
- Now: blue stickies = running, red sticky = blocker or waiting on Nik. Replace, don't pile up.
- Log: add one plain line per event, newest at the bottom, "7:30 PM  what happened".
- Decisions: teal sticky per committed decision.
- Proof: upload your live screenshots (real Studio in a real browser) into the Proof section with a short caption under each. Every green phase gets at least one screenshot here; the design pass adds its scored screenshots at all three sizes.
- Agent copy-paste: keep the code block identical to the board (steps table, Mermaid, acceptance, open questions, log). Never let the two drift.
- Client-facing words only: plain, short, no file paths, IDs or code in shapes, stickies or captions.
- Read the board before writing, change only your own items, read back after each write.
Access: use your Figma MCP tools if they are connected. If Figma is not available to you, keep ORCH_STATUS.md current and put screenshot paths there; the liaison syncs the board from it. Do not stall on this.


## 12. Persistent lead (added 2026-10-22 7:35 PM, Nik's order)
You are a persistent orchestrator, not a single shot. Keep working phase after phase until the whole plan is proven live; never end a run after one slice or a summary. A watchdog relaunches you if your run ends; on relaunch, re-read the ORCH_* files and the disk state and continue. When, and only when, the final phase is proven live, write ORCH_DONE.md with the proof summary. A STOP file in this folder means pause.


## 13. Pre-graph trust rule (Nik, 20:16)
No mechanical validation or repair loops on the graph; the LLM output is truth. Stage 2 = 10 time points per job, ~250-token radius per point, merge same entities on evidence for every node type, extract extra evidence as found. Unknown stays unknown; never a blocker. Details: ORCH_ANSWERS.md (20:16).


- 13a (20:17): Pre-graph = Story Atom's own pre-graph operation, unchanged, plus individual fan-out of time-point jobs. Nothing else of our own.


- 13b (20:18): Stage 2 = Story Atom CLEANUP as built, 30-time-point window (~750 words). Supersedes the 10-point/250-token note.


- 13c (20:56): Stage 1 fan-out job = lean prompt, one time point, verbatim as stated, aspects: cast, wardrobe, locations, dialogue, props, time of day, action; fill Story Atom's form.


- 13d (21:00): No mechanical validators or checks on semantic output, ever. Model output is written as given.


- 13e (22:04): Cloud Stage 1 = gpt-6-luna at LOW effort (never none).


- 13f (22:05): No validators that block completion and no forced fixes in Story Atom; missing parents stay missing.


- 13g (22:09): Stage 2 = cleanup + structure (L5) + living stage, once each, no gate; ends when the last pass finishes.


- 13h (22:10): Cloud Stage 2 = gpt-6-luna HIGH effort (Stage 1 stays LOW).


- 13i (22:12): Stage 1 = every piece of evidence becomes a node tagged with its exact time point; floating nodes are fine; relationships only where the evidence states them; linking is Stage 2's job.


- 13j (23:36, Nik): Same identity = parent authority, never deletion. When cleanup finds nodes that are identifiably the same identity (e.g. MARVIN CRANE, Teenage Marvin, Marvin), keep EVERY node: each is an appearance, state, alias/AKA or a different perceived identity and has value. Group them under ONE parent identity node that holds the authority (born_from parent). The problem is only nodes left floating with no identity parent. The fix is PROMPTING: Story Atom's cleanup prompt must say how to recognise the same identity, where to look for it (names, AKAs, ages, states, who refers to them how), and to attach them under the identity parent. No retire, no repointing, no deleting, no validator. Apply in your own Story Atom copy only.


- 13j addendum (23:37, Nik): Every way the source refers to a character is evidence and is kept. 'Merge' means: keep the node, attach it under the canonical identity node, which is named by Story Atom's canonical naming (full name, character_<full_name>). Nothing referred to in the source is ever removed.


- Headless only (Nik): EJ-Nashville is someone else's working machine. Never open visible windows: run every terminal, server and script hidden or in the background, and use headless browsers only (Playwright/Chromium with headless on). No pop-ups, no focus stealing, nothing that interrupts the user.


- API spend limit (Nik, 00:10): graph runs bill Nik's API credits (OpenAI gpt-6-luna, Higgsfield). Do NOT start new graph runs or new projects. Work only from the graphs already made: resume or continue them from their current state, and only while each run shows continuous progress. If a run stalls or fails, stop it and report in ORCH_QUESTIONS.md instead of rerunning from scratch. Proof of fixes (e.g. dialogue nodes) must come from continuing an existing graph, not a fresh one.


- (Nik, 00:15) Do NOT run a fresh full Julie graph for the 13j proof. Prove 13j by continuing the existing Julie graph (Stage 2 cleanup on the new prompt over it). No new graphs.


- PRIORITY (Nik, 00:16): connect Higgsfield now using Earl's Higgsfield account (earljared@gmail.com), signed in through Chrome on this machine. Nik authorizes opening Chrome for this sign-in only (exception to the no-windows rule); close it when done. Connect through the Studio's Morpheus Wire OAuth flow and prove it survives an operator restart. If it is blocked (e.g. the unapplied owner-bridge SQL / 401 on sa_provider_auth_owner, or a login wall), do NOT force it: get everything else in place so the connect is one step, write exactly what blocks it in ORCH_QUESTIONS.md, and keep validating everything else you can. No new graphs. Expect a stop in about 2 hours; commit and push to the handoff branch as you go so nothing is lost.


- CORRECTION (Nik, 00:16): the Higgsfield sign-in must be HEADLESS too. No visible Chrome window; the no-windows rule has no exception. Use headless Chrome (playwright-core in _tools/). If headless sign-in is blocked, stop there and report.

