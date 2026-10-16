---
name: morpheus-audio-and-assembly
description: Make the creator's song the A1 pacing track, plan narration as a VO track on ElevenLabs, choose which clips keep their own sound, and assemble the current cut into the final film.
---

# Audio and assembly

The film has three sound layers: each clip's native sound (what is on screen, and on-screen lines), the master song
(track A1) and the voiceover (track VO). This skill sets the last two and assembles the cut.

## Master song (A1)

Use when the piece has a song (a music video, a trailer cut to music). Set it before the cut, because the song is the
pacing spine: blocks and board lengths follow its bars.

1. The person uploads the song (`reserve_media_upload`, `finalize_media_upload`; mp3, wav or ogg, inline workspace
   only). The song is the creator's own file, so it is uploaded; generated audio never is.
2. Agree its tempo and meter: `bpm` and `beats_per_bar` (4 unless the person says otherwise). Ask; do not guess a tempo.
3. `set_master_audio` with `asset_id`, `duration_sec`, `bpm`, `beats_per_bar` and an `idempotency_key`. It links the song
   as `audio_track` A1 on the root span and saves bar-aligned blocks of about 30 seconds in `story/audio.json`.
4. Use those blocks when choosing the cut: `set_cut` with `duration_seconds` = the song's length, so each board block
   lands on bar lines.

## Which clips keep their own sound

By default every clip plays its native sound under the music and voiceover. When a clip should play silent under the
song (a montage, a performance cut to the track), `set_clip_audio` with `muted` = those clip ids (`clip_01`…). An empty
list unmutes all. This is an edit choice; it never re-renders anything.

## Voiceover (VO)

Use only when the piece needs narration or off-screen speech.

1. Write the script with the person, from the graph: dialogue notes marked off screen, or narration they approve.
   Every line exact; at most 40 lines of 600 characters.
2. Choose voices. Higgsfield's `list_voices` names the preset voices; play or describe them and let the person pick one per
   speaker. Record the chosen `voice_id` on each line.
3. Timing: either every line has a `start_sec` (and then a `dialogue_id`, a `moment_id` and a voice) or none does.
4. `plan_voiceover` with the `lines`. It returns one provider request per line in `prepare`: tool `generate_audio`,
   model `text2speech_v2`, `variant: elevenlabs`, `voice_type: preset`, the line's `voice_id`, and the line itself as the
   prompt (no picture style is added to speech). Fallback: `seed_audio`.
5. Narration is part of the `output` wave: estimate it with `voiceover_lines` = the number of lines (with the clips, or
   on its own once they are done) and render each line with `wave_id` and its `item_key` (`vo:1`, `vo:2`...).
   Tell the person "N narration lines on ElevenLabs in voice X", then prepare and submit each line through
   `morpheus_provider_execution` (`get_skill`). Speech is text only: no `inputs`. The voiceover plan carries no
   `association`, so give each line's job its own: `{ role: "audio_track", cid: <the line's dialogue note, or the root
   span>, association_meta: { track: "VO" } }`. It is frozen with the job, so the person approves where the line lands.
6. `collect_provider_job` for each line until it is `ingested`: the service stores the verified audio and links it with
   that association. Never upload a generated line by hand or ask the person to. On an `association_error`, link the
   stored `asset_id` with `link_node_media` and the same association.

## Assembly

1. `get_project_state`: the video stage must be complete. Every block of the cut needs a current, inspected
   `shot_render`; a stale or missing clip blocks assembly. Name the blocks that are missing.
2. The assembly is the clips in cut order, with A1 under them, VO over them, and each clip's own sound unless muted.
3. The cloud service does not stitch or mix video yet. The final film is assembled outside it (the desktop app, an editor,
   or a later Morpheus worker) and uploaded. Say so; never describe timing data, a plan or a receipt as a finished film.
4. Upload the final film and link it with `link_node_media`: `role: "shot_render"` on the root span.
5. Show it, get the person's approval, then `complete_stage` with `stage: "assembly"`, `approved_by_user: true`,
   `evidence.asset_id` = the final film and `expected_stage_version`.
