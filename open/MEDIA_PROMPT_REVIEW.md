# Media prompt review — live orchid florist

Generated: 2026-08-10T17:40:21.274291+00:00
Source sandbox: C:\Users\thriv\Documents\Project Box\0.creation engine\story-atom\sandboxes\orchid-florist-short-test-aa113d1d51 (Story Atom wave 9 complete, live)
Translate: stage1 + stage4 on worktree tip; zero-drop audit clean before this report.

## Inventory

| Surface | Count | Notes |
|---------|------:|-------|
| Frames (stills) | 92 | SA frame_ = MW frames |
| With cast_blocking | 86 | subjects → blocking |
| With dialogue_ids | 27 | lettered moments |
| With direction view | 92 | rad_/orb_ tokens |
| Video clips (packed) | 83 | Grok ≤10s packs |
| Clips with Dialogue: | 25 | timed window prose |
| Cast (incl. crowds) | 8 | key + crd_ |
| Dialogue rows | 38 | dlg_ + dlgx_ |

## Review findings

- dialogue_ids_on_frame_not_in_still_prompt: **27** frames
- visible_without_blocking: **4** frames

### Still prompts (frame generation)

Each still is assembled as:
`
[hidden instruction]
{media_style prefix}
Shot / Camera / Location / Cast blocking…
`

**Pass:** shot prose present on all frames; cast_blocking when subjects authored;
direction token kept on uthored_camera (not rewritten to compass for rad_/orb_).

**Note:** Still prompts intentionally do **not** embed full dialogue lettering —
spoken lines ride the **video clip** timed windows (and comic page maps). Frame
dialogue_ids remain on the node for export / lip-sync / page maps.

### Video prompts (clip generation)

Packed via pack_frames_into_clips with SA wave-9 export when present.
SA video_prompts export loaded: **True** (4 containers).

| Clip metric | Value |
|-------------|------:|
| Clips | 83 |
| Continuous multi-frame | 8 |
| Max duration_seconds | 6.0 |
| API duration range | 2–6 |

No clip packing flags.

## Sample still prompt (as sent)

### frame_beat_scene_0001_01_frame_scene_0001_0002
- source: frame_scene_0001_0002
- view: rad_060
- dialogue_ids: ['dlg_0001']
- cast_blocking: [{'cast_id': 'cast_madame_chou', 'age_id': 'age_madame_chou_elder', 'state_id': 'state'}, {'cast_id': 'cast_mei', 'age_id': 'age_mei_adolescent', 'state_id': 'state'}]

#### Full still prompt
`	ext
[get a new image existing in the world defined and showcased in the images provided, image1 is the location this story takes place and grounding for camera angles, never generate a gridded image only single still image snapshot of the events described in textual embedded prompt guidance, prompt. (NEVER reproduce multi-panel grid layout from location refs); preserve location identity and canonical cast_state references; respect media_style; place cast from the structured frame blocking and canonical cast references; always get a new angle according to the instruction]
cinematic live action, natural light
Shot: medium, level, rad_060. Mei sits at the writing desk, brush in hand, her back to the camera; Madame Chou stands before her, the folded fan raised, tapping Mei's wrist twice as she speaks; the ink stone and paper on the desk are in the lower foreground.
Camera: level; the fan tapping Mei's wrist
Location: Lu Xian Pavilion — Three-storey house of courtesans on the south bank of the Qinhuai canal. The ground floor holds the main hall with its central square stage flanked by low tables on three sides and a staircase rising to a balcony of private booths on the fo
Cast blocking (cast_age_state):
- Madame Chou [age_madame_chou_elder/state]
- Mei [age_mei_adolescent/state]
Where the shot text describes a character's physical appearance and the attached canonical cast references disagree, the references are correct: draw hair, eyes, skin and build from them and treat the shot text as action, framing and mood only.
`

#### Packet sheet body
`	ext
FRAME frame_beat_scene_0001_01_frame_scene_0001_0002
event=evt_beat_scene_0001_0001_0002
beat=beat_scene_0001_01
scene=scene_0001
SHOT: medium, level, rad_060. Mei sits at the writing desk, brush in hand, her back to the camera; Madame Chou stands before her, the folded fan raised, tapping Mei's wrist twice as she speaks; the ink stone and paper on the desk are in the lower foreground.
ANGLE: level
FOCUS: the fan tapping Mei's wrist
CAST Madame Chou age=age_madame_chou_elder state=state depth= facing= pose= action= look=
CAST Mei age=age_mei_adolescent state=state depth= facing= pose= action= look=
`

