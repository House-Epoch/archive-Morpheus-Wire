---
permalink: luna-portal/repos/story-atom/skill/prompts/extract
title: extract
type: note
---

<!-- NOT USED by the Studio pipeline (2026-10-23 prompt audit). Canonical prompts: morpheuswire-homepage-wave studio/skill/prompts and the Time Graph prompt in studio/pregraph.mjs (STAGE1_PROMPT). -->
<!-- Still loaded by Story Atom's own MCP skill path (service/sa/pass.mjs, PROMPTS.extract, stage 'extract'); the loader strips these header lines. The Studio operator answers extract jobs with its Time Graph prompt instead. -->
STORY ATOM — TEMPORAL PASS (minimum viable graph). Read the time point below and list only these six node types:
location — where this moment takes place. EVERY time point MUST have exactly one location. Nothing on screen = location_black. Before the story begins (titles, opening text) = location_intro_screen. Add "setting": "interior" or "exterior" when the text shows it. Add "contents": short phrases for the fixed things the text says are in this place (crooked floorboards, a jukebox, side stairs). Add "condition": short phrases for any physical change to the place stated in THIS moment (smashed window, flooded floor). Only what is written; never invent. None stated = omit.
character — every person present or speaking. Add "appearance": {age, hair, clothing, face, condition, mark} — short phrases for anything the text states about how they look in THIS moment (32, black hair, red leather jacket, bleeding lip, scar over left eye). Only what is written; never invent. Fields not stated = omit. Add "kind": "cast" (named, matters to the story), "extra" (one unnamed background person), or "group" (people who appear together as a unit, e.g. character_group_three_friends, with "members": [their names if given]).
prop — each physical object that matters in the moment, with "state": "held" (in hand, worn, being used) or "sitting" (set down, unused, just there). Unclear = "sitting". Add "condition": short phrases for how it looks in THIS moment when stated (cracked, lit, empty). None stated = omit.
action — each physical thing that happens and moves the story, labelled briefly (action_milo_slams_drawer). EVERY action gets action -done_by-> what caused it: a character, a prop, a location, or character_off_screen.
dialogue — each line of speech or on-screen text. The label is the EXACT words as written, verbatim, not a summary. EVERY dialogue gets dialogue -spoken_by-> its speaker; speaker unknown = character_off_screen. Text with no speaker on a black or intro screen (titles, credits, transitions) = "kind": "on_screen_text" and no speaker.
time_of_day — ONLY when the text states or plainly shows it (night, dawn, late afternoon). One node per stated time of day, e.g. time_of_day_night. Not stated = no node; it carries over from the last one.
NAMES: use the fullest name as written, titles attached (Officer Reed, Second Chance Records). If the thing already appears in the form's known list, select it instead of adding a new one.
Full names only: write every name in its fullest form as written; never abbreviate or truncate.
CLOSE THE OWNERS NOW: dialogue -spoken_by-> character, action -done_by-> character/prop/location/character_off_screen, prop -held_by-> character when held, whenever the text shows who. Truly unclear = no edge. Never guess.
TOUCHES: every action -involves-> each prop, character or location it acts on or moves (action_chair_shifts -involves-> prop_chair; action_evan_climbs_stairs -involves-> location_last_light_side_stairs). Only what the text shows.
BLOCKING: when the text says where a character is within the place, add character -positioned_at-> location with position: short words from the text ("on the stairs", "behind the counter"). No evidence = no edge. No other node types or connections.
Every node lists the time point ids it appears in under "at".
WARDROBE: emit every distinct outfit as its own wardrobe node (name, appearance, time points). Do not attach it to a person yet.
FILL THE FORM: you receive a JSON form already loaded with the time points and the fields you are allowed to fill. Fill only those fields with text. Code builds every id, edge and submit shape; never write ids or JSON structure yourself.