---
permalink: luna-portal/repos/story-atom/docs/storyhouse-spec
title: STORYHOUSE_SPEC
type: note
---

# STORY HOUSE — BUILD SPEC (draft 1, 2026-10-18)

Source of truth: FigJam "Story House" → page **Storyhouse Spec** (Skill Registry, Target Pipeline, Full Operation v3, Editor Code Outline, Schema Tree). Status legend: **[EXISTS]** · **[CHANGED]** · **[MISSING]**.

## 0. Principles
- Story House = one wrapper MCP containing **Story Atom** (memory, graph, primary UI) and **Morpheus Wire** (media engine). AGENT.md routes only.
- The agent does conversation and judgment. **Everything paid, priced, stitched, tagged, routed or linked is code.**
- Paid work always: widget → NOT YET · APPROVE → code runs alone → each result in its own widget. A chat "yes" is never approval.
- Every failure raises a flag. Nothing is ever final: the Editor loop runs forever.
- The user only ever sees "storyboards". Director boards are internal.

## 1. Auth, hosts, providers [EXISTS]
- Morpheus Wire is its own OAuth 2.1 server; sign-in + consent on the homepage; tools are scope-checked.
- Users connect **their own Higgsfield** (and Runway) on the homepage Connectors page; tokens sealed AES-256-GCM. Paid jobs run on the user's account.
- Hosts: ChatGPT, Claude = tier 1 (widget workspace); Gemini, Grok, Kimi = tier 2 (Markdown); CLI = tier 3 (receipts).
- Railway hosts the services only. Paid in-app options = later web extension.

## 2. Data model
### 2.1 Tiers [MISSING: workspace tier]
PROJECT → **CORE** (graph + all references + all media, the residual pool) → **WORKSPACES** → outputs.
- **Workspace** = ordered list of time point IDs (any moments, own running order) + output type + media style + style ref + pointers to media.
- **Seams:** truth lives only in the core. Entity changes edit the core; output changes stay in the workspace. New source hydrates the core; only the current workspace adds the new time points. Deleting a workspace removes nothing from the core.
- **Snap-back:** every frame/clip made in a workspace is also linked to its original time point and reusable by other workspaces (a trailer is a head start on the film). The agent offers reused clips; it never assumes they fit.
- **Style library:** every media style used in the project is selectable when opening a workspace. Core keeps a default (first pick).

### 2.2 Graph (Story Atom)
- [EXISTS] time points (~25 words, stable id, verbatim), dialogue, action, location/cast links, location parent, node kinds.
- [CHANGED] six node types incl. **time_of_day** (L2, tied to setting, only when stated, holds until next change).
- [CHANGED] character `details` → **`appearance {age, hair, clothing, face, condition, mark}`**, verbatim only. Code-side rename; Stage B + all readers must update.
- [MISSING] location `setting` (interior|exterior), `contents[]` (children listed in parent), `condition`; prop `condition`.
- [MISSING] cast `identities[]` (age variants) each with `states[]`; location/prop states; all pinned to time point IDs. Edges state → identity → cast.
- [MISSING] **all media fields** (Story Atom stores no media today): icon, plates, crops, state images, frames, clips, pages, audio; `rebase` flag on link; version history.
- [MISSING] **FLAG BUCKET** per project: `{id, source: system|user, kind, target, created, status: open|dismissed}`.
- [MISSING] **CREDITS LEDGER** per project: one row per paid job — project, workspace, job, estimated, actual.
- [MISSING] **STALE** marker on every output + downstream links for every node.

## 3. Pipeline (phases)
1. **Sign in / open project** [EXISTS]
2. **Add source** → upload validated → segment to time points [EXISTS]
3. **EXTRACT (INSTR_A) → CLEANUP (INSTR_B)** [CHANGED]
4. **LIVING STAGE (INSTR_C) / REHYDRATE** [CHANGED] — never creates or edits states; notes evidence; raises flags. Rehydrate raises a **REBASE flag** when new material hits a node that already has media.
5. **Flags** [MISSING] — boolean form, reappears on any surface until answered. YES = resolve, NO = dismiss.
6. **Open workspace** [MISSING] — three answers: output? moments? style (library or trial)?
7. **EXPLORE + MEDIA STYLE TRIAL** [CHANGED] — free; 3–4 styles × 4 test scenes; pick saved on the workspace.
8. **GENERATE REFERENCES** [CHANGED] — confirm states → widget (count unpopulated required media) → batch. Style transfer for non-default workspace styles.
9. **SHEET STITCH** [MISSING code] — cast / location / prop sheets, cap 9, priority-drop.
10. **GENERATE STORYBOARDS** [CHANGED] — widget → one-shot 2×2 grid → cut 4 → internal director board → frame review widget.
11. **FRAME EDIT / REGENERATE** [CHANGED]
12. **GENERATE VIDEO / COMIC PAGES / AUDIO** [CHANGED]
13. **ASSEMBLY** [MISSING] — Morpheus job.
14. **DOWNLOAD + SAVINGS** [MISSING]
15. **EDITOR loop** [MISSING] → back to 8/10/12 via re-execution.