## Sample video clip (as sent)

### clip_frame_beat_scene_0001_01_frame_scene_0001_0002
- frames: ['frame_beat_scene_0001_01_frame_scene_0001_0002']
- duration_seconds: **2.0** → API duration **2**
- continuous_pack: False · segments: 1
- source_sa_video_prompt chars: 47104

#### Timed video_prompt (provider body)
`	ext
0.00–2.00s: Event: Madame Chou stands before Mei at the writing desk, her folded fan raised, tapping Mei's wrist twice as she speaks the line that names her a price. Motion: mov_chr_0001_0001 execution. Staging: Mei sits at the writing desk with her back to the camera, brush still in her right hand; Madame Chou stands directly in front of her, folded fan raised and tapping the inside of Mei's wrist twice; the ink stone and paper lie on the desk in the lower foreground; the door to the corridor is behind Madame Chou at rad_000.; mark=subject=cast_madame_chou; placement=standing before the desk, fan raised; facing=front; looking=down at cast_mei's brush hand; mark=subject=cast_mei; placement=seated at the desk, back to camera, brush in right hand; facing=back; looking=down at the paper on the desk. Focus: the fan tapping Mei's wrist. Camera: medium|level|rad_060 Dialogue: cast_madame_chou: "You are not a girl. You are a price. Do not let the price slip."
`

## All clips summary

| clip_id | frames | dur | API | continuous | dlg |
|---------|-------:|----:|----:|:----------:|:---:|
| clip_frame_beat_scene_0001_01_frame_scene_0001_0001 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0001_01_frame_scene_0001_0002 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0001_01_frame_scene_0001_0003 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0001_02_frame_scene_0001_0004 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0001_02_frame_scene_0001_0005_x2 | 2 | 4.0 | 4 | Y | n |
| clip_frame_beat_scene_0001_03_frame_scene_0001_0007 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0001_03_frame_scene_0001_0008 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0001_04_frame_scene_0001_0009 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0001_04_frame_scene_0001_0010 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0001_04_frame_scene_0001_0011 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0001_04_frame_scene_0001_0012 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0001_05_frame_scene_0001_0013 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0001_05_frame_scene_0001_0014 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0001_05_frame_scene_0001_0015 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0001_06_frame_scene_0001_0016 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0001_06_frame_scene_0001_0017 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0001_06_frame_scene_0001_0018 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0001_07_frame_scene_0001_0019 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0001_07_frame_scene_0001_0020 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0001_07_frame_scene_0001_0021 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0002_01_frame_scene_0002_0001 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0002_01_frame_scene_0002_0002 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0002_02_frame_scene_0002_0003 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0002_02_frame_scene_0002_0004 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0002_02_frame_scene_0002_0005 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0002_03_frame_scene_0002_0006 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0002_03_frame_scene_0002_0007 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0002_04_frame_scene_0002_0008 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0002_04_frame_scene_0002_0009 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0002_04_frame_scene_0002_0010 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0002_05_frame_scene_0002_0011 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0002_05_frame_scene_0002_0012 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0002_05_frame_scene_0002_0013 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0002_05_frame_scene_0002_0014 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0002_06_frame_scene_0002_0015 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0002_06_frame_scene_0002_0016 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0002_07_frame_scene_0002_0017 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0002_07_frame_scene_0002_0018 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0002_07_frame_scene_0002_0019 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0002_08_frame_scene_0002_0020 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0002_08_frame_scene_0002_0021 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0002_09_frame_scene_0002_0022 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0002_09_frame_scene_0002_0023 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0002_10_frame_scene_0002_0024 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0002_10_frame_scene_0002_0025 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0002_10_frame_scene_0002_0026 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0002_11_frame_scene_0002_0027_x2 | 2 | 4.0 | 4 | Y | n |
| clip_frame_beat_scene_0003_01_frame_scene_0003_0001 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0003_01_frame_scene_0003_0002 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0003_02_frame_scene_0003_0003_x2 | 2 | 4.0 | 4 | Y | n |
| clip_frame_beat_scene_0003_03_frame_scene_0003_0005 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0003_04_frame_scene_0003_0006 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0003_04_frame_scene_0003_0007 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0003_04_frame_scene_0003_0008 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0003_05_frame_scene_0003_0009 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0003_05_frame_scene_0003_0010 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0003_06_frame_scene_0003_0011 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0003_06_frame_scene_0003_0012 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0003_06_frame_scene_0003_0013_x2 | 2 | 4.0 | 4 | Y | n |
| clip_frame_beat_scene_0003_07_frame_scene_0003_0015 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0003_07_frame_scene_0003_0016 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0003_08_frame_scene_0003_0017_x2 | 2 | 4.0 | 4 | Y | Y |
| clip_frame_beat_scene_0003_09_frame_scene_0003_0019_x2 | 2 | 4.0 | 4 | Y | Y |
| clip_frame_beat_scene_0003_10_frame_scene_0003_0021 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0003_10_frame_scene_0003_0022 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0003_11_frame_scene_0003_0023 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0004_01_frame_scene_0004_0001 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0004_01_frame_scene_0004_0002 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0004_02_frame_scene_0004_0003 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0004_02_frame_scene_0004_0004 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0004_03_frame_scene_0004_0005 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0004_03_frame_scene_0004_0006 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0004_04_frame_scene_0004_0007 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0004_04_frame_scene_0004_0008 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0004_05_frame_scene_0004_0009 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0004_05_frame_scene_0004_0010 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0004_05_frame_scene_0004_0011 | 1 | 2.0 | 2 | n | Y |
| clip_frame_beat_scene_0004_06_frame_scene_0004_0012 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0004_07_frame_scene_0004_0013_x2 | 2 | 4.0 | 4 | Y | Y |
| clip_frame_beat_scene_0004_08_frame_scene_0004_0015_x3 | 3 | 6.0 | 6 | Y | Y |
| clip_frame_beat_scene_0004_11_frame_scene_0004_0018 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0004_11_frame_scene_0004_0019 | 1 | 2.0 | 2 | n | n |
| clip_frame_beat_scene_0004_11_frame_scene_0004_0020 | 1 | 2.0 | 2 | n | n |

