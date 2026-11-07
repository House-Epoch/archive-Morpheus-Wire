# 11 · BOARD DETAIL — VERBATIM (everything else the agent needs; it cannot see the board)

> TIMING SUPERSEDED (Nik, 2026-11-06): one time point = 25 tokens = 7.5 s; a 4-time-point board is exactly 30 s. The 8 s, 32 s and 6 s figures below are the historical verbatim record, not the current rule.

## SCHEMA TREE — every field we expect
PROJECT
TIME POINT: id (stable) · order · verbatim source text · dialogue · actions[ ] · location → · cast present → · time of day → L2 node (active at T) · board slot (4 × 8 s)
CAST: id · NAME · billing_order · look · mark · APPEARANCE PROFILE (age · hair · clothing · face · condition) · identities[ ] (age · turnaround sheet · crops: front · back · icon · eyes · trio|mark · states[ ] (difference · time point IDs · image (edit of identity) · confidence))
LOCATION: id · NAME · interior | exterior · parent → · contents[ ] (incl. sub-locations) · topdown_draft · icon = perspective · topdown (final) · states[ ] physical only (time point IDs · image (edit of topdown))
PROP: id · NAME · look · state grid image · states[ ] (state · cell index · time point IDs) · icon = base cell
L6 MEDIA STYLE — confirm FIRST after graph: preset trial across generic scenes → person picks · STYLE LINE · colour · style reference image
MEDIA (all nodes): unmarked original · CDN display copy · role · parent reference · active · stale
LEVEL NODE KINDS — every kind is a node with a form · born_from[] + time point links (see 02).

## CAST REFERENCE TREE (LOCKED)
Every image branches from an IDENTITY, never from another state (stops drift).
• Every cast gets one base IDENTITY REFERENCE (16:9 turnaround sheet, text-only).
• Age variants = new IDENTITIES, edited from the base identity, each with its own sheet.
• STATES are differences only, always edited from their own identity — never state-from-state. Example: Evan @32 base → state "suit for wedding" time_point_0012→time_point_0019, state "black eye" time_point_0020→time_point_0024; Evan @14 (age variant) → state "school uniform" time_point_0003→time_point_0005.
• Board / video at time T: state covering T → else its identity. Never generate a cast without a reference.
• Graph: cast node holds identities[ ], each identity holds states[ ] (lists, not separate nodes). Edges: state → identity → cast.
• Icon on graph node = base icon (never a state).
• APPEARANCE PROFILE (Stage 1, only if stated, verbatim, else empty): age → identity; hair, clothing, face, condition → states. ANY stated change counts, even partial (jacket off, sleeves rolled, tie loosened) → new state. REUSE: a later look matching an existing state (jacket back on) points to that state — no new generation.
• States point to time point IDs, not positions; if time points move, states and references move with them.
• Agent fills: look ← first physical description in source · mark ← any recurring distinguishing detail · states ← every appearance change with its start time point · billing_order ← screen time / line count, user can reorder.
• Strip E rule: head turnaround (left profile / right profile / back of head) by default; a notable mark (tattoo, scar, prosthetic, distinctive shoes) → close-up of that mark.

## LOCATION (LOCKED)
Program reads: NAME · interior|exterior (preset variant) · contents[ ] → [GRAPH CONTENTS TAGS] · parent · STYLE LINE. Graph stores topdown_draft, icon (perspective), topdown (final), states[ ] (physical change only: wrecked, decorated, flooded — edit of base topdown, pinned to time points, reuse rule as cast). Board sidebar at T → state covering T else base. SUB-LOCATIONS (bar top under bar): listed INSIDE the parent's dollhouse contents, drawn into the parent's floor plan; no own top-down; own eye-level perspective only. Time of day / lighting is NOT a state. Agent fills: contents ← every prop "sitting/unused" at this location + fixed features stated in source (jukebox, stairs, taps) · exterior flag ← source · states ← actions that physically change the place ("smashes the mirror"). Location nodes need a CONTENTS field.

## PROP (LOCKED)
ONE grid image, one 1:1 cell per state; grid grows with state count: 2 → 2×1 · 4 → 2×2 · 6 → 3×2 · 9 → 3×3 · 16 → 4×4. Odd grids aren't native ratios: ask for nearest supported ratio, pad white cells so cut lines stay exact. At T → state cell covering T, else base cell. Icon = base cell. States confirmed in CONFIRM STATES using prop actions as evidence (held / broken / lit…).

## HOW STATES ARE DETECTED (DECIDED: STATES ARE TOUCHED LAST)
1 EVIDENCE (stage 1): per time point, per cast, the appearance fields only if stated + actions touching body/clothes ("takes off jacket"). No guessing.
2 TRIGGERS (deterministic code): A stated appearance field differs · B an action touches body/clothes · C SETTING JUMP: new day, time skip, or new location after a gap · D age differs → identity, not state. No trigger = state carries forward.
3 SCORE: code sums hints (setting change, location change, time skip, appearance evidence, actions) into a confidence per possible state; ≥ 50% → flag. C-only triggers with no stated look → marked INFERRED.
4 PRESENT: only once the graph is mature. Agent reads flags out: "I'm noticing these changes, I recommend these states." Person confirms, swaps, adds or drops (in the graph navigator). STATED states generate first; INFERRED ones flagged in the approval widget.
5 MERGE (deterministic): collapse identical looks → reuse; pin each state to its time point IDs. Only chosen states are generated. New states = empty required media, counted at next Generate References.