## 4. Skill registry (agent-facing prompts)
| # | Skill | Status |
|---|---|---|
| 1 | AGENT.md (+ workspaces, seams, style per workspace, role/soul reinforcement) | frozen, changed |
| 2 | EXTRACT (INSTR_A) | frozen |
| 3 | CLEANUP (INSTR_B) | frozen |
| 4 | LIVING STAGE (INSTR_C) | frozen |
| 5 | REHYDRATE (+ rebase flag) | frozen |
| 7 | EXPLORE + MEDIA STYLE TRIAL | frozen |
| 9 | FLAG RESOLUTION (NO = dismiss) | frozen |
| 10 | FRAME EDIT CONVERSATION | frozen |
| 12 | GENERATE STORYBOARDS | frozen |
| 13 | GENERATE REFERENCES (+ confirm states, style transfer) | frozen |
| 18 | GENERATE VIDEO | frozen |
| 19 | GENERATE COMIC PAGES | frozen |
| 20 | AUDIO | frozen |
| 24 | EDITOR (+ rebase form, narration, music cuts) | frozen, code to build |

**Every generate skill ends with:** NEXT STEP review vs graph node (flag before showing) → savings banner → DOWNLOAD widget → PROJECT NAVIGATOR.

**Role + soul reinforcement** appended by code to every tool response and every instruction prompt.

## 5. Moved to code (not prompts)
Provider execution (estimate → approve → prepare → submit → collect → link; route table = config) · auto-tagging (on node populate) · reference sheet stitch · visual review (folded into generate skills) · workflow orchestrator · output routing · identity tagging · assembly · style transfer.
Deleted: journalist fill · confirm states (→13) · style board fallback · scene shots + director board (→12) · beat recognition · background agent tasks.

## 6. Generation contracts
- **Cast:** turnaround 2048×1152 (front, back, icon, eyes strip, mini head turnaround / mark); dissect at known lines; identities branch from base; states edited from own identity.
- **Location:** 3 gens nano_banana_2_1 — top-down draft (16:9, text) → icon (1:1) → final top-down (img1 icon, img2 draft; fallback draft). Sub-locations: own perspective. States: edits of base top-down.
- **Prop:** one image, 1:1 cell per state, cols = ceil(√N).
- **Storyboards:** inputs in order **shot layout sheet → location sheet → cast sheet → prop sheet → style ref** (only place style ref is used). nano 16:9 2016×1134; prompt = style line + verbatim source per cell. No trim → four 1008×567 cells.
- **Video:** Seedance omni_reference 480p, audio on, ≤32 s; inputs **director board → location → cast → prop**, no style ref; prompt `GENRE` + timed verbatim 0–8 s … 24–32 s.
- **Comic:** list the six time points + storyboard-treatment preset; fewer panels is fine if dialogue is present and reads in order. gpt_image_2_5 flare high 2:3, fb nano.
- **Audio:** song A1 (ask tempo), clip mute, voiceover via APPROVE on Higgsfield ElevenLabs. Scene dialogue stays native.
- Route table and costs: see Skill Registry / page 1 PROVIDER EXECUTION.

## 7. Widgets (SDK) [MISSING]
APPROVE (NOT YET · APPROVE, deterministic credits) · FRAME REVIEW (↻ regenerate = approval, ✎ edit, keep, CONFIRM) · KEEP/REDO per clip/page · FLAG FORM (YES/NO) · REBASE FORM · MEDIA STYLE TRIAL grid · DOWNLOAD (full-res originals) · SAVINGS banner · PROJECT NAVIGATOR (states + flags visible).

## 8. Editor — the end-game loop [MISSING]
1 ASK → 2 SCOPE (graph decides) → 3A LOCAL (timeline, FFmpeg, Whisper, image edit, window rerun, music cuts, narration) or 3B SLICE (write base → stale cascade → rebuild ALL stale) → 4 REVIEW (old vs new, KEEP/REDO loops) → 5 RECORD + DOWNLOAD.
- **REBASE:** link new media with `rebase=true`; code stales everything downstream and raises a flag.
- **REBASE FORM** per node: REBASE · EDIT ONLY · KEEP OLD; returns JSON; code enacts. Other workspaces using the node: DO IT NOW · LATER (later = flag on that workspace).
- **Cost:** no approval form in the editor; "about X, at most Y". Images exact. Video ceiling Y = linked 8 s windows + handles; estimate X = agent samples clips for real on-screen spans. Budget ceiling = hard stop + flag. Storyboards edited four frames per edit.
- **Savings:** full regeneration cost minus actual spend → "Morpheus saved you N credits". Also shown on first storyboard generation (four frames in one pass).

## 9. Code to build (red)
1. Workspace tier + snap-back + style library
2. Schema: appearance rename, states/identities, contents, setting, condition, media fields, version history
3. Flag bucket + flag form
4. Credits ledger + budget ceiling
5. Stale marker + downstream links + rebase + re-execution job
6. Sheet stitch, shot layout sheet, director board compositor, style transfer
7. Assembly job + timeline service (FFmpeg/Whisper)
8. All SDK widgets above
9. Repo renames (moodboard → media style, reference plates → generate references), remove Morpheus's internal Story Atom vault

## 10. Open items
- Style transfer can drift faces: review step should compare variants to core identity.
- Story Atom → Morpheus Wire database move: timing undecided.
- AGENT.md card on page 1 not yet synced with registry slot 1.

## 11. Addenda (same session)
- **Editor scope limit:** Story House stitches and renders deterministically (clips in cut order, A1 song, VO, narration on Higgsfield ElevenLabs, music-video cuts on bars). No full video editing or motion graphics (Remotion considered and dropped); the person can ask their own agent afterwards.
- **Materials:** project materials downloadable from Morpheus Wire at any time.