# Video clip ship shape (Grok Imagine 1.5)

Provider max per request: **10s**. Continuous frames pack until the next cut or the budget is full.

## Division of labour

| Layer | Owns |
|-------|------|
| Story Atom wave 9 `video_prompt` | Motion, events, continuous camera groups, dlg ids (machine grammar on `video_` leaves + `graph/video_prompts.json`) |
| MW `VideoClipNode` | One Grok call: duration ≤10s, segments, refs, as-sent timed prose |

Do **not** send a scene-long 18s SA brief as one generation. Split into N clips.

## Wave-9 deeper handoff

1. MW runs wave 9 on **produce / video clips**, then packages so `story_atom/<project_id>/graph/video_prompts.json` is project-relative (web-safe).
2. Clip pack **parses** that export: per-frame `t=…` windows with **event** + **motion** (and movement phases when present).
3. As-sent stamps prefer SA prose over still `image_prompt` rehash. When phases exist, subdivide the frame window:

```text
0.00–0.67s: Anticipation: …. Event: ….
0.67–1.33s: Execution: ….
1.33–2.00s: Aftermath: ….
2.00–4.00s: Event: …. Motion: …. Dialogue: Speaker: "line"
```

4. Raw SA brief is kept on `VideoClipNode.source_sa_video_prompt` (audit only — not sent as-is).
5. Request `duration` = planned clip length (ceil, clamp 1–10).

## Recommendation

1. Keep SA `video_prompt_agent` — continuous camera takes ≤10s, frame/dlg stamps.
2. Do **not** invent a separate MW video_prompt graph node: `VideoClipNode` *is* the prompt+pack unit.
3. MW renders `video_prompt` for the API in timed prose with event + motion.
4. Clip tags its own `reference_artifact_ids`, `cast_states`, `location_id` from member frames.
5. Duration: node/plan sum → `video_request_duration_seconds` → xAI `duration`.

## Demo pack -> 2 clip(s)

### Clip 1: `clip_frame_001_x5`

- **duration_seconds:** 10.0
- **frame_ids:** frame_001, frame_002, frame_003, frame_004, frame_005
- **continuous_pack:** True
- **location_id:** loc_plaza
- **cast_states:** cast_subject@age_adult/state_dance

#### video_prompt as sent

```text
0.00–2.00s: Vertical medium shot in a sunlit urban plaza with a large circular stone fountain. Subject stands at the fountain edge facing the camera. Both hands rise to adjust white wired earphones. Outfit: light gray lace-up crop top, gray pleated mini skirt, white socks, black boots. Camera: eye-level medium; subject; 35mm. subject: dances; standing Dialogue: subject: "ready"
2.00–4.00s: Subject executes a smooth 180-degree turn away from the camera, fully revealing the lace-up back of the crop top. Begins a slow side-to-side hip sway while taking small steps around the fountain edge. Camera: eye-level medium; subject; 35mm. subject: dances; standing
4.00–6.00s: Continues circling the fountain with rhythmic hip sways and soft bouncing steps. Shoulders roll gently. One hand occasionally drops to hold a phone. Camera: eye-level medium; subject; 35mm. subject: dances; standing
6.00–8.00s: Subject turns halfway back toward the camera while walking forward along the plaza path. Maintains continuous light dance steps past storefronts. Camera: eye-level medium; subject; 35mm. subject: dances; standing
8.00–10.00s: Raises the free arm straight overhead in a fluid arc, holds the pose for one beat, then lowers it while continuing forward. Camera: eye-level medium; subject; 35mm. subject: dances; standing
```

#### segments (structured)

