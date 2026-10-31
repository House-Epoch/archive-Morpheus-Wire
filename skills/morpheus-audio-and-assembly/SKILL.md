---
name: morpheus-audio-and-assembly
description: Make the creator's song the A1 pacing track of a workspace, choose which clips keep their own sound, make voiceover from an approved script through APPROVE, and assemble the workspace's clips into the delivered film.
---

# Audio and assembly

A workspace's film has three sound layers: each clip's native sound (what is on screen, and the dialogue), the master
song (track A1) and the voiceover (track VO). This skill sets the last two and assembles the workspace. Audio applies to
video outputs only; a comic or a still output has none.

## Master song (A1)

Use when the piece has a song (a music video, a trailer cut to music). Set it early, because the song is the pacing
spine.

1. Import the person's MP3, WAV or OGG recording with `import_audio`, using the actual host upload interface and the owned
   project/workspace. Its ready receipt measures duration and returns the media ID. The service cannot read a host-local path;
   pass a path only when the host parameter explicitly accepts one. Otherwise pass the actual uploaded-file object.
2. Use known tempo and meter: `bpm` and `beats_per_bar`. Never guess either. When unknown, omit both and set A1 with
   `timing_status: tempo_required`; obtain them before claiming bar-aligned pacing. Do not silently impose 120 BPM or 4 beats.
3. `set_master_audio` with `project_id`, `workspace_id`, `media_id`, `duration_sec`, `bpm`, `beats_per_bar` and an
   `idempotency_key`. It keeps the song as the workspace's A1 with bar-aligned blocks of about 30 seconds and links it to
   the workspace node as its `audio_track` (handed to Story Atom).
4. Read `get_workspace_audio` to verify the saved recording and timing. A proposed lyric treatment is not a verified transcript.

## Which clips keep their own sound

By default every clip plays its native sound under the music and voiceover. When a clip should play silent under the
song (a montage, a performance cut to the track), `set_clip_audio` with `project_id`, `workspace_id`, `muted` = those
clips' media ids and an `idempotency_key`. An empty list unmutes all. It is an edit choice; nothing re-renders.

## Voiceover (VO)

Use only when the piece needs narration or off-screen speech.

1. Write the script with the person from the graph (narration they approve, or dialogue marked off screen). The approved
   script is the only source; never invent lines.
2. Each line is one item on the `voiceover` route: Higgsfield `text2speech_v2` with the ElevenLabs engine
   (`variant: "elevenlabs"`), a preset voice the person picked (`list_voices`), 0.15 credits a line.
3. `request_wave_approval` with `wave: "output"` freezes the lines Story Atom marks as required; show them. Nothing is paid until the person approves the frozen wave (button or contextual chat/voice confirmation), or the agent approves it when the person delegated that in chat. Then prepare each line with
   `prepare_provider_job` (`route: "voiceover"`, the line as the prompt, `association`: `role: "voiceover"`, the time
   point or workspace node it belongs to), as `morpheus_provider_execution` describes.

## Assembly

Assembly is a Morpheus Wire code job, not a prompt: the workspace's kept clips in cut order, A1 under them, VO over them,
each clip's sound unless muted. The editor stitches and renders only; it never edits motion graphics, and every material
stays downloadable at any time.

`start_assembly` with `project_id`, `workspace_id`, `clips` = the kept clips' media ids in cut order, `voiceovers` =
`[{media_id, at_seconds}]` for the approved lines, `frame` (16:9, 9:16 or 1:1, the workspace output) and an
`idempotency_key`. It freezes A1 and muted clips, returns a durable running receipt, renders one MP4 on the service and links it
to the workspace (role `assembly`). Follow `read_assembly` with the same project, workspace and key until ready, then deliver
the returned media ID. On a lost response read this receipt before retrying. Only failed/interrupted receipts permit the
returned same-key retry. A busy service has not queued a render; retry after the current render finishes. Inputs are bounded
to 128 MiB and a render has a four-minute execution limit. It is not paid. If it fails, say so plainly and offer the
clips, song and voiceover lines as downloads (`get_media_delivery`, clean copies).

## Done

Audio is done when A1 (if any) is set, the muted clips are chosen, and every approved voiceover line is stored and linked.
The film is delivered when the assembled file is stored and offered for download; it is never final, the editor can
always reopen it.

## Never

- Never force music or narration into a silent or comic output.
- Never generate a voice line that the person did not approve in the script.
- Never present a plan or a receipt as audio.


## Saved-wave approval options

The person approves a frozen saved wave by default, with the existing APPROVE button or by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech or widget proof. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Widget approval remains available; single-job chat confirmation is unsupported—use a properly prepared saved wave where applicable. If the person told you in chat that you may approve on their behalf, you may call action `approve` with delegated_in_chat:true yourself for that frozen wave; nothing about the delegation is stored, and every approval returns the price and items. The person can withdraw this any time in chat; then go back to present and confirm.