## Frame prompt gallery (first 12)

### frame_scene_0001_0001
view=rad_240 · blocking=0 · dlg=[]

`	ext
cinematic live action, natural light
Shot: wide, level, rad_240. The canal stretches across the lower third, dark and still; the Lu Xian Pavilion rises on the left, its third-floor balcony with peony lattice visible above the water; the flower shop's low tile roof and shutter counter sit across the lane on the right; lanterns glow along the water's edge, the red of the pavilion's lanterns deeper than the rest.
Camera: level; the deep red of the pavilion lanterns against the dark water
Location: Lu Xian Pavilion — Three-storey house of courtesans on the south bank of the Qinhuai canal. The ground floor holds the main hall with its central square stage flanked by low tables on three sides and a staircase rising to a balcony of private booths on the fo
Where the shot text describes a character's physical appearance and the attached canonical cast references disagree, the references are correct: draw hair, eyes, skin and build from them and treat the shot text as action, framing and mood only.
`

### frame_scene_0001_0002
view=rad_060 · blocking=2 · dlg=['dlg_0001']

`	ext
cinematic live action, natural light
Shot: medium, level, rad_060. Mei sits at the writing desk, brush in hand, her back to the camera; Madame Chou stands before her, the folded fan raised, tapping Mei's wrist twice as she speaks; the ink stone and paper on the desk are in the lower foreground.
Camera: level; the fan tapping Mei's wrist
Location: Lu Xian Pavilion — Three-storey house of courtesans on the south bank of the Qinhuai canal. The ground floor holds the main hall with its central square stage flanked by low tables on three sides and a staircase rising to a balcony of private booths on the fo
Cast blocking (cast_age_state):
- Madame Chou [age_madame_chou_elder/state]
- Mei [age_mei_adolescent/state]
Where the shot text describes a character's physical appearance and the attached canonical cast references disagree, the references are correct: draw hair, eyes, skin and build from them and treat the shot text as action, framing and mood only.
`

### frame_scene_0001_0003
view=rad_120 · blocking=1 · dlg=[]

`	ext
cinematic live action, natural light
Shot: close, level, rad_120. Mei's hand holding the brush, still as the fan lifts away; the paper with the copied characters fills the lower frame; her face is out of frame above.
Camera: level; the brush hand, perfectly still
Location: Lu Xian Pavilion — Three-storey house of courtesans on the south bank of the Qinhuai canal. The ground floor holds the main hall with its central square stage flanked by low tables on three sides and a staircase rising to a balcony of private booths on the fo
Cast blocking (cast_age_state):
- Mei [age_mei_adolescent/state]
Where the shot text describes a character's physical appearance and the attached canonical cast references disagree, the references are correct: draw hair, eyes, skin and build from them and treat the shot text as action, framing and mood only.
`

