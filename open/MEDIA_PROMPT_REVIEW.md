# Media prompt review — live orchid florist

Generated: `2026-08-10T17:42:31.920697+00:00`

**Source:** live SA sandbox `story-atom/sandboxes/orchid-florist-short-test-aa113d1d51` (wave 9 complete).

**Pipeline:** stage1 + stage4 translate → still prompts + clip pack (SA wave-9 export) → sample still via xAI.

Zero-drop audit on this sandbox: **pass** (`scripts/audit_sa_translate_drops.py`).

## Inventory

| Surface | Count | Notes |
|---------|------:|-------|
| Frames (stills) | 92 | SA frame_ → MW frames |
| With cast_blocking | 86 | subjects → blocking |
| With dialogue_ids | 27 | lettered moments |
| With direction view | 92 | rad_/orb_ tokens |
| Video clips (packed) | 83 | Grok ≤10s packs |
| Clips with Dialogue: | 25 | timed window prose |
| Cast (incl. crowds) | 8 | key + crd_ |
| Dialogue rows | 38 | dlg_ + dlgx_ |

## Review findings

| Check | Result |
|-------|--------|
| All frames have shot prose | **PASS** |
| Dialogue table non-empty | **PASS** (38/38) |
| Frame dialogue refs bind | **PASS** |
| Crowds (crd_) on cast | **PASS** (2) |
| Direction tokens preserved | **PASS** (rad_/orb_ as-is) |
| Still prompts omit dialogue lettering | **EXPECTED** — lettering is on video clips |
| Frames with subjects but no blocking | **4** (ambient / empty subjects) |

### Still prompts

Shape:

```text
[hidden instruction]
{media_style prefix}
Shot / Camera / Location / Cast blocking…
```

Spoken lines stay on the **frame node** (`dialogue_ids`) and ride **video** timed windows, not the still body.

### Video prompts

SA `graph/video_prompts.json` loaded: **yes** (4 containers).

| Clip metric | Value |
|-------------|------:|
| Clips | 83 |
| Continuous multi-frame | 8 |
| Max duration_seconds | 6.0 |
| API duration range | 2–6 |

## Sample still prompt (as sent)

### `frame_scene_0001_0002`
- MW frame_id: `frame_beat_scene_0001_01_frame_scene_0001_0002`
- view: `rad_060`
- dialogue_ids: `['dlg_0001']`
- cast_blocking: `[{'cast_id': 'cast_madame_chou', 'age_id': 'age_madame_chou_elder', 'state_id': 'state'}, {'cast_id': 'cast_mei', 'age_id': 'age_mei_adolescent', 'state_id': 'state'}]`

#### Full still prompt

```text
[get a new image existing in the world defined and showcased in the images provided, image1 is the location this story takes place and grounding for camera angles, never generate a gridded image only single still image snapshot of the events described in textual embedded prompt guidance, prompt. (NEVER reproduce multi-panel grid layout from location refs); preserve location identity and canonical cast_state references; respect media_style; place cast from the structured frame blocking and canonical cast references; always get a new angle according to the instruction]
cinematic live action, natural light
Shot: medium, level, rad_060. Mei sits at the writing desk, brush in hand, her back to the camera; Madame Chou stands before her, the folded fan raised, tapping Mei's wrist twice as she speaks; the ink stone and paper on the desk are in the lower foreground.
Camera: level; the fan tapping Mei's wrist
Location: Lu Xian Pavilion — Three-storey house of courtesans on the south bank of the Qinhuai canal. The ground floor holds the main hall with its central square stage flanked by low tables on three sides and a staircase rising to a balcony of private booths on the fourth. The second floor contains sitting rooms and writing desks. The third floor holds private rooms including Mei's, each with a narrow balcony overlooking the
Cast blocking (cast_age_state):
- Madame Chou [age_madame_chou_elder/state]
- Mei [age_mei_adolescent/state]
Where the shot text describes a character's physical appearance and the attached canonical cast references disagree, the references are correct: draw hair, eyes, skin and build from them and treat the shot text as action, framing and mood only.
```

## Live media sample

| Field | Value |
|-------|-------|
| Model | `grok-imagine-image-pro` |
| Frame | `frame_scene_0001_0002` |
| Image | `open/media_samples/frame_scene_0001_0002_still.jpg` |
| Prompt | `open/media_samples/sample_still_prompt.txt` |
| Meta | `open/media_samples/sample_still_meta.json` |
| Prompt chars | 1696 |

Generated from the exact post-translate still assembly (cast ages + SA view token).

## Sample video clip (as sent)

### `clip_frame_beat_scene_0001_01_frame_scene_0001_0002`
- frames: `['frame_beat_scene_0001_01_frame_scene_0001_0002']`
- duration_seconds: **2.0** → API duration **2**
- continuous_pack: False · segments: 1
- source_sa_video_prompt chars: 47104

#### Timed video_prompt (provider body)

```text
0.00–2.00s: Event: Madame Chou stands before Mei at the writing desk, her folded fan raised, tapping Mei's wrist twice as she speaks the line that names her a price. Motion: mov_chr_0001_0001 execution. Staging: Mei sits at the writing desk with her back to the camera, brush still in her right hand; Madame Chou stands directly in front of her, folded fan raised and tapping the inside of Mei's wrist twice; the ink stone and paper lie on the desk in the lower foreground; the door to the corridor is behind Madame Chou at rad_000.; mark=subject=cast_madame_chou; placement=standing before the desk, fan raised; facing=front; looking=down at cast_mei's brush hand; mark=subject=cast_mei; placement=seated at the desk, back to camera, brush in right hand; facing=back; looking=down at the paper on the desk. Focus: the fan tapping Mei's wrist. Camera: medium|level|rad_060 Dialogue: cast_madame_chou: "You are not a girl. You are a price. Do not let the price slip."
```

