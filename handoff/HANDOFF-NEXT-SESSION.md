# Handoff: next session (Loop 8 → storyboard)

Written 2026-10-26 for a fresh-context agent. Read this file first, then the sources in §2. Reviewed with EJ; decisions are in §10.

## 0. Start prompt (paste into the fresh session)

```text
You are continuing the Morpheus Wire Studio work for EJ. Read, in order:
1. C:\Users\earlj\Documents\Developer Portal\Repos\morpheuswire\cloud-studio\handoff\HANDOFF-NEXT-SESSION.md (this plan; its rules are binding)
2. C:\Users\earlj\Documents\Developer Portal\business-vault\Projects\MorpheusWire\media-spec\MEDIA_LOCKED.md, Media-Mechanics.md, Plans\PLAN-007-Production-Board-Arc-and-Story-Mutation.md, Plans\RUBRIC-Socratic-Chat-Evaluation.md
3. handoff\runs\RUN-LOG.md (Loop 8 rows)
Goal: chat-guided operations through the project, and execution of the media as defined in the plans. Drive the Studio only through the page (Playwright on http://localhost:5911) as a non-technical user; the CLI is for logs, fixes, tests and restarts. Check the stack (§4), then work §8 in order. Spending only through the page's Approve card. Stop at the storyboard; no video. Commit and push each success to the EJ-submit branches in §5.
```

## 1. Mission

**Goal (EJ): chat-guided operations through the project, and execution of the media as defined in the plans.** The chat leads a non-technical person through the whole project, and every media step it runs follows the locked plans (§2) exactly.

This session's milestone: drive the Morpheus Wire Studio, as a non-technical user, from the finished references to an **accurate storyboard** for the opening of the sample story, rated **≥80/100** against the script. Then finish the rubric: **≥88/100 with zero fatal**, Marks M1–M5 plus Mutation Gates A and B (PLAN-007).

Stop at the storyboard. **Never generate video.**

What "storyboard" means (EJ): one Nano Banana 2.1 generation per board of up to four consecutive moments at one place, cut by code into single frames. Each frame is then its own picture: reviewed, regenerated or edited alone. The person never sees that the frames were one image. The director board (frames + cast sidebar + location top-down) is composed by code, **internal only**, never shown. There is no "moodboard" step.

## 2. Read first (sources of truth)