## REFERENCE FLOW — one chain
CALL make-references (scope: all · by kind · chosen entities; after story + style confirmed) → CONFIRM STATES → DIFF THE GRAPH (needed references per entity minus what's filled: uploads, promoted Explore images) → DEPENDENCY TREE (every image branches from an IDENTITY / base; child waits for parent's passed original) → PRICE (items × route price → total + 25% ceiling, grouped so the person can cut) → [APPROVAL WIDGET] (counts · credits · ceiling; edit list · NO · YES; nothing runs before YES) → IDENTITY SHEET 16:9 → AGE = NEW IDENTITY → STATES (confirmed) → LOCATION 1 DRAFT → 2 ICON → 3 FINAL → SUB-LOC + STATES → PROP ONE STATE GRID → AUTO CHECKS (valid, ratio, not blank; fail → 1 retry → flag) → STORE (unmarked original + short CDN display copy; tags only at generation time) → DISSECT (cut at known lines into role crops) → LINK TO NODE (role + parent, pinned to time point IDs) → [PROJECT NAVIGATOR] (icons + galleries stream in live) → WALK ALL RESULTS (collect edits / retakes / new states, no rendering; one list + one total) → ONE APPROVAL (whole edit batch → back to plan).
Failure branches: PROVIDER FAILED → fallback route, same inputs; timeout → never resubmit, needs-check · BASE CHANGED → descendants marked STALE, kept; re-queue after new approval; never split to slip under · UPLOAD / PROMOTED → enters at STORE as identity/base or state.

## FRAME REVIEW WIDGET (per board, 4 frames)
1 Frames arrive one by one as WebP, stacked vertically.
2 Tap ↻ = flag REGENERATE · tap ✎ = flag EDIT · tap again = clear · no flag = keep.
3 Decide on all six, then CONFIRM DECISIONS (one press).
4 Widget → MCP: writes flags to the graph immediately (flag bucket): tp.frame_flag = regenerate | edit | keep.
5 REGENERATE fires immediately on CONFIRM (the click = approval); the flag delivers the new frame. EDIT → agent asks what to change, may explore (graph media first), then edits. All keep → board approved → queued for video.
6 New images drop into their cells → board repopulates → widget refreshes.
PROJECT FLAG BUCKET: one list per project. Anything deterministic lands here from OUR side (provider failed, base changed → stale, state confidence ≥ 50%) or the USER side (frame review regenerate / edit, approvals). Each flag: id · source (system | user) · kind · target node / time point · created · status. Agent clears a flag only after acting on it.

## STORYBOARD / BOARD DECISIONS
• DETERMINISTIC BOARD FILL: 1 time point = 1 frame = 8 s; each board = up to 4 consecutive time points (workspace order) → one clip ≤ 30 s (last time point 6 s). Beat recognition DELETED.
• Director board is COMPOSED by the program (frames + numbers + dialogue + verbatim + tags), never generated, so text is always exact. It replaces the old top-down map and lighting panel. Location previz step, cast preset step and old map/lighting panel are SUPERSEDED.
• Once dissected every frame is independent. Redo one frame: A EDIT (that frame as image 1 + change) or B REGENERATE (same treatment, one cell: verbatim source of that slice, 1-cell layout sheet with its graph fields, sheets cut to who/what is in that slice, 16:9). Redo whole scene: rerun the single grid generation → re-dissect → board repopulates.
• INPUT ORDER (decided): storyboards = shot layout sheet → location sheet → cast sheet → prop sheet → style reference (only place style ref is used). Video = director board → location sheet → cast sheet → prop sheet, NO style ref.
• Comic: always list the six time points + preset storyboard-treatment prompt; never demand six panels — fewer is fine if dialogue is there and reads in order.
• Sidebar cast tier rules: 1 cast = OPTION 2 (A B C across 391×696 / 391×696 / 695², D eyes 1479×386, E1·E2·E3 ~490×190) · 2 cast = two stacked full sheets 1132×637 · 3–5 cast = one vertical column card per cast (front+back, icon, eyes, head trio), columns split width evenly, centered vertically (491 / 367 / 293 wide) · 6 cast = 2×3 sheets · 7–9 = front+back (A+B) 234×416 · 10–18 = front only, empty slots stay empty. Billing order left→right, top→bottom.

## OPEN PLANNING GAPS — ALL CLOSED
1 Regenerate: the button press IS the approval. Flag NO = dismiss. New states = empty required media, counted next Generate References.
2 Editor Path B: rebuild ALL stale downstream; no approval form in editor, approximate cost, paid as run; cost = about X (agent scans clips).
3 State threshold: no test — user sees and approves states in the graph navigator.
4 Input order — see above.
5 Comic — see above.
6 Location previz · cast preset step · old top-down map/lighting panel: SUPERSEDED. Background agent tasks DROPPED.
7 Beat recognition DELETED.

## PIPELINE ORDER OF BOARD LANES (TARGET PIPELINE v2)
0 INTAKE · 1 INGEST · 2 PREGRAPH · 3 CAST MODEL · 4 JOURNALIST FILL · 5 STATES · 6 PRODUCE GATE · 7 PLAN + PRICE · 8 REFERENCES · 9 CHECK · STORE · LINK · 10 REVIEW · 11 DIRECTOR BOARDS (user: storyboards) · 12 VIDEO · 13 OUTPUTS. Lanes: CLIENT (agent + person) · STORY HOUSE WRAPPER MCP (story_house_start: 1 chat = 1 project + 1 output; live graph widget after every change; hand-off reads graph → Morpheus) · STORY ATOM (story truth) · MORPHEUS WIRE (production media; PLAN + PRICE = code; provider execution is not a prompt) · DATA + PROVIDERS (source file per run, Higgsfield, media store unmarked original + CDN copy, provider job loop prepare → execute → collect, version history: old versions linked, never deleted).
