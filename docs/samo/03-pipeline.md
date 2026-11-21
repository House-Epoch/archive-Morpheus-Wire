---
permalink: luna-portal/repos/morpheus-media/docs/samo/03-pipeline
title: 03-pipeline
type: note
---

> DECIDED WITH NIK (uploads): Story Atom owns source conversion. PDF, DOCX, TXT and MD are converted to plain text on upload, stored as the sa_sources text, before EXTRACT runs.

# 03 · PIPELINE — full operation (user · auth · agent · graph · Morpheus · storage)

Skill slot numbers in [n] refer to 05-skills.md.

## 0 Sign in + project
Owner-scoped auth (Supabase, Morpheus OAuth). One chat = one project + one active output (workspace). Project ops: create / open / close only. AGENT.md [1] + code-appended role/soul reinforcement on every response.

## 1 Intake → confirmed source
Identify intent + scope → gather materials ("is that everything?") → develop source (idea → co-write; outline → fill; finished → confirm) → CONFIRM SOURCE → `story_atom_add_source`. Show PROJECT NAVIGATOR.

## 2 Ingest (Story Atom, code-orchestrated)
Segment into 25-word time points (stable id, order, verbatim) → STAGE 1 EXTRACT [2] per time point → STAGE 2 CLEANUP [3] per 30-time-point window (~750 words) → STAGE 2B L5 PASS [3B] same window → LEVEL DAG VALIDATOR → STAGE 3 LIVING STAGE [4] → graph SATISFIED. New source later → REHYDRATE [5].
State hints (code): setting / location change, time skip, appearance evidence, actions → score per possible state; ≥50% → flag in bucket. States are touched LAST, once the graph is mature.

## 3 Flags every contact
AGENT.md second sentence: check the flag bucket first. FLAG FORM widget [9]: YES resolve · NO dismiss. Unanswered flags reappear on any surface.

## 4 Workspace
Open a workspace with three answers: output? · which moments (any, own running order)? · media style (pick from project STYLE LIBRARY or run the trial). Every generate, cost and stale count is scoped to it.

## 5 EXPLORE + MEDIA STYLE TRIAL [7] (free, native, no widget)
3–4 candidate styles × the same 4 test scenes (person acting · two people interacting · interior · exterior). Person picks → L6 Media Style node (preset words + description, style_ref = chosen images), saved on workspace; first pick = core default. Graph media first, edit from base.

## 6 GATHER PROJECT COVER (new step)
STYLE REFERENCE confirmed ▶ GATHER PROJECT COVER ▶ GENERATE REFERENCES.
- Agent asks broad questions about tone, possible outcomes, key people and places; every answer written to the graph as forms.
- Cover must include at least one state of each main cast member plus story-inspired places/props. 2:3.
- Fully EXPLORATIVE: cast states, places and the cover itself are generated in conversation (EXPLORE). The person PROMOTES what they like → official references, reused as ingredients (cover edit, storyboards). Nothing regenerated from scratch.
- Side effect: fills appearance slots, surfaces state questions feeding Generate References.
- Paid jobs still go through APPROVE. Output: cover linked to the PROJECT node; shown in project selector + download widget. Paid route: `cover_edit` (Nano Banana 2.1).

## 7 GENERATE REFERENCES [13]
CONFIRM STATES (read ≥50% flags out; confirm / swap / add / drop; write confirmed) → required_media diff (uploads + promoted count as filled) → dependency tree (every image from an identity/base) → price (route table estimate) → APPROVE widget → batch: cast turnaround + identities + states · location 3-gen + sub-loc perspectives + states · prop grid → auto checks (valid, ratio, not blank) → 1 retry → flag → STORE (unmarked original + CDN WebP) → DISSECT → LINK to node (role, parent, time points) → navigator streams in. Agent reviews each against its node and flags before showing. Style transfer when workspace style ≠ core default (code, same widget).

## 8 GENERATE STORYBOARDS [12]
One board per 4 workspace time points, ONE LOCATION PER BOARD (decided with Nik): if the 4 time points cross a location change, code splits the board at the change, so a board may hold fewer than 4 time points. Sublocations do NOT split a board; they stay on their parent location's board. APPROVE → per board: shot layout sheet + sheets + style ref → one 16:9 generation (2×2) → dissect 4 frames → upscale → director board composed by code (internal) → FRAME REVIEW widget per board (↻ regenerate fires on CONFIRM = approval · ✎ edit → FRAME EDIT [10] · keep). All keep → board approved → queued for video. DOWNLOAD widget.

## 9 VIDEO [18] · COMIC [19] · AUDIO [20]
Video: per approved board, Seedance omni_reference, ≤30 s (4 time points = 32 s of story; the last time point gets 6 s), native audio; inputs (6 slots) director board → location sheet → cast sheet → prop sheet → style ref sheet → grounding video (optional). KEEP / REDO per clip. Comic: per 6 time points, gpt_image_2_5 flare 2:3, fewer panels OK. Audio: master song A1 (ask tempo), clip mute, voiceover from approved script via APPROVE. ASSEMBLY = Morpheus code job (clips in cut order, A1 under, VO over). Delivered → DOWNLOAD.

## 10 EDITOR [24] (never final)
ASK → SCOPE (code resolver walks downstream) → PATH A local (timeline FFmpeg/Whisper, image edit, clip window rerun; approx cost, paid as run, no form) or PATH B slice (write base → STALE along born_from → rebuild ALL stale in order refs → storyboards → video/comic → audio). Cost "about X" (estimate only). REBASE FORM per changed node: REBASE · EDIT ONLY · KEEP OLD; other workspaces: DO IT NOW · LATER. Review → KEEP/REDO → version history (never delete) → DOWNLOAD.

## Dialogue overrun recovery (decided with Nik)
- 25 source words = 1 time point = 8 s is a HARD rule. Dialogue is not pre-split or pre-stretched.
- After each clip renders, code (no agent) transcribes the clip audio with Whisper (Morpheus Wire already had automatic Whisper transcription) and compares it word for word to the dialogue nodes of the clip's time points.
- Every time point whose dialogue is fully present in the transcript is struck out on the board = succeeded.
- At the first time point whose dialogue is missing or cut off: code clips the last 2-3 seconds of the original clip and uses it as the input video for a Seedance edit/extend video job (same matching settings as the original clip). Prompt = the prefix "Finish scene dialogue." followed by the remaining (unstruck) dialogue and the same tag details used for the original clip. Then compare again with Whisper.
- ONE automatic extension only. If dialogue is still missing after it, stop and raise a flag telling the person: one extension was tried, dialogue is still incomplete, no further extensions will run until they approve.
- APPROVE on a clip also covers its one automatic dialogue extension (counted in that clip's estimate). Any further extension needs a new APPROVE.