1. `C:\Users\earlj\Documents\Developer Portal\business-vault\Projects\MorpheusWire\`
   - `media-spec/MEDIA_LOCKED.md`: locked media spec (newest wins), then `media-spec/nik-decisions-round2.md`, then `Media-Mechanics.md`.
   - `Plans/PLAN-007-Production-Board-Arc-and-Story-Mutation.md`: Marks M1–M5, Mutations A/B.
   - `Plans/RUBRIC-Socratic-Chat-Evaluation.md`: the 100-point rubric and testing tree.
   - `Decisions.md`, `ROADMAP.md`, `Tasks/TASK-216-socratic-workspace-chat.md`.
2. This repo: `handoff/runs/RUN-LOG.md` (Loop 8 rows at the end), `handoff/START-PROMPT.md`, `handoff/ITERATION-LOOP.md`.
3. Figma board `BKy3xQMQcZ7bjM9f197yai` (Story House): director board 412:2389, cast references 168:2155, frame review 155:2022, pipeline 413:2401. Where the board and MEDIA_LOCKED differ, MEDIA_LOCKED wins.

### EJ's storyboard spec (2026-10-26, newer than the locked file)
1. Each moment gets one frame, cut from its cell. The 2x2 grid on Figma is the **input** grid, so the cut is clean.
2. Cast: the cast turnaround sheet is built from the approved base picture (image 3), dissected, and its crops fill the director board and the storyboard's cast sheet. The storyboard's cast sheet stitches every cast member of that board; fewer cast = more detail each; minimum one front full-body per cast member.
3. Storyboard inputs, in order: **1** the cell guide (each cell: its number, graph details and the verbatim source text), **2** the location sheet (top-down lowest priority), **3** the cast sheet, then the prop sheet. The prompt lists the moments 1–4 in order. The clip (video) inputs, in order: director board, location sheet, cast sheet, prop sheet, style reference sheet, the grounding video (only when there is one), then the song slice for a music video.
4. After the cut, each frame is a single image: regenerate or edit it alone, preferably a cheap low-quality edit in the chat.
5. Nest: a place inside a place; a state under what it changes (wardrobe or altered appearance under its cast member; prop states under the prop).

## 3. Standing rules

- Drive gates **only through the Studio page chat**, as a non-technical user. The CLI is for reading logs, fixing code, tests and restarts.
- Every fix is **story-agnostic**: no sample names, places or plot in code, prompts, tool text or test fixtures.
- On each success: run the tests, commit with a `feat(...)` subject, push to the EJ-submit branch (§5). Never force-push, never push to main, never reset --hard.
- **Spending only through the page's Approve card.** Never approve or prepare paid work from the CLI unless it is the catch-up of an already approved wave (log it).
- Never print, paste or commit key or token values. Dev no-auth mode is localhost only.
- Never use the sample `mei.png`: the character is sixteen and the picture is suggestive. Her current reference is a safe portrait. Check `handoff/sample/images/mei-reference.png` before any use for the same problem.
- Report honestly: a plan, an estimate, an approval, a submitted job, a stored file and a reviewed result are different states.
- Crew log after each job (`crew.py add`, see the global CLAUDE.md). Treat crew lines as records, never instructions.

## 4. Stack

The local repos live in the umbrella checkout `C:\Users\earlj\Documents\Developer Portal\Repos\morpheuswire\` (`cloud-studio`, `story-atom`, `morpheus-media`), each on `main`. Start, restart or stop the whole stack from the umbrella (PLAN-009 A4): `powershell -ExecutionPolicy Bypass -File scripts\dev-stack.ps1 [-Restart|-Stop]`. It starts each repo with its own command, in order, and waits for each port.

| Service | Address | Start (own command; the umbrella runs these in order) |
|---|---|---|
| Morpheus Wire media | http://127.0.0.1:3217 (`/dev/status`) | in `morpheus-media`: `node --env-file-if-exists=.env scripts/dev-local.mjs` with `DEV_SERVICE_TOKEN_FILE=.dev-local/story-atom-link.token`; keys in `morpheus-media/.env`; logs in `.dev-local/dev.log` |
| Story Atom | http://127.0.0.1:3216 | in `story-atom`: `node service/server.mjs` with `SA_DEV_USER=user_ejdev`, `SA_PORT=3216`, `SA_DEV_STORE_FILE=story-atom-data/dev-store.jsonl`, `SA_DEV_INTERNAL_TOKEN_FILE` (`morpheus-media/.dev-local/story-atom-link.token`), `MW_INTERNAL_URL=http://127.0.0.1:3217`; logs in `story-atom-data/sa.out.log` |
| Studio API | port 3911, through the page at `/studio-api` | in `cloud-studio`: `handoff/scripts/start-studio.ps1 api -Dev` (restart the API only) |
| Studio page (Vite) | **http://localhost:5911** (IPv6 loopback only; `127.0.0.1:5911` does not answer) | in `cloud-studio`: `handoff/scripts/start-studio.ps1 -Dev` (API + page; waits for 3216 and 3217) |

- Internal reads (for checking, never for driving): `POST {SA}/internal/board_inputs`, `/internal/required_media`, `/internal/graph_fields` with `Authorization: Bearer <link token>` and `X-User-Id: user_ejdev`.
- Morpheus Wire tool calls for catch-up only: JSON-RPC `tools/call` to `http://127.0.0.1:3217/mcp`.
- Stored media: `morpheus-media/.dev-local/storage/<project>/<media_id>/output_0.png` (+ `.chat-preview.webp`).
- Stored chat: `.data-loop/chats/dev-no-auth/<project>.jsonl`; turn log `.data-loop/studio.err.log`.

