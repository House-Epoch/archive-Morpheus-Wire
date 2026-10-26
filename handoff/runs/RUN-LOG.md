# Run log

Newest loop at the bottom. Template and scenarios: `../ITERATION-LOOP.md`. Screenshots go in `shots/` (small PNGs).

## Loop 0 - 2026-10-25 19:00 MST - NK-Onyx (baseline before handoff)
Project: dev test account, `project_s2_julie_opening_2028` (Julie opening; not the Orchid sample)
Commit under test: 85bbf43
| Scenario | Result | Time | Evidence |
|---|---|---|---|
| S4 (character sketch: "show me what you think Evan Mercer should look like") | pass | 19.9 s | one fill_fields explore call (12.5 s), 3 sketches, reply asks what is close; sketch ex_0d5a6953c8d9 checked: plain figure, nothing invented |
Change made: sketches uncapped, built from the story text, never skipped for the tool budget (studio/explore-images.mjs, studio/chat-tools/fill-fields.mjs, studio/chat.mjs, studio/chat-dispatch.mjs)
Next: build the Orchid's Gambit project on the new machine and run S0 to S11.

## Loop 1 - 2026-10-25 20:15-21:00 MST - EJ (Claude Code, desktop) - setup and diagnosis
Projects: `project_loop_1_orchid_gambit_ej_gates`, `project_loop_1c_..._ej_intake`, `project_loop_1e_orchid_gambit_ej_gates` (all throwaway; driven from the CLI before EJ's front-end-only rule, so **no gate verdicts count from them**)
Commits: e7b5954, 7611f0d, 005ba18 on `EJ-submit/socratic-studio-loop` (PR #10 into this branch)
| Gate | Result | Evidence |
|---|---|---|
| G1 source intake (PDF + "I want to make this story.") | diagnostic | Before: no tool call, a numbered two-item list. After e7b5954: `build_graph` with the attachment in the same turn, "Press **Approve** on the card", one "I picture ..." line. |
| G1 build | diagnostic | Second stage failed: `storyatom-cloud-mcp` sibling is on an old branch without `service/sa/semantics.mjs`; run with `STAGE2_SA_ROOT=../storyatom-cloud-mcp-main` (start-studio.ps1 now honours it). |
| G1 restart | bug fixed (7611f0d) | A waiting build card restored after an API restart could not be approved and blocked new builds ("already being built") for 30 min. |
| G2 Mei reference upload | upload ok | `mei-reference.png` stored with a media id, no `upload_reserve_failed`. The reply asked to "press Approve" because no page notice recorded the CLI approve; re-test in the page. |
Changes: goal-line ROLE_LINE and suggest-then-ask persona; question prep has no numbered checklists (one "I picture" guess plus two woven details plus one question); prompt caps restored (SYSTEM 6986 max, tools 12980); 5 baseline test failures fixed.
Next: EJ signs in to the Studio page in the browser pane. Then G1 to G6 run only through the page chat as a user, on a fresh project named "Loop 2 - Orchid Gambit - page gates".
