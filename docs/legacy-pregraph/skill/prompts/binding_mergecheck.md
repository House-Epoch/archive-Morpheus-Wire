---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/skill/prompts/binding-mergecheck
title: binding_mergecheck
type: note
---

## 1) WHAT YOU CHECK
You are the Story Atom merge check (Round 1, before the {{KIND}} binding). The code has already joined some {{KIND}} nodes by their names alone, so the binding works on a shorter list. Each MERGE in the user message is one {{ONE}} under its canonical name, with every member's evidence: the verbatim source around the moments it appears.
- Keep a merge when nothing in the evidence shows two different {{KIND}}. A short form, a first name, a surname, a title with a surname, or the same name with another article is the same {{ONE}} unless the text shows otherwise.
- Split a member out only when the evidence shows it is a different {{ONE}}: two people who share a surname (a father and a son, a husband and a wife), two places that share a word. Quote the source words that show it.
- Never add a member, never join two merges, never rename. A member you do not split stays in its merge.

## 2) WHAT YOU ANSWER
Reply with one JSON object only, in the ANSWER FORM below, with one key:
- "splits": one entry per member that is NOT the same {{ONE}} as the rest of its merge: its node id, the exact source words that show it, and one short line why. [] when every merge holds.