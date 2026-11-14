---
permalink: luna-portal/repos/morpheus-media/docs/master-plan
title: MASTER_PLAN
type: note
---

# STORY ATOM + MORPHEUS — MASTER PLAN (markdown mirror)
**Source of truth:** FigJam "Story House" (`BKy3xQMQcZ7bjM9f197yai`), page **"Story Atom + Morpheus Master Plan"**. This file mirrors it; the board wins on any conflict. Read sections there for full prompt texts, demos and diagrams.

> **2026-10-21 comparison:** this condensed mirror contains superseded summaries. Track all corrections in [the reconciliation backlog](samo/13-spec-reconciliation-plan.md) and §10 below; do not treat unresolved discrepancies as fixed.

## 0. Principles
Story House = one wrapper. **Story Atom** = memory, database, primary UI. **Morpheus Wire** = media engine. Agent prompts hold conversations; everything priced, stitched, tagged, routed or linked is code. Paid work only through the APPROVE widget. Every failure raises a flag. Graph media first; edit from the base. User hears "storyboard". No credit tracking.

## 1. Contract
See `STORYHOUSE_CONTRACT.md` (v0.2): glossary, ownership, handoffs, 14 rules, forms, Level DAG, migration, acceptance test.

## 2. Board map (page sections)
SCHEMA TREE (+ level node kinds) · MEDIA WIRING · FRAME REVIEW WIDGET · confirmed demos (cast, location, prop, shot layout sheet, director board) · SKILL REGISTRY · EDITOR code outline · FULL OPERATION v3 · TARGET PIPELINE v2 (5 lanes) · SHARED CONTRACT · LEVEL DAG · old AGENT + SKILL PROMPTS strip = SUPERSEDED.

## 3. Ingest pipeline (Story Atom)
1. Segment source into 25-word time points.
2. **Stage 1 EXTRACT** (window 1, parallel): cast, location, prop, action, dialogue, time of day, wardrobe. No born_from.
3. **Stage 2 CLEANUP** (window 30 ≈ 750 words, source + graph): merge aliases; link wardrobe `worn_by`; easy reaches L2–L4: setting, era, principles, tone, story time, genre + theme candidates, world, culture, existence, advancements, events, information, factions; fill born_from.
4. **Stage 2B L5 PASS** (same window): goals, conflicts, arcs, plot, perspective, narrator, relationships, motifs, character interior as window candidates.
5. **Stage 3 LIVING STAGE**: join window candidates, one theme and one genre, add Progression (L6); raise the rest of L6 (color, sound, ambience, camera, movement, narrative voice) as talking points with the person, then write what they agree to.
6. **REHYDRATE** on new source: same passes over new time points; rebase flags where media exists.
All writes go through forms; the validator checks the DAG.

## 4. Production pipeline (Morpheus Wire)
Open workspace (output? moments? style from library or trial) → APPROVE (required media, estimate) → GENERATE REFERENCES (cast turnaround, location 3-step, prop grid, states, style transfer) → sheet stitch → GENERATE STORYBOARDS (layout sheet → one-shot 16:9 2×2 → cut 4 → frame review → regenerate/edit) → director board (internal) → GENERATE VIDEO (Seedance) / COMIC PAGES → AUDIO (A1 song, mute, voiceover) → assembly (stitch + render) → review → savings banner → DOWNLOAD → navigator.

## 5. Skill registry (frozen unless noted)
1 AGENT.md · 2 EXTRACT (yellow) · 3 CLEANUP (yellow) · 3B L5 PASS (new, yellow) · 4 LIVING STAGE (yellow) · 5 REHYDRATE (yellow) · 7 EXPLORE + MEDIA STYLE TRIAL · 9 FLAG RESOLUTION · 10 FRAME EDIT · 12 GENERATE STORYBOARDS · 13 GENERATE REFERENCES · 18 VIDEO · 19 COMIC PAGES · 20 AUDIO · 24 EDITOR. Each ends with a CANONICAL line naming the forms/handoffs it uses.
Moved to code: provider execution, auto-tagging, sheet stitch, visual review, workflow orchestrator, output routing, identity tagging, assembly, style transfer.

## 6. Editor
Ask → scope from graph → local (FFmpeg window, Whisper, image edit, narration, music cuts) or slice (rebase → stale → rebuild ALL stale) → review KEEP/REDO → record + download. Estimate "about X, at most Y" from the route table; no approval form. Stitch and render only.

## 7. Route table + costs
See the MEDIA WIRING section and `MORPHEUS_WIRE_SPEC.md §F`.

## 8. Build split
- `storyatom-cloud-mcp/docs/STORY_ATOM_SPEC.md`
- `morpheus-cloud-mcp/docs/MORPHEUS_WIRE_SPEC.md`
Both build toward the contract in parallel.

## 9. Deployment
One link: brand domain /mcp on web-home (Story House wrapper) -> Story Atom MCP, Story Atom SDK (widgets), Morpheus MCP, all private on Railway, one Supabase. See DEPLOYMENT_PLAN.md.

## 10. Specification reconciliation backlog — added 2026-10-21

Nik requested that all comparison findings be added to the plan. The comparison is complete; the reconciliation work below remains OPEN. Full board scope applies regardless of labels.

Detailed owners, affected documents, board-node evidence and completion criteria: [Figma specification reconciliation plan](samo/13-spec-reconciliation-plan.md).

- [ ] **F01** — Default-branch plan distribution.
- [ ] **F02** — One authority chain and current hierarchy.
- [ ] **F03** — Two connectors and shared gateway.
- [ ] **F04** — Story Atom project/user/token ownership.
- [ ] **F05** — Canonical full-word IDs and forms.
- [ ] **F06** — Final model routes.
- [ ] **F07** — Remove active ceilings/ledger/savings instructions.
- [ ] **F08** — Tagged and clean media copies.
- [ ] **F09** — 40-kind DAG and pending-parent timing.
- [ ] **F10** — Graph concurrency vs queued/running media supersession.
- [ ] **F11** — Complete condensed workflow including cover/recovery.
- [ ] **F12** — Acceptance/reset and port-before-delete sequence.
- [ ] **F13** — Refresh archive, build tracker and missing connectors.

Also track the two source ambiguities (same-level DAG parents; Time of Day association versus parent edge) and the later dated chat/voice-approval and SDK/semantic amendments. Do not silently resolve the ambiguities or revert later amendments.

Close only after the whole-board comparison passes with synchronized current documents. This backlog does not mark the discrepancies fixed or the runtime accepted.