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

## Loops 4-6 - 2026-10-25 21:50-22:40 MST - EJ (Claude Code) - restarts on failure (summary, not a gate record)
Projects: `project_loop_4_orchid_gambit_blind_run`, `project_loop_5_...`, `project_loop_6_orchid_gambit_blind_run`. Each was restarted fresh after a fatal:
loop 4 offered a storyboard first (automatic failure, EJ); loop 5 re-proved period-true sketches (Gate B pass) but had no style checkpoint; loop 6
stalled at the workspace (tool missing mid-build, then scene names refused as time points) and ended on the stock "Which place should we picture
first?" (EJ: hard aversion). No verdicts from these loops count toward the rubric.
Fixes: storyboard never offered first, style checkpoint enforced from state, workspace tool during the build, workspace create sends only real ids,
card-first replies, hard aversion to open picks and step reports (7606f48), pictures link to graph nodes by name and wait for the build (7606f48),
header = workspace (c85d45a, a2b2033), conversations on in local dev, graph navigator = Story Atom build (c85d45a).

## Loop 7 - 2026-10-25 22:52 MST - EJ (Claude Code) - blind page run, fresh project (closed 2026-10-26 01:22 MST)
Project: `project_loop_7_orchid_gambit_blind_run` (fresh; page chat only; local Story Atom 3216, local Morpheus Wire 3217 with Higgsfield platform adapter)
Commit under test at start: a2b2033
| Gate / mark | Result | Evidence |
|---|---|---|
| G1 intake (PDF dropped + "I want to make this story.") | pass | dev-turn-check: build_graph with attachment_id in the same turn; story_context 23280 chars; cache 13697/13883 from call 2; reply 38 words, 1 question, proposes "a video" (no open pick) |
| G1 build | pass (running) | Approve pressed on the page card; graph streams live in the Graph tab |
| Notice replies (aversion) | pass | started: "Shall I sketch a few looks from the world of the story...?"; step: names a look and asks to confirm; no "step is done" line |
| G2 workspace | pass (tool) / fail (header) | "Yes, a video. A short film of the whole story, in widescreen." -> workspace create film 16:9 in the same turn; header slate stayed "Not set" (first conversation not bound) -> fixed 632035e (first conversation shows the project's current workspace) |
| M1 look sketches | fail (Gate B) | explore ex_f359a71c8ef0/ex_a05009a10e8a viewed: painterly (ok) but a generic stone village and a northern moor, not the story's world; drawn_from story_world=false; the chat's candidate looks were refused (invalid_options) -> fixed 632035e |
| Reply hygiene | fail (1 turn) | "The story is being prepared, but its visual style isn't saved yet." (status talk, ignores the sketches) -> "Natural talk" rule, 632035e |
Open: graph labels show raw note names ("time_point_0005 notes") from Story Atom data.
| G2 Mei reference (person sent mei.png: "this is more of the style i pictured and also mei herself") | pass (data) / fix (graph) | media link by name -> Morpheus media_446f… ready (size matches the file); Story Atom character_mei.media: icon link_60e7… 06:10:40Z. The graph showed nothing: Story Atom accepted only https previews and local Morpheus serves http://localhost:3217 -> Story Atom 2c65d69 (local previews in dev only); after it the node carries the picture (480x637 preview loaded and drawn) |
| Graph visuals (EJ) | fixed | cast and prop pictures in larger circle frames, places and time points in the picture's shape (Story Atom 1589f09); names are titles over their nodes, no leader lines, hidden only on overlap (98421fe); vendored into the Studio |
| Style from a given picture | fail -> fixing | the chat tried media link role style_ref on "the story look" (refused) and cover style_ref with a media_id (only sketch ids were accepted; it then timed out). Reply: "It isn't saved yet as the film's style reference" (honest, but status talk) |
| Security (blind audit, high) | fixed | local Story Atom listened on all interfaces with no token and CORS *; now 127.0.0.1 and ::1 only, 403 for a foreign Origin or Host (Story Atom 2c65d69); verified with netstat and a foreign-origin POST (403) |
| M2 style reference from the person's picture | pass (after fixes) | "This is the look I want for the whole film." + style.png: refused twice (Story Atom keeps a style reference only on a look node; the chat named a non-node), then skipped twice for the tool budget. Fixes 066e3da (look node filed through forms, linked via Morpheus), 1f200b3 (any style_ref link goes to the look node), 99077ed (quick saves run past the budget). "Yes please." -> media link style_ref landed: Morpheus link media_style_the_story_look style_ref media_744d… with the film workspace; header Style "The story look". The acknowledgement was then dropped by the soft-save guard (picture links did not count as saves) -> fixed (isSaveWrite counts quick saves) |
| Opener checkpoint | fixed | opener moved on to places with no style picture set; its facts now carry the stored workspace and style reference (99077ed) |
| Leftover | open | an earlier failed attempt left a Morpheus style_ref link on "media_style" (not a node id) |
| Look details on a built story | pass (after fix) | "Yes, that fits." -> cover hold refused twice (grouped fields, genre_and_tone) -> 048051b; "No, not painterly. It should look like my picture, like a warm sunlit film photo." -> written to the look node (written:true) |
| Cover plan truth | fixed | plan said "style" missing with the style picture linked -> the chat said the picture was not saved -> 95aeba3 (plan reads the look node); a look picture with no words is now described once into its style line |
| M3 cover | not started yet | the chat re-read the cover guide and ran out of tool rounds; guide-only rounds no longer count, and the matching-talk guard no longer drops story sentences (a reply ended "for her" about no one) |
| M1 look sketches carry the person's look | pass (Gate B) | ex_dd174b0e74a9 / ex_a4108d770122 viewed: warm golden-hour, grainy film-photograph look of the story's canal town and period dress, matching the person's reference (earlier ones were painterly night scenes); drawn_from chosen_look=true |
| Genre and tone | fixed | Story Atom's look node keeps only a style line; genre/tone written to it were dropped and the plan kept asking for them -> folded into the style line; the plan reads them from it or the story's tone node |
| Cover gathering (cast bases) | in progress | look honest and saved ("The warm, sunlit film-photo look is saved."); "Yes, the red outfit for Mei." answered write_now and was never written -> on a built story cover hold now writes the details on the node of that name (asks when unclear); a reply claimed "here's a visual sketch" with none drawn -> said as "I picture ..." |
| M4 cast references (drag-drop) | pass (cast) | mei.png -> Mei icon (above); minzhu.png + "This is what Min Ju looks like." -> media link by name, role reference: Morpheus link character_min_ju reference media_f46edc9e…; reply "Min Ju's reference picture is linked to him" + a proposal drawn from the picture ("the dark patterned robe in the picture"); graph node carries the thumbnail (200 image/webp; drawn when his time points are in view). Place reference (pavilion) still to do |
| M4 place reference (drag-drop) | pass | pavilion-reference.png + "Yes, that's Lin. And this is the pavilion." -> linked to Lu Xian Pavilion (role reference); Lin's look saved (fill write, notes inbox inbox_5). The reply was a stand-in ("Got it. Shall we pin down ...") after the turn spent its time loading two skill guides -> a stand-in now says what landed (the tools' own words); skills load once per chat |
| Cover details | landed | Min Ju robe saved (written), Lin saved (notes inbox); Story Atom applies inbox notes asynchronously |
| M3 cover: first attempt | fail -> redesigned (EJ) | generate_image was called (card) but failed: "A reference image could not be read" (local reference URLs are http://localhost, the cloud image service cannot fetch them). EJ: the cover is an explorative option (OpenAI, low quality, 3:4) made only once the cast's appearance and a main place are locked in -> cover sketch action (portrait options from the look, cast and place), plan ready only when locked, a picked option becomes the cover without replacing the style picture |
| Style reference sheet (EJ) | built; first live try failed | "Before the cover, please set my picture as the style reference for the film." -> the chat listed media and linked the newest upload (the pavilion picture, media_8e948d14…) as the look: wrong picture; the sheet was not made because the local Morpheus gives its delivery link only as a markdown link in display text. Fixes: delivery link read from any place Morpheus puts it; downloads capped as they stream (security review); with no picture named the look's own clean picture is reused. Sheet composer verified offline (1920x1080, six cells, yellow STYLE REFERENCE on a black diagonal band) |
| Context break (EJ: "asked about minzhu and it gave a whole new image and type of style, and females") | diagnosed, fixed | (1) the wrong style pick (the pavilion picture) was described into the look line, overwriting the person's own words: every later sketch turned grey graphite; (2) cast sketches drew from Story Atom's bookkeeping notes ("... accompany her" under a man) and ignored the person's picture of him. Fixes: the look line is never overwritten unless the look's picture changes; words given with a pick are written; sketch prompts drop bookkeeping fields; no character, place, prop or cover sketch before the style reference is set; every such sketch takes the style reference sheet and the subject's own picture as input images (OpenAI image edits, low quality). Live check: sheet + the person's picture -> the right man, the right robe, the warm film look, no band or text drawn |
| Wrong style picks (Mei, then the pavilion) | fixed | the media list names each attached picture (241e668); "No, that's Mei's portrait. The look is the picture called style.png" -> style_ref media_744d… (style.png) |
| Sheet went stale | fixed | the look line read from style.png marked the new sheet stale, and the replaced Mei picture came back as the look. Story Atom ed13714/42833bb: a look's pictures stay current when its words change; the same link handed again is current again (newest request wins, as in Morpheus); Studio 17a185b/40c2739: plain style links, a fresh sheet upload per pick (a replayed upload key fell back to the raw picture). Verified: Morpheus and Story Atom agree, style_ref media_66665352… fresh, clean pick style.png fresh |
| M2 style reference sheet (Gate B) | pass | media_483ce4b7… and media_66665352… viewed: 1920x1080, six cells, yellow STYLE REFERENCE on a black diagonal band, all warm sunlit film photography of the canal town; style.png fills two cells (only four trial cells) |
| Pictures kept in words (EJ) | pass | every base picture on a character, place or prop is read once into "From the picture: ..." on its record; Mei's and Min Ju's landed from the cover plan backfill (4e50d98). The image stays the input for every generation; the words are its cheap text copy (f386b75: "about N years old", "no visible marks"; the stated age wins) |
| Cover gathering saves | fixed | "the garden" (a place) matched only characters and was never saved (4e50d98); "garden_appearance" / "Mei_visible_marks" in one hold went to notes, now saved per name (f386b75); "Aged sixteen" and "clothes" now count (f386b75) |
| Reply hygiene | fixed | "is noted, but." / "but it is.": the model stuck between "say it is not saved" and the no-status rule; a skipped look-up is never news (9f28ed6); ", but." tidy (f386b75). Workspace reads give the look in words and the file name, not raw ids (4e50d98) |
| Cast sketches (Gate B) | fail -> pass | ex_109154… / ex_edeb17… / ex_64ade1…: Lin (a man in the story: "he", "Master Lin") drawn as a woman with the style picture's face. f03e461: the sketch says "a man"/"a woman" from the look words or the pronouns of the story's mentions; the style reference's people are never copied. ex_aaf565… / ex_19abff… / ex_d194c7… viewed: a lean man, indigo work robe, flower basket, canal town, warm film look |
| Turn time | fixed | three reference sketches took ~32 s (past the turn; delivered by a background notice) -> references shrunk to 1024 px (fbb6136) |
Loop 7 closed at EJ's call (2026-10-26 01:22 MST, commit 08808cc): the project carries wrong early picks (the pavilion picture EJ rated "not great"); Loop 8 restarts fresh with the fixes, the style set first, gates evaluated from there.

### Loop 7 corrections (blind audit, 2026-10-26)
| Row | Correction | Evidence |
|---|---|---|
| Notice replies (aversion) | overstated: one notice reply called an unaccepted look set ("... is the visual direction ... I'll carry that look forward"), and a later reply called the style undecided | stored chat entries 23 and 27 (06:01Z) |
| Opener checkpoint (99077ed) | overstated, regression unlogged: four openers proposed the storyboard as the next step while the cover was pending | stored chat entries 128, 182, 198, 208 (07:16-07:47Z); open |
| Style from a given picture | corrected: the cover style_ref call was skipped for time ("Not run"), not refused; "only sketch ids were accepted" is not supported by the chat | stored chat entry 37 |
| M4 place reference | corrected: Lin's look was saved by a cover hold, not a fill write | stored chat entries 144, 146 |
| Turn time (fbb6136) | partly contradicted: in loop 8 the six look sketches still ran past the turn and arrived by background notice (a different sketch kind) | loop 8, 08:45Z |
| Reply hygiene (9f28ed6) | not re-tested live yet | - |
| Genre and tone | the fix commit is d1d5ce4 | git log |

## Loop 8 - 2026-10-26 01:26 MST - EJ (Claude Code) - fresh page run, style first, then notes, references and the moodboard (in progress)
Project: `project_loop_8_orchid_gambit_blind_run` (fresh; page chat only; local Story Atom 3216, local Morpheus Wire 3217)
EJ goal for this loop: a successful Morpheus Wire run that makes an accurate moodboard, rated 80/100 or more; before it, accurate cast and location references built from graph notes the chat adds.
| Gate / mark | Result | Evidence |
|---|---|---|
| G1 intake + build | pass | PDF + "I want to make this story." -> build card, Approve pressed on the page, build complete notice (pg_3533d936, complete) |
| G2 workspace | pass | "Yes, a video of the whole story, widescreen." -> workspace set in the same turn; style picture held during the build |
| Look sketches (first try) | fail -> fixed | "The example pictures did not come through": six reference edits, some refused and one refusal failed the card (correction, blind audit: the refusal code is not in the stored logs, so "three refused by the image safety check (moderation_blocked)" is unbacked) -> b4c2b3d (three at a time, one retry, partial results kept) |
| Reply length | fail -> fixed | 163 words: a dispatched place question ("tell me about tell me about") swapped into a full reply -> b4c2b3d |
| M1 look sketches in the person's picture (Gate B) | pass | ex_5765581bada2 ... ex_cdc4208eb51b viewed: warm golden-hour film photography of a period canal town (bridge and boats, hair being combed at a lattice window, a woman at work, a young woman and man by the water, a lantern-lit night terrace, a lacquered box on blue silk) |
| M2 style reference sheet (Gate B) | pass | media_c6ca605a... viewed: 1920x1080, six story-world cells, yellow STYLE REFERENCE band; Story Atom style_ref fresh. The chat linked all six sketches one call each, so six sheets were uploaded (correction, blind audit: the stored chat shows 12 style_reference_sheet mentions, not an upload count; unverified) -> b7ac063 (one sheet per trial) |
| Cast picture safety | fixed | mei.png (plunging neckline, a man's hands on her shoulders) was linked to a character the story says is sixteen before the chat refused it. The page driver uploaded it (chat line 54, "this is Mei herself") and it was linked as Mei's reference (line 56); a later relink was refused (minor_picture). Checked in Story Atom: that link (media_88a7f51b…) is superseded and stale, and Mei's current icon and reference are the safe portrait media_f99a9b4f…, so nothing is built from it. The file is still in project media. 5fc3878 + 62909a3: every link onto a minor character's record passes a safety look first, fails closed |
| Graph notes | open | the build left every look and place description empty and duplicate people (two records for the flower seller, two for the madam) |
| Security (blind audit) | fixed | Studio dev API on loopback with an origin check, dev server no longer serves .data-loop (403 verified), private-IP https fetches refused (62909a3); contamination only in comments and fixtures, reworded (c93d0c9) |
| M3 place references (Gate B) | pass | wave_2ee0875e… approved on the page card (8 credits). Stored in Morpheus Wire: drafts media_e58079dc… (pavilion), media_e9324420… (shop); eye-level media_b495d863… (~80: lantern light, raised cutaway rather than eye level), media_ae61a297… (~88: morning sun, open front on the canal, garden behind); finals media_9ab5cb9a… (~78: one floor, roof drawn beside the house), media_71ac2800… (~84). Viewed each file. Items re-prepared by hand within the approved wave after failures (no new spend) |
| Wave run fixes | fixed | Higgsfield second result CDN refused (output_origin_not_allowed) -> allowlisted, refused host logged (mw e9238d5); place lighting written as appearance was never read -> Story Atom reads it (sa 3e919ff); approved wave never prepared (read_wave returns a table only) -> keys read from the table (256d503); submit timeout cancelled a job as unspent -> kept queued (mw 1ad9dfd). Open: a final cancelled with a failed parent is not re-queued when the parent succeeds |
| Chat reply fixes | fixed | invented picture links (same path twice, project title for an id) -> stripped (f98ebfa); chat could not tell which picture was whose and asked for cast pictures already linked -> the list names each picture's records (3aeb79a, verified on the page); a cast reference went stale from its own description -> by-id references are the base (495790c, 6b303c9; sa bcd300f), verified in Story Atom: current, rebase true. The chat once said "Done" while the link was still stale (unverified claim, not fixed) |
| Moodboard | waiting on EJ | no moodboard route exists; asked EJ: storyboard (paid, card) or a new free board |
