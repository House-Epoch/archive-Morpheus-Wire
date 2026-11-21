# ScreenWire AI — Layer 2 CLI Skills

All scripts are standalone Python CLIs using `argparse` and `httpx`. Each outputs `SUCCESS: ...` or `ERROR: ...` to stdout. HTTP calls target `localhost:8000`. Project-relative paths are resolved against `$PROJECT_DIR` (default: `test_project/sw_test001_greenhouse-letter`).

---

## 1. sw_read_manifest

No arguments. GETs `/api/project/current` and prints a condensed summary: project name, status, phase statuses, cast/location/prop/frame counts, and frame status breakdown.

```
./sw_read_manifest
```

---

## 2. sw_queue_update

Writes a manifest micro-update JSON to `{PROJECT_DIR}/dispatch/manifest_queue/micro-update_{epoch_ms}.json`. No HTTP call.

```
./sw_queue_update --payload '{"key": "value"}'
```

| Arg | Required | Description |
|---|---|---|
| `--payload` | yes | JSON string (markdown fences stripped automatically) |

---

## 3. sw_update_state

Reads `logs/{agent}/state.json`, merges new fields, writes back (creates if missing).

```
./sw_update_state --agent voice_director --status done --sub-phase casting
```

| Arg | Required | Description |
|---|---|---|
| `--agent` | yes | Agent ID |
| `--status` | yes | New status value |
| `--sub-phase` | no | Optional sub-phase string |
| `--file` | no | Override output path |

---

## 4. sw_generate_image

POSTs to `/internal/generate-image`.

```
./sw_generate_image --prompt "A greenhouse at golden hour" --out assets/frames/frame_01.png
```

| Arg | Required | Default | Description |
|---|---|---|---|
| `--prompt` | yes | — | Generation prompt |
| `--out` | yes | — | Output path (relative or absolute) |
| `--size` | no | `landscape_16_9` | Image size preset |
| `--steps` | no | `28` | Inference steps |
| `--guidance` | no | `3.5` | Guidance scale |

---

## 5. sw_generate_tts

POSTs to `/internal/generate-tts`.

```
./sw_generate_tts --voice-id abc123 --text "Hello world" --out audio/vo_line1.mp3
```

| Arg | Required | Default | Description |
|---|---|---|---|
| `--voice-id` | yes | — | ElevenLabs voice ID |
| `--text` | yes | — | Text to synthesize |
| `--out` | yes | — | Output path (relative or absolute) |
| `--model` | no | `eleven_v3` | TTS model ID |
| `--stability` | no | `0.5` | Voice stability |
| `--similarity` | no | `0.75` | Similarity boost |

---

## 6. sw_generate_video

POSTs to `/internal/generate-video`. Maps `p-video` → `prunaai/p-video`, `grok-video` → `xai/grok-imagine-video`.

```
./sw_generate_video --api p-video --image assets/frame_01.png --prompt "slow pan" --out render/clip_01.mp4
```

| Arg | Required | Description |
|---|---|---|
| `--api` | yes | `p-video` or `grok-video` |
| `--image` | yes | Input image path (relative or absolute) |
| `--prompt` | yes | Video generation prompt |
| `--out` | yes | Output path (relative or absolute) |
| `--audio` | no | Optional audio file path |
| `--duration` | no | Optional duration in seconds (int) |

---

## 7. sw_design_voice

POSTs to `/internal/design-voice`. Decodes base64 preview audio and saves MP3 files to `{PROJECT_DIR}/logs/voice_director/previews/`.

```
./sw_design_voice --description "warm, calm narrator" --text "The letter arrived on a Tuesday."
```

| Arg | Required | Default | Description |
|---|---|---|---|
| `--description` | yes | — | Voice description |
| `--text` | yes | — | Preview text |
| `--guidance` | no | `5` | Guidance scale |

---

## 8. sw_save_voice

POSTs to `/internal/save-voice` to permanently save a designed voice. Prints the permanent `voice_id`.

```
./sw_save_voice --name "Narrator" --description "warm narrator" --generated-voice-id tmp_abc123
```

| Arg | Required | Description |
|---|---|---|
| `--name` | yes | Voice name |
| `--description` | yes | Voice description |
| `--generated-voice-id` | yes | Temporary voice ID from sw_design_voice |
| `--labels` | no | Optional JSON string of labels |

---

## 9. sw_generate_dialogue

POSTs to `/internal/generate-dialogue`. Saves audio and writes a `{stem}_segments.json` alongside it.

```
./sw_generate_dialogue --inputs '[{"text":"Hello","voice_id":"abc"},{"text":"Hi","voice_id":"xyz"}]' --out audio/dialogue.mp3
```

| Arg | Required | Default | Description |
|---|---|---|---|
| `--inputs` | yes | — | JSON array of `{text, voice_id}` objects |
| `--out` | yes | — | Output audio path (relative or absolute) |
| `--stability` | no | `0.5` | Voice stability |

---

## 10. skill_slice_audio

Slices a time segment from an audio file using `ffmpeg`.

```
./skill_slice_audio --input audio/full.mp3 --start 2.5 --end 8.0 --out audio/slice.mp3
```

| Arg | Required | Description |
|---|---|---|
| `--input` | yes | Input audio file |
| `--start` | yes | Start time (seconds, float) |
| `--end` | yes | End time (seconds, float) |
| `--out` | yes | Output file |

---

## 11. skill_generate_silence

Generates a silent MP3 of a given duration using `ffmpeg`.

```
./skill_generate_silence --duration 2.0 --out audio/pause.mp3
```

| Arg | Required | Description |
|---|---|---|
| `--duration` | yes | Duration in seconds (float) |
| `--out` | yes | Output file |

---

## 12. skill_extract_last_frame

Extracts the last frame of a video as an image using `ffmpeg`.

```
./skill_extract_last_frame --video render/clip_01.mp4 --out assets/last_frame.png
```

| Arg | Required | Description |
|---|---|---|
| `--video` | yes | Input video file |
| `--out` | yes | Output image file |

---

## 13. skill_verify_media

Runs `ffprobe` on a media file and prints formatted metadata (duration, size, bitrate, codec, dimensions, framerate).

```
./skill_verify_media --file render/clip_01.mp4
```

| Arg | Required | Description |
|---|---|---|
| `--file` | yes | Media file to inspect |
