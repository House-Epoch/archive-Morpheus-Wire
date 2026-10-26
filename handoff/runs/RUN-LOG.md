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

## Loop 3 - 2026-10-25 21:20-21:50 MST - EJ (Claude Code) - blind page run, local dev stack
Project: `project_loop_3_orchid_gambit_blind_page_run` (fresh; driven only through the Studio page chat as a user; local Story Atom with journal store, local Morpheus Wire + Higgsfield platform adapter, no sign-in)
Commits: e7b5954 .. a592d23 on `EJ-submit/socratic-studio-loop` (PR #10); morpheus-cloud-mcp PR #26; storyatom-cloud-mcp PR #38
| Gate / mark | Result | Evidence (Gate A: dev-turn-check; Gate B: images viewed) |
|---|---|---|
| G1 intake (PDF dropped + "I want to make this story.") | pass | build_graph with the attachment in the same turn; 32 words, 1 question, "Press Approve"; look suggested from the story (lantern-lit rooms, canal mist). story_context 23k chars; 2nd call cached 13631/13813 tokens |
| G1 build | pass | Approve pressed on the page card; build done (168 time points); Graph view streams from the local SDK |
| Look first (priority 0) | pass | confirmed look held mid-build (cover hold style_line/genre/tone) |
| G3 living notes mid-build | pass | "Mei is sixteen, long loose hair with a red ribbon, faded indigo jacket" -> one cover hold (age, appearance, wardrobe); Lin likewise |
| After-build match | pass | Studio matched held answers itself: written 3, waiting 0, ask 1 (a combined place name) |
| M1 explore sketches | pass (after fixes) | earlier sketches were modern + pencil (fail); now period-true cinematic color frames carrying the chosen look (Gate B V1/V2 pass); stated details carried once saved |
| M2 / checkpoint 1 style reference | pass | look sketched unprompted; "I love the first one" -> cover style_ref linked: media style node `style_line` set, `style_ref` -> media_1870b31b... |
| Reply hygiene | mostly pass | all replies <= 70 words, one question, no leaks; notice replies fixed (dangling "Does that feel close" -> kept beat) |
Fixes this loop: story-context priming (source + world + look, cached per person/project), graph_window ids, sketch world/look + no pencil prefix, look-first ordering, checkpoint 1 enforced from state, style_ref action, held-answer auto-match, kind-aware matching, notice beats, field aliases, build-status only when asked, restart-proof build cards, local dev stack (no sign-in, local Story Atom/Morpheus, Higgsfield platform adapter).
Next: workspace 16:9 storyboard (G6), cover (M3), cast/place drill-down + reference drops (M4), references wave, storyboard frames (M5), then mutation gates A and B.