```json
[
  {
    "frame_id": "frame_001",
    "t_start": 0.0,
    "t_end": 2.0,
    "duration_seconds": 2.0,
    "motion_prompt": "Vertical medium shot in a sunlit urban plaza with a large circular stone fountain. Subject stands at the fountain edge facing the camera. Both hands rise to adjust white wired earphones. Outfit: light gray lace-up crop top, gray pleated mini skirt, white socks, black boots. Camera: eye-level medium; subject; 35mm. subject: dances; standing",
    "dialogue_text": "subject: \"ready\"",
    "dialogue_ids": [
      "dlg_open"
    ],
    "cast_states": [
      {
        "entity_id": "cast_subject",
        "state_id": "state_dance",
        "age_id": "age_adult",
        "base_reset": false
      }
    ],
    "location_id": "loc_plaza",
    "sublocation_id": "subloc_fountain"
  },
  {
    "frame_id": "frame_002",
    "t_start": 2.0,
    "t_end": 4.0,
    "duration_seconds": 2.0,
    "motion_prompt": "Subject executes a smooth 180-degree turn away from the camera, fully revealing the lace-up back of the crop top. Begins a slow side-to-side hip sway while taking small steps around the fountain edge. Camera: eye-level medium; subject; 35mm. subject: dances; standing",
    "dialogue_text": "",
    "dialogue_ids": [],
    "cast_states": [
      {
        "entity_id": "cast_subject",
        "state_id": "state_dance",
        "age_id": "age_adult",
        "base_reset": false
      }
    ],
    "location_id": "loc_plaza",
    "sublocation_id": "subloc_fountain"
  },
  {
    "frame_id": "frame_003",
    "t_start": 4.0,
    "t_end": 6.0,
    "duration_seconds": 2.0,
    "motion_prompt": "Continues circling the fountain with rhythmic hip sways and soft bouncing steps. Shoulders roll gently. One hand occasionally drops to hold a phone. Camera: eye-level medium; subject; 35mm. subject: dances; standing",
    "dialogue_text": "",
    "dialogue_ids": [],
    "cast_states": [
      {
        "entity_id": "cast_subject",
        "state_id": "state_dance",
        "age_id": "age_adult",
        "base_reset": false
      }
    ],
    "location_id": "loc_plaza",
    "sublocation_id": "subloc_fountain"
  },
  {
    "frame_id": "frame_004",
    "t_start": 6.0,
    "t_end": 8.0,
    "duration_seconds": 2.0,
    "motion_prompt": "Subject turns halfway back toward the camera while walking forward along the plaza path. Maintains continuous light dance steps past storefronts. Camera: eye-level medium; subject; 35mm. subject: dances; standing",
    "dialogue_text": "",
    "dialogue_ids": [],
    "cast_states": [
      {
        "entity_id": "cast_subject",
        "state_id": "state_dance",
        "age_id": "age_adult",
        "base_reset": false
      }
    ],
    "location_id": "loc_plaza",
    "sublocation_id": "subloc_fountain"
  },
  {
    "frame_id": "frame_005",
    "t_start": 8.0,
    "t_end": 10.0,
    "duration_seconds": 2.0,
    "motion_prompt": "Raises the free arm straight overhead in a fluid arc, holds the pose for one beat, then lowers it while continuing forward. Camera: eye-level medium; subject; 35mm. subject: dances; standing",
    "dialogue_text": "",
    "dialogue_ids": [],
    "cast_states": [
      {
        "entity_id": "cast_subject",
        "state_id": "state_dance",
        "age_id": "age_adult",
        "base_reset": false
      }
    ],
    "location_id": "loc_plaza",
    "sublocation_id": "subloc_fountain"
  }
]
```

### Clip 2: `clip_frame_006_x2`

- **duration_seconds:** 4.0
- **frame_ids:** frame_006, frame_007
- **continuous_pack:** True
- **location_id:** loc_plaza
- **cast_states:** cast_subject@age_adult/state_dance

#### video_prompt as sent

```text
0.00–2.00s: Lowers both arms, keeps the phone in one hand, returns toward the fountain with light bouncing steps. Camera: eye-level medium; subject; 35mm. subject: dances; standing
2.00–4.00s: Arrives back at the fountain edge. Both hands rise again to the earphone-adjusting position. Settles into a final held pose facing the camera. Camera: eye-level medium; subject; 35mm. subject: dances; standing
```

#### segments (structured)

```json
[
  {
    "frame_id": "frame_006",
    "t_start": 0.0,
    "t_end": 2.0,
    "duration_seconds": 2.0,
    "motion_prompt": "Lowers both arms, keeps the phone in one hand, returns toward the fountain with light bouncing steps. Camera: eye-level medium; subject; 35mm. subject: dances; standing",
    "dialogue_text": "",
    "dialogue_ids": [],
    "cast_states": [
      {
        "entity_id": "cast_subject",
        "state_id": "state_dance",
        "age_id": "age_adult",
        "base_reset": false
      }
    ],
    "location_id": "loc_plaza",
    "sublocation_id": "subloc_fountain"
  },
  {
    "frame_id": "frame_007",
    "t_start": 2.0,
    "t_end": 4.0,
    "duration_seconds": 2.0,
    "motion_prompt": "Arrives back at the fountain edge. Both hands rise again to the earphone-adjusting position. Settles into a final held pose facing the camera. Camera: eye-level medium; subject; 35mm. subject: dances; standing",
    "dialogue_text": "",
    "dialogue_ids": [],
    "cast_states": [
      {
        "entity_id": "cast_subject",
        "state_id": "state_dance",
        "age_id": "age_adult",
        "base_reset": false
      }
    ],
    "location_id": "loc_plaza",
    "sublocation_id": "subloc_fountain"
  }
]
```
