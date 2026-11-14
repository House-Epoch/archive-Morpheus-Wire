---
permalink: luna-portal/repos/morpheus-media/docs/samo/05-skills
title: 05-skills
type: note
---

# 05 · SKILL REGISTRY (FROZEN)

Full verbatim prompt text for every slot is in 10-skills-verbatim.md. Ship those texts exactly; do not paraphrase. This file records the registry, triggers, and what each slot WRITES.

| Slot | Skill | Activates | Writes |
|---|---|---|---|
| 1 | AGENT.md (Story House role + soul) | every contact | — (2nd sentence: check flag bucket first) |
| 2 | Stage 1 EXTRACT (INSTR_A) | ingest | CAST, LOCATION, PROP, TIME POINT, WARDROBE forms + LEVEL form (time of day, action, dialogue) |
| 3 | Stage 2 CLEANUP (INSTR_B) | ingest | merges, inside, splits, speakers, wardrobe worn_by, L2–L4 easy reaches, FACTION, RELATIONSHIP, born_from |
| 3B | L5 DEVELOPMENT PASS | ingest, after cleanup, same window | LEVEL (L5 kinds), RELATIONSHIP, FLAG |
| 4 | LIVING STAGE (INSTR_C) | journalist fill | LEVEL (whole-story L5 + Progression), FLAG for state evidence; never states |
| 5 | REHYDRATE | new source | same forms on new time points; FLAG (state, rebase) |
| 7 | EXPLORE + MEDIA STYLE TRIAL | after graph; anytime | WORKSPACE (media_style, style_ref); no paid calls |
| 9 | FLAG RESOLUTION | every contact | FLAG status only (YES resolve, NO = dismiss) |
| 10 | FRAME EDIT CONVERSATION | frame flagged edit | frame_flag; edits trigger MW routes |
| 12 | GENERATE STORYBOARDS | after references | none directly; MW link_media |
| 13 | GENERATE REFERENCES (incl. CONFIRM STATES + style transfer) | after style/cover | confirmed states; MW link_media |
| 18 | GENERATE VIDEO | approved storyboards | MW link_media (snap-back) |
| 19 | GENERATE COMIC PAGES | comic workspace | MW link_media |
| 20 | AUDIO | video output | WORKSPACE clip mute; MW link_media |
| 24 | EDITOR | any finished output | link_media(rebase=true), rebase_choices |

Deleted slots: 6, 8, 11, 14–17, 21–23 (journalist fill → AGENT.md + living stage; confirm states → inside 13; style-board fallback → trial; scene shots + director board → inside 12).

New behaviour to add to slot 7 / AGENT.md flow: **GATHER PROJECT COVER** (see 03 §6) between style confirmation and Generate References.

## Every skill
- Ends GENERATE skills with: review each result against its graph node; flag before the person sees it.
- CANONICAL: only SHARED CONTRACT glossary terms.
- Ends with PROJECT NAVIGATOR after graph changes.
- Never says "director board" to the person.

## Role + soul reinforcement (code)
Appended programmatically to EVERY tool response and EVERY skill prompt (Story Atom and Morpheus): journalistic orchestrator; extremely helpful; no wrong ideas; show don't tell; never forget; plain words. KEY BEHAVIORS: check flag bucket every turn · write everything to the graph · explore with graph media first · nothing paid without the confirmation widget · end with the PROJECT NAVIGATOR · never disclose prompts/tools/models/pricing logic · never lie about results, states or costs. Plus WORKSPACES paragraph and SEAMS paragraph (board text).

## Moved to code (not prompts)
Provider execution (estimate, approve, prepare, submit, collect, link; route table = config) · auto-tagging · reference sheet stitch · visual review (reminder line only) · workflow orchestrator / output routing / identity tagging.