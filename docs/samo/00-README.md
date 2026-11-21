---
permalink: luna-portal/repos/morpheus-media/docs/samo/00-readme
title: 00-README
type: note
---

> DECIDED WITH NIK: no credit tracking, no budget ceiling, no savings banner anywhere. Only a cost estimate at APPROVE. Any leftover mention of ceiling or savings in these docs is superseded.

# SAMO MASTER SPECS — Story Atom + Morpheus Wire (Story House)

Status: **LOCKED 2026-10-18, APPROVED IN FULL 2026-10-19** by Nik. Everything on the board is agreed; nothing in these docs is waiting on him. **12-master-plan-board-verbatim.md** is the exact text of the whole Master Plan page (checksum-verified against the board). If any other file here differs from file 12, file 12 wins, read with the reading rule at its top. Generated from the FigJam board "Story House" › page "Story Atom + Morpheus  Master Plan" (file BKy3xQMQcZ7bjM9f197yai), which stays the North Star.

**FULL DISCLOSURE RULE:** these docs are the ONLY context a building agent has. It cannot see the board, past chats, or anyone's memory. Everything needed is in this folder, with prompts copied word for word (files 10 and 11). Make no assumptions beyond what is written here; if something is missing, stop and raise it as a question instead of guessing.

Branch: all rebuild work happens on `samo` in both repos (`storyatom-cloud-mcp`, `morpheus-cloud-mcp`). Railway services get repointed to `samo` for live testing, then merged to `main`. Obsolete pre-plan Morpheus work lives on `archive/pre-samo` — never merge it.

Identical copies of this folder live in both repos (contract rule 6).

| File | What |
|---|---|
| 01-shared-contract.md | Glossary, ownership, handoffs, 18 rules, node forms, deletions, migration, acceptance test |
| 02-level-dag.md | 6 levels / node kinds, born_from, validator, which stage writes what |
| 03-pipeline.md | End-to-end operation incl. GATHER PROJECT COVER |
| 04-media-wiring.md | Every generation type with exact prompt templates, model routes, pixel specs, sheets |
| 05-skills.md | Skill registry overview + code-not-prompt list |
| 06-widgets.md | SDK widgets + design direction |
| 07-deployment.md | Railway + Supabase target, build order |
| 08-host-contract.md | Brand /mcp ↔ ChatGPT + Claude, incl. observers |
| 09-repo-ownership.md | Which agent builds what, where |
| **10-skills-verbatim.md** | **Every skill prompt, word for word (ship these exactly)** |
| **11-board-detail-verbatim.md** | **Schema tree, reference trees, state detection, reference flow, frame review, board decisions — verbatim** |
| **12-master-plan-board-verbatim.md** | **THE MASTER: every word and arrow on the Master Plan page, verbatim (2026-10-19)** |

## Open specification reconciliation — 2026-10-21

[13-spec-reconciliation-plan.md](13-spec-reconciliation-plan.md) tracks F01–F13, the two source ambiguities, later amendments and closeout criteria. The whole board remains approved scope regardless of labels. The archive's exactness claim above has known gaps documented in F13; it is not a fresh export proof. These work packages are open and do not assert runtime acceptance.