### frame_scene_0001_0004
view=orb_000 · blocking=1 · dlg=[]

`	ext
cinematic live action, natural light
Shot: full, level, orb_000. Madame Chou stands in the main hall, her high coiled hair and kingfisher pins catching the light; the empty stage and curtained booths behind her; the frame is static, a formal announcement.
Camera: level; Madame Chou's face as she announces the date
Location: Lu Xian Pavilion — Three-storey house of courtesans on the south bank of the Qinhuai canal. The ground floor holds the main hall with its central square stage flanked by low tables on three sides and a staircase rising to a balcony of private booths on the fo
Cast blocking (cast_age_state):
- Madame Chou [age_madame_chou_elder/state]
Where the shot text describes a character's physical appearance and the attached canonical cast references disagree, the references are correct: draw hair, eyes, skin and build from them and treat the shot text as action, framing and mood only.
`

### frame_scene_0001_0005
view=orb_000 · blocking=1 · dlg=[]

`	ext
cinematic live action, natural light
Shot: medium, level, orb_000. Min Zhu in dark robes with rings on every finger, standing in the pavilion's lantern light; the heavy face and close-set eyes are in sharp focus; the background blurs into shadow.
Camera: level; Min Zhu's rings and the weight of his gaze
Location: Lu Xian Pavilion — Three-storey house of courtesans on the south bank of the Qinhuai canal. The ground floor holds the main hall with its central square stage flanked by low tables on three sides and a staircase rising to a balcony of private booths on the fo
Cast blocking (cast_age_state):
- Min Zhu [age_min_zhu_adult/state]
Where the shot text describes a character's physical appearance and the attached canonical cast references disagree, the references are correct: draw hair, eyes, skin and build from them and treat the shot text as action, framing and mood only.
`

### frame_scene_0001_0006
view=orb_000 · blocking=1 · dlg=[]

`	ext
cinematic live action, natural light
Shot: medium, level, orb_000. Commander Zhao in iron-grey, standing with his hand on his sabre; his face is hard and unmoving; the frame is squared and still, the weight of command evident.
Camera: level; the commander's hand on the sabre
Location: Lu Xian Pavilion — Three-storey house of courtesans on the south bank of the Qinhuai canal. The ground floor holds the main hall with its central square stage flanked by low tables on three sides and a staircase rising to a balcony of private booths on the fo
Cast blocking (cast_age_state):
- Commander Zhao [age_commander_zhao_adult/state]
Where the shot text describes a character's physical appearance and the attached canonical cast references disagree, the references are correct: draw hair, eyes, skin and build from them and treat the shot text as action, framing and mood only.
`

### frame_scene_0001_0007
view=rad_240 · blocking=1 · dlg=[]

`	ext
cinematic live action, natural light
Shot: wide, level, rad_240. From the balcony, the lane below and the flower shop across; the plain board reading Lín — fresh flowers above the shutter counter; Mei's figure is a small silhouette at the railing, her chin on the lattice.
Camera: level; the flower shop sign across the lane
Location: Lu Xian Pavilion — Three-storey house of courtesans on the south bank of the Qinhuai canal. The ground floor holds the main hall with its central square stage flanked by low tables on three sides and a staircase rising to a balcony of private booths on the fo
Cast blocking (cast_age_state):
- Mei [age_mei_adolescent/state]
Where the shot text describes a character's physical appearance and the attached canonical cast references disagree, the references are correct: draw hair, eyes, skin and build from them and treat the shot text as action, framing and mood only.
`

### frame_scene_0001_0008
view=rad_000 · blocking=1 · dlg=[]

`	ext
cinematic live action, natural light
Shot: medium, level, rad_000. Lin stands at the inner sill, both hands under a clay pot, shifting it a finger's width; the four pots are aligned along the sill; the open counter and lane are visible beyond.
Camera: level; Lin's hands lifting the pot
Location: Lu Xian Pavilion — Three-storey house of courtesans on the south bank of the Qinhuai canal. The ground floor holds the main hall with its central square stage flanked by low tables on three sides and a staircase rising to a balcony of private booths on the fo
Cast blocking (cast_age_state):
- Lin [age_lin_adult/state]
Props:
- orchid pot [state]
Where the shot text describes a character's physical appearance and the attached canonical cast references disagree, the references are correct: draw hair, eyes, skin and build from them and treat the shot text as action, framing and mood only.
`

### frame_scene_0001_0009
view=rad_240 · blocking=1 · dlg=[]