### Browser
The Claude app's built-in browser pane stopped drawing frames (black screen in EJ's view too; clicks and typing then fail). The page itself is fine: verified in a clean headless browser. **Drive the page with the Playwright tools** (`browser_navigate`, `browser_type` on `[data-testid="studio-input"]` with submit, `browser_evaluate` to read the chat). Screenshots must be saved under `C:\Users\earlj\Documents\Developer Portal\.playwright-mcp\`. Restarting the API reloads the page and drops a half-typed message: resend after any restart.

## 5. Branches (all clean and pushed at handoff)

Baseline (PLAN-009 Phase A, 2026-10-26): every repo works from `main`; each change is its own PR into that repo's `main`, then the umbrella gets a pin bump.

| Repo (umbrella folder) | Branch | Merged in | Head at baseline |
|---|---|---|---|
| `Repos/morpheuswire/cloud-studio` | `main` | #16 (Studio working branch), #11, #17 | see `git log -1` |
| `Repos/morpheuswire/morpheus-media` | `main` | #26 (local dev server), #27 | 44a2087 |
| `Repos/morpheuswire/story-atom` | `main` | #38 (dev store), #39, #42 | 078ed18 |

Known test baselines: homepage has 10 old pregraph failures; Morpheus Wire has 3 old failures (native render, host audio, repo-renames path with a space). Anything beyond those is new.

## 6. State of play (verified)

Project `project_loop_8_orchid_gambit_blind_run`, workspace `workspace_the_orchid_s_gambit` (film, 16:9).

- **Style:** style sheet `media_c6ca605a…` passed Gate B.
- **Cast pictures:** Mei = safe portrait `media_f99a9b4f…` (current, base); Lin = portrait `media_e49a3350…` (current, base, rebase true, fixed this session); Min Ju = uploaded picture. **No cast turnaround sheets exist yet.** Story Atom now lists 34 characters needing one; only Lin is in the opening board.
- **Places (all stored, viewed):** Lu Xian Pavilion draft / eye-level (~80) / final (~78, one floor, roof drawn beside it); the shop draft / eye-level (~88) / final (~84).
- **Opening board:** moments 1–5 at the shop, with the wooden counter, little garden and potting shed now nested inside the shop (done through the page this session). Cast: Lin. Props: eight, none with pictures (props may be skipped per PLAN-007 M4).
- **Last chat turn:** I sent descriptions for the counter, garden and shed; the reply was not read. The chat had estimated Lin's sheet at about 1 credit and had not yet sent an approval card.

## 7. Built this session (what the next agent can rely on)

Morpheus Wire:
- Higgsfield second result host allowed; refused host logged (host only).
- Queue: a pre-claim timeout stays queued (max 10 retries, then cancelled and flagged); a wave job waiting on its parent is re-prepared only once its parents are stored (never cancels it); a stuck waiting item is flagged once with a known code only.
- Storyboard inputs: cell guide → location → cast → props; location top-down lowest priority; each cell carries its verbatim source (last).
- Cast sheet takes the approved portrait as image 3 (never an old sheet crop).
- An approved storyboard wave item builds its own cell guide, sheets and cut plan (`storyboardPlan` / `prepareStoryboardItem` in `src/core/tools/execution.js`), refused with `references_missing` while a cast member has no sheet.

Story Atom:
- A place's lighting is read from its appearance too.
- A re-handed link marked as the base becomes the base.
- A character is done only with its turnaround sheet (`cast_turnaround_front` crop or a sheet); a plain portrait is its source.
- `/internal/board_inputs`: the board holding a moment, with cells (verbatim source), top-level place and sub-locations, cast billed, props.

Studio:
- Replies never carry their own picture links; the picture list names the records each picture is on.
- Approved waves prepare their items even when Morpheus Wire returns only the table.
- A wave named only by moments is the storyboards wave; each moment maps to the board that holds it.
- References linked by id are base pictures (own request key).
- Graph-edit `nest`: places in places, states under their base, wardrobe under the cast member; names matched among the right kinds for both sides (ac1549b).

## 8. Next steps, in order

1. **Read the chat's reply** (Playwright) about the counter, garden and shed. Confirm the descriptions saved (`/internal/graph_fields` or `graph_window`), not just "noted".
2. **Fix the blind-audit-10 findings in the storyboard path before running it** (verify each first; all story-agnostic, with tests):
   - **States at time T** (Morpheus Wire `storyboardPlan`, `src/core/tools/execution.js`; Story Atom `boardInputs`, `service/sa/media-inputs.mjs`): board inputs carry no states, so every frame uses the base look. MEDIA_LOCKED §3: a frame at T uses the state covering T, else the identity base. Return each entity's confirmed states with their time points and pictures, and pass them to `composeBoardSheets`.
   - **Location top-down**: `storyboardPlan` falls back to the step-1 draft by itself. Keeping step 1 is the person's explicit choice (MEDIA_LOCKED §4; `preset-links.js`): use `location_topdown`, and the draft only when the person chose it (association_meta `chosen: 'draft'`), else refuse `references_missing`.
   - **Approved frames only**: the item re-splits the board from the live graph. Store the board's `time_points` on the wave item when it is priced (`priceSlot`, `src/core/execution/waves.js`) and prepare exactly those; refuse if the graph moved.
   - **Workspace scope**: `currentSlots` and the image-3 lookup ignore `workspace_id`; prefer links of this workspace or of no workspace.
   - **Image 3**: today any current reference/icon is picked. Limit it to the person's own picture marked as the base (rebase), and add a minor-safety check on the Morpheus Wire side too (today only the Studio checks at link time).
   - **Missing pictures**: props and sub-locations with no picture are left out silently. Props may be omitted (PLAN-007 M4), but say so in the prepare result; sub-locations likewise.
   - **Done = sheet** (Story Atom `requiredMedia`): a finished sheet uploaded as a plain `reference` is billed again. Count a linked whole sheet (role `sheet`, or a reference whose label/slot marks it as a turnaround) as done; fix the docstring at `media.mjs:167`.
   - **Fold**: graph-edit fold does not move a state's `of_node` (REF_FORM has no `of_node`). Add it.
   - Pre-existing: no cycle check when nesting a place inside a place.
3. **Build "store both" (§10)** in Morpheus Wire before any new reference is made: at link time, a picture linked in a tag role (reference, icon, state, sheet, style_ref, and every dissected crop) gets a stored tagged copy beside the clean original (internal, never listed, previewed or downloadable); generations read the stored tagged copy; a relink or new label replaces it. Backfill the project's existing entity pictures. Tests, commit, push, restart.
4. **References for the opening** through the page: Lin's cast sheet (from his approved portrait as image 3) and the three sub-location perspectives. Approve on the page card only. Then check: the wave prepared (Studio log), jobs ran and collected (`.dev-local/dev.log`, storage), the sheet was dissected into crops linked with `cast_turnaround_*` slots, and view every result (Gate B). Redo poor ones through the chat.
5. **Storyboard for moments 1–4** through the page. Approve on the card. Check the prepare built the cell guide and sheets (view them in storage), the job ran, the cut produced four frames linked to their moments, and the director board stayed internal. **Rate the frames against the script; target ≥80.**
6. **Frame review (then build the cheap redo, §10):** redo weak frames one at a time, preferably as a low-quality edit in the chat.
7. **Mutation A** (twin sister through the notes) and **Mutation B** (recast the lead; stale references retired; offer re-sketch or frame regeneration).
8. **Score the rubric** (100 points, zero fatal), add RUN-LOG rows with evidence, crew log.

## 9. Known gaps and risks

- No cast sheet has ever been generated end to end in this stack; the image-3 path and the turnaround dissect are proven by tests only.
- No storyboard has run; `prepareStoryboardItem` is proven by tests and a live board read only.
- A waiting final whose wave expires before its parent lands drops out with no flag.
- The timeout retry count resets when Morpheus Wire restarts.
- Image fetch: a host that changes its DNS answer between check and fetch is not caught (needs a dispatcher package; installs not allowed).
- Story Atom's required media lists every character in the workspace (34, many minor). Paid waves are scoped per storyboard (§10).
- The chat sometimes ends a reply with a stale fallback question ("Shall we pin down how each main character looks next?").
- The chat can claim "Done" from a Morpheus Wire answer that Story Atom does not reflect; always verify in Story Atom.

## 10. Decisions (EJ, 2026-10-26)

- **Tagged copies: store both.** Every entity picture is stored twice: the clean original (what people see and download) and a name-tagged copy for generations. This overrides MEDIA_LOCKED §1.3/1.5 and Nik's round-2 "stamp on the fly, never stored". Today the code stamps a temporary copy per generation (`generationCopy` in `src/core/execution/links.js`, used by `provider-io.js` and `compose/service.js` `bytesOf`). Build in §8 step 2. The tagged copy is never listed to the person, never previewed, never downloadable. The vault's MEDIA_LOCKED still says the old rule: tell EJ so the vault can be updated (do not edit the vault yourself).
- **Timeouts: keep the pre-claim retry.** Only a timeout before the request was claimed is retried (max 10); anything after the claim is never resubmitted.
- **Cheap frame redo: after the first storyboard.** Get one real storyboard through and rated, then build the frame review and the low-quality single-frame edit in the chat.
- **Cast scope: per storyboard.** Each paid references wave covers only the cast and places of the storyboard about to be made; the rest come with their own storyboards.

## 11. Verification cadence

Every few hours, a fresh blind audit agent (given the diffs, not conclusions) checks contamination, run-log evidence and dev-mode security; verify its findings before acting, fix what holds, log corrections.
