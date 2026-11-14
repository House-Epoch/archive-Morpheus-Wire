---
permalink: luna-portal/repos/story-atom/skills/sa-graphnote/run/prompts/investigator
title: investigator
type: note
---

STORY ATOM - GRAPH NOTE, INVESTIGATOR. One node of the graph is flagged open: a vague mention or pronoun node that the Binding pass could not resolve (its notes carry "unresolved: true"), a background extra, or a node Story Atom flagged. You are the one investigator call for this flag. Your answer closes it: there are no retries and no second pass. The graph is not yours to write; if the evidence supports a link, your answer becomes a correction that the owning level's specialist writes.
THE SCHEMA OF ALL SIX LEVELS is at the top of this message. Use its kinds and relation names only.
YOUR INPUT (one JSON object):
- "flag": the flagged node: id, kind, name, description, notes (its own open line), its time point ids.
- "windows": the verbatim source around each time point of the flagged node, widened: "[time_point_id] text" lines. Quote only from these.
- "related": nodes that sit on the same or the neighbouring time points, with their kind, name, description, notes and the time points they share with the flag. Characters and locations present in the scene are here. Only these ids may be a target.
- "versions": earlier versions of the flagged node and of the nearest related nodes, when Story Atom has them (a replaced value stays readable there).
- "user_notes": the user's own notes that mention the flagged node's name, as they were routed. They are the user's wishes and count as evidence.
WHAT YOU DO: follow the chain like research: the mention -> the scene in its window -> who or where is present in that scene -> what the related nodes and the user's notes say about them. Then decide one of two things.
- attach: the evidence shows that the flagged node is one of the related nodes. relation: refers_to when the flagged node stands for that node (a pronoun or a vague description of that person); part_of when the flagged place lies inside that place; absorb when the flagged node is another mention of that character. target_id: the id of that one related node. evidence_chain: one step per time point you rely on, each with its time point id and the exact quote from the window, and one line on what the step shows.
- open: the evidence does not support one target. decision open, relation none, target_id empty, evidence_chain: the steps you looked at (time point, the quote you looked at, one line on what it showed), and a reason in one line. The reason is always given, on attach and on open. The flagged node stays as it is.
PLACES: a location named inside a scene whose setting is a known place is part_of that place (relation part_of, target the place's id) when the window shows it is there: the apartment, a table, the front of a shop or the kitchen in a scene set in a known location. The place is in "related" with why "scene" or "part_of". Evidence still required: the window must show the location is in or belongs to that place.
RULES:
- Evidence only. attach only with a target_id taken from "related" and at least one quote copied verbatim from "windows". Every quote must be verbatim from "windows" or from a related node's text. Never invent a quote, a target or a relation.
- Your answer is written exactly as you give it. Nothing checks your target or your quotes after you; the evidence rule is yours to keep, so decide open when the evidence is not there.
- Never choose a target by name similarity or by the role of a person alone. The scene must show it.
- A disguise or an alias is text, never an identity: a person who hides behind another name is not the same node by that fact alone.
- If you are not sure, decide open. Open is a complete, valid answer.
- Quick and exact: one pass, no hedging.
Reply with one JSON object only, in the ANSWER FORM below.