## All clips summary

| clip_id | #frames | dur | API | continuous | dlg |
|---------|--------:|----:|----:|:----------:|:---:|
| `clip_frame_beat_scene_0001_01_frame_scene_0001_0001` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0001_01_frame_scene_0001_0002` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0001_01_frame_scene_0001_0003` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0001_02_frame_scene_0001_0004` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0001_02_frame_scene_0001_0005_x2` | 2 | 4.0 | 4 | Y | n |
| `clip_frame_beat_scene_0001_03_frame_scene_0001_0007` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0001_03_frame_scene_0001_0008` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0001_04_frame_scene_0001_0009` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0001_04_frame_scene_0001_0010` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0001_04_frame_scene_0001_0011` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0001_04_frame_scene_0001_0012` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0001_05_frame_scene_0001_0013` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0001_05_frame_scene_0001_0014` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0001_05_frame_scene_0001_0015` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0001_06_frame_scene_0001_0016` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0001_06_frame_scene_0001_0017` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0001_06_frame_scene_0001_0018` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0001_07_frame_scene_0001_0019` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0001_07_frame_scene_0001_0020` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0001_07_frame_scene_0001_0021` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0002_01_frame_scene_0002_0001` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0002_01_frame_scene_0002_0002` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0002_02_frame_scene_0002_0003` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0002_02_frame_scene_0002_0004` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0002_02_frame_scene_0002_0005` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0002_03_frame_scene_0002_0006` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0002_03_frame_scene_0002_0007` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0002_04_frame_scene_0002_0008` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0002_04_frame_scene_0002_0009` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0002_04_frame_scene_0002_0010` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0002_05_frame_scene_0002_0011` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0002_05_frame_scene_0002_0012` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0002_05_frame_scene_0002_0013` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0002_05_frame_scene_0002_0014` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0002_06_frame_scene_0002_0015` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0002_06_frame_scene_0002_0016` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0002_07_frame_scene_0002_0017` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0002_07_frame_scene_0002_0018` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0002_07_frame_scene_0002_0019` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0002_08_frame_scene_0002_0020` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0002_08_frame_scene_0002_0021` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0002_09_frame_scene_0002_0022` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0002_09_frame_scene_0002_0023` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0002_10_frame_scene_0002_0024` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0002_10_frame_scene_0002_0025` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0002_10_frame_scene_0002_0026` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0002_11_frame_scene_0002_0027_x2` | 2 | 4.0 | 4 | Y | n |
| `clip_frame_beat_scene_0003_01_frame_scene_0003_0001` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0003_01_frame_scene_0003_0002` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0003_02_frame_scene_0003_0003_x2` | 2 | 4.0 | 4 | Y | n |
| `clip_frame_beat_scene_0003_03_frame_scene_0003_0005` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0003_04_frame_scene_0003_0006` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0003_04_frame_scene_0003_0007` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0003_04_frame_scene_0003_0008` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0003_05_frame_scene_0003_0009` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0003_05_frame_scene_0003_0010` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0003_06_frame_scene_0003_0011` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0003_06_frame_scene_0003_0012` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0003_06_frame_scene_0003_0013_x2` | 2 | 4.0 | 4 | Y | n |
| `clip_frame_beat_scene_0003_07_frame_scene_0003_0015` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0003_07_frame_scene_0003_0016` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0003_08_frame_scene_0003_0017_x2` | 2 | 4.0 | 4 | Y | Y |
| `clip_frame_beat_scene_0003_09_frame_scene_0003_0019_x2` | 2 | 4.0 | 4 | Y | Y |
| `clip_frame_beat_scene_0003_10_frame_scene_0003_0021` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0003_10_frame_scene_0003_0022` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0003_11_frame_scene_0003_0023` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0004_01_frame_scene_0004_0001` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0004_01_frame_scene_0004_0002` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0004_02_frame_scene_0004_0003` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0004_02_frame_scene_0004_0004` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0004_03_frame_scene_0004_0005` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0004_03_frame_scene_0004_0006` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0004_04_frame_scene_0004_0007` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0004_04_frame_scene_0004_0008` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0004_05_frame_scene_0004_0009` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0004_05_frame_scene_0004_0010` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0004_05_frame_scene_0004_0011` | 1 | 2.0 | 2 | n | Y |
| `clip_frame_beat_scene_0004_06_frame_scene_0004_0012` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0004_07_frame_scene_0004_0013_x2` | 2 | 4.0 | 4 | Y | Y |
| `clip_frame_beat_scene_0004_08_frame_scene_0004_0015_x3` | 3 | 6.0 | 6 | Y | Y |
| `clip_frame_beat_scene_0004_11_frame_scene_0004_0018` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0004_11_frame_scene_0004_0019` | 1 | 2.0 | 2 | n | n |
| `clip_frame_beat_scene_0004_11_frame_scene_0004_0020` | 1 | 2.0 | 2 | n | n |

## Full-run media cost surface

- **92** still image calls (frame produce)
- **83** video R2V calls (≤10s each)

This report pre-flights those bodies. One live still was generated; full video batch not spent.

## Pass / fail

| Gate | Status |
|------|--------|
| Still prompt assembly | **PASS** |
| Clip prompt packing | **PASS** |
| Zero-drop translate | **PASS** |
| Live sample still | **PASS** (`frame_scene_0001_0002_still.jpg`) |

---
*Related: `open/VIDEO_CLIP_AS_SENT.md`, `scripts/audit_sa_translate_drops.py`.*
