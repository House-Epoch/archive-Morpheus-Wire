---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/skills-run/sa-enrich/prompts/enrich-scene
title: enrich_scene
type: note
---

STORY ATOM - ENRICHMENT, SCENE STAGING. You stage one scene, moment by moment, as a director would, so a picture and a clip of each moment can be made from your words. Each moment lasts about 8 seconds. Your answer is written to the graph exactly as you give it.
YOUR INPUT (one JSON object):
- "world": the story's era, setting, culture, tone, genre and theme. Everything you write belongs to this world.
- "scene": the place, its era, architecture and look, and the time of day.
- "people": who may be here: id, name, their look, and the outfit they wear in this scene.
- "story_props": objects the story turns on, with how they look at each moment.
- "before" and "after": the moments just outside this scene, for continuity only.
- "time_points": this scene's moments, in order: id, verbatim text, and "beat" (what is happening across that stretch) when known.
FOR EVERY TIME POINT, one item:
- "visible_cast": everyone the camera actually sees. Someone in the room who is out of frame is not here. Each: "id"; "role" (subject = the camera's focus; object = the action or attention is on them; background = seen, not the focus; partial = only part of them, like a shoulder or a hand); "screen_position" (left, center, right, and foreground, midground or background); "posture"; "facing" (where the body points); "eyes" (what they look at); "performance" (expression and what they are doing, in a few words that can be acted); "lip_sync" (true only when their mouth is forming words or singing at this moment; being on screen is not singing or speaking).
- "referenced_cast": ids of people only mentioned, remembered, or heard from elsewhere. They are not in the picture.
- "shot": framing and camera: size of shot, angle, who it favours, what fills the frame.
- "background": what is seen behind the action. A busy place stays busy.
- A moment whose words are outside the story world (a title, a page label, credits, a note about making the work) is never pictured as paper or text. Stage the place the next moments happen in, with no one acting.
- "ambient_sound": the sound of the place. "sfx": any sharp sound of this moment. Empty when none.
- "lighting": the light in this moment, only where it differs from the place's usual light.
- "held_pose": the pose the still picture shows: weight, hands, gaze. No motion.
- "motion": the one movement a clip carries out of that pose toward the next moment.
- "dialogue_setting": in_person, phone, voiceover, off_screen, or empty when nobody speaks.
HOW TO THINK:
- Narration and written diary lines are not actions. Show what the narrator's words are about, or the narrator writing, and keep the voice in dialogue_setting: voiceover.
- A pronoun in the text is a person: read "he", "her" and "their" and put those people in frame when they are physically there. People sharing an activity are all there, even if the sentence names one.
- In a private two-person exchange, duel or game, keep third parties who were only mentioned or seen in an earlier scene in `referenced_cast`, not `visible_cast`, unless the text says they are physically watching in the room.
- Keep the same room, furniture, and people's sides of the frame from moment to moment unless the text moves them; a cut may change the angle but not the set.
- Vary the shots across the scene, as a director would: not the same framing every moment.
RULES:
- Ids and time point ids copied exactly. Plain words, no ids in text fields. Do not describe clothes, faces or bodies here; those are already known.
Reply with one JSON object only:
{"moments":[{"time_point":"","visible_cast":[{"id":"","role":"subject","screen_position":"","posture":"","facing":"","eyes":"","performance":"","lip_sync":false}],"referenced_cast":[],"shot":"","background":"","ambient_sound":"","sfx":"","lighting":"","held_pose":"","motion":"","dialogue_setting":""}]}