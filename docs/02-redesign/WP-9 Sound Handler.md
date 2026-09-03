---
aliases: [WP-9, sound, audio handler]
tags: [type/workpackage, area/media, project/morpheus-wire, status/planned]
updated: 2026-09-03
depends_on: "[[WP-7 Economy Consolidation]] Part C (a charge slot for audio), clips rendering healthily"
---
# WP-9 Sound Handler

## Goal

Render the `sound_<picture>` leaf Story Atom already packages, bill it per
second like clips, and mux it into the film export. Nothing in the Studio's
design changes; the Video tab may show an audio badge on clips that carry sound.

## What Story Atom already provides

`pipeline/storyatom/graph_handle.py` builds every `PictureUnit` with
`sound_cid = f"sound_{cid}"` and `sound_prompt` (from the leaf's `prompt` or
`packaged_sound_prompt`) — lines ~487–554. The leaf carries ambience,
dialogue presence and a prompt; wave 8 packages it for film scopes.

## Steps

1. **Provider binding.** `pipeline/handlers/sound_ambience.py` with the
   same shape as `video_clip.py`: a `SoundAmbienceInput(prompt, duration_seconds, picture_id)`,
   a transport to ElevenLabs Sound Generation
   (`POST https://api.elevenlabs.io/v1/sound-generation`, JSON
   `{"text": prompt, "duration_seconds": d, "prompt_influence": 0.3}`,
   header `xi-api-key: settings().elevenlabs_api_key`, response `audio/mpeg`),
   the shared circuit breaker from `core/circuit_breaker.py`, and a
   `MODEL_ROUTES["sound_ambience"]` entry in `pipeline/handlers/models.py`.
   Register `"sound_ambience"` in `HANDLER_REGISTRY` (`pipeline/handlers/__init__.py`).
   Output: `audio/<picture>.mp3` in the project dir.
2. **Duration** = the rendered clip's actual seconds
   (`media/ffmpeg_runner.run_ffprobe`), so ambience matches the delivered
   clip, not the requested one.
3. **Production state.** Extend `pipeline/storyatom/production_state.stamp_artifact`
   kinds with `audio` and add `StoryAtomGraph.stamp_audio(picture_id, *, audio_artifact_id, status, prompt)`
   and `audio_available(picture_id)`; upload with `asset_kind = "audio_clip"`
   (add to `persistence/assets/core.py` kind classification and to the
   worker's `_UNLINK_AFTER_SYNC_KINDS`).
4. **Spend.** `pipeline/ensemble/spend.py`: `MediaStage` gains `"sound"`;
   `pipeline/media/items.py::paid_stages_for_job("video_generation")` returns
   `("clips", "sound")` for film scopes; items = pictures whose clip is
   available and whose `sound_prompt` is non-empty; unit price per second.
   `core/charge_rates.CHARGE_SLOTS` gains `{"slot": "audio_ambience", "label": "Ambience", "unit": "second"}`;
   `core/financials.MODEL_COSTS["elevenlabs/sound-generation"]` gets the
   provider's list price per second at implementation time (do not guess;
   ElevenLabs prices sound generation by character/second credits, convert
   once and record the source URL in the constant's comment).
5. **Renderer.** `pipeline/media/cli.py --render sound` → new
   `pipeline/media/sound_workflow.py::run_sound_generation(project_dir, plan, grant)`
   following `run_clip_generation` exactly: authorized plan required, per-item
   `economy_reserve_media_item` / `economy_settle_media_item`, stamp before
   upload, upload before unlink. `pipeline/ensemble/worker_bridge.py`
   `RENDER_BY_OPERATION["video_generation"]` becomes `("clips", "sound")` for
   film scopes; comics skip it.
6. **Export mux.** In `pipeline/media/export.py::_export_video`, after the
   clip concat produces `video.mp4`: build `ambience.m4a` by concatenating
   each clip's `audio/<picture>.mp3` padded/trimmed to that clip's duration
   (`ffmpeg -i in.mp3 -af apad -t <clip_seconds> …`, then `concat`), then
   `ffmpeg -i video.mp4 -i ambience.m4a -c:v copy -c:a aac -shortest final.mp4`.
   Clips without ambience contribute silence of their duration. Stamp the
   export with `audio_track: true` in production state.
7. **Verifier** (advisory, rule 2): loudness check with `ffmpeg -af ebur128`;
   a clip louder than −14 LUFS integrated is normalized, never failed.
8. **Studio**: `TimelineBar` clip cards read `audio_available` from the
   workspace payload and show the existing badge slot with a speaker glyph;
   no new components.

## Acceptance

- A short-film canary exports an MP4 with an audio stream (`ffprobe` shows
  `codec_type=audio`), one `audio_clip` asset row per clip with a prompt, and
  `morpheuswire_media_item_charges` rows for stage `sound` whose sum matches
  the ledger.
- A comic canary renders no sound items and bills nothing for the stage.
- Re-running `--render sound` on an unchanged project renders nothing
  (`unit_is_current` covers audio).