`	ext
cinematic live action, natural light
Shot: full, level, rad_240. Mei sits at the railing, knees folded, chin resting on the lattice; the flower shop is in the middle distance; the afternoon light is even and diffused.
Camera: level; Mei's stillness as she watches
Location: Lu Xian Pavilion — Three-storey house of courtesans on the south bank of the Qinhuai canal. The ground floor holds the main hall with its central square stage flanked by low tables on three sides and a staircase rising to a balcony of private booths on the fo
Cast blocking (cast_age_state):
- Mei [age_mei_adolescent/state]
Where the shot text describes a character's physical appearance and the attached canonical cast references disagree, the references are correct: draw hair, eyes, skin and build from them and treat the shot text as action, framing and mood only.
`

### frame_scene_0001_0010
view=rad_180 · blocking=1 · dlg=[]

`	ext
cinematic live action, natural light
Shot: close, level, rad_180. Close on Lin's hand, two fingers on the clay rim of the pot, sliding it a finger's width south; the pot's bud is in the upper frame; the rest of the shop blurs behind.
Camera: level; the two fingers and the exact movement
Location: Lu Xian Pavilion — Three-storey house of courtesans on the south bank of the Qinhuai canal. The ground floor holds the main hall with its central square stage flanked by low tables on three sides and a staircase rising to a balcony of private booths on the fo
Cast blocking (cast_age_state):
- Lin [age_lin_adult/state]
Props:
- orchid pot [state]
Where the shot text describes a character's physical appearance and the attached canonical cast references disagree, the references are correct: draw hair, eyes, skin and build from them and treat the shot text as action, framing and mood only.
`

### frame_scene_0001_0011
view=rad_180 · blocking=1 · dlg=[]

`	ext
cinematic live action, natural light
Shot: medium, level, rad_180. Lin stands motionless in front of the pot, hands at his sides, looking at the plant; the pot is now in its new position; the stillness is the focus.
Camera: level; Lin's face as he looks at the orchid
Location: Lu Xian Pavilion — Three-storey house of courtesans on the south bank of the Qinhuai canal. The ground floor holds the main hall with its central square stage flanked by low tables on three sides and a staircase rising to a balcony of private booths on the fo
Cast blocking (cast_age_state):
- Lin [age_lin_adult/state]
Props:
- orchid pot [state]
Where the shot text describes a character's physical appearance and the attached canonical cast references disagree, the references are correct: draw hair, eyes, skin and build from them and treat the shot text as action, framing and mood only.
`

### frame_scene_0001_0012
view=rad_240 · blocking=1 · dlg=[]

`	ext
cinematic live action, natural light
Shot: close, level, rad_240. Close on Mei's face, chin on the lattice, eyes fixed on the shop across the lane; the lattice bars cut across the foreground; her expression is thoughtful, almost sad.
Camera: level; Mei's eyes, watching without being seen
Location: Lu Xian Pavilion — Three-storey house of courtesans on the south bank of the Qinhuai canal. The ground floor holds the main hall with its central square stage flanked by low tables on three sides and a staircase rising to a balcony of private booths on the fo
Cast blocking (cast_age_state):
- Mei [age_mei_adolescent/state]
Where the shot text describes a character's physical appearance and the attached canonical cast references disagree, the references are correct: draw hair, eyes, skin and build from them and treat the shot text as action, framing and mood only.
`

## Media generation sample

### Live still (provider)

- **Model:** grok-imagine-image-pro (xAI /v1/images/generations)
- **Frame:** rame_scene_0001_0002 (Madame Chou + Mei, view 
ad_060, dialogue dlg_0001)
- **Prompt file:** open/media_samples/sample_still_prompt.txt (1696 chars, full still assembly)
- **Output:** open/media_samples/frame_scene_0001_0002_still.jpg
- **Meta:** open/media_samples/sample_still_meta.json

The still was generated from the **exact** ssemble_storyatom_shot_prompt body after stage1+stage4 translate of the live orchid sandbox — cast_blocking ages present, SA direction token preserved, shot prose from SA composition.

### Video clips

Clip bodies are packed (83 clips, all ≤10s). A full R2V pass was **not** spent in this report (cost × 83). The as-sent timed prompts for a representative dialogue clip are in this file under **Sample video clip**; full clip table lists every pack unit and API duration.

To generate one clip later: take a clip_* row's ideo_prompt + hero frame image + pi_duration into VideoClipHandler / xAI R2V.

## Pass / fail

- Still prompt assembly: **PASS**
- Clip prompt packing: **PASS**
- Dialogue table non-empty: **PASS**

---
*End of media prompt review.*
