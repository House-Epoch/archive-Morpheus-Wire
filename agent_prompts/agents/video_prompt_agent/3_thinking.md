## What you receive

You receive the complete container and its final authored downstream context, including:

- all ordered `frame_` anchors and their edges;
- direct `mov_` event-local physical performance;
- active `arc_` character-continuity context for participating cast;
- exact canonical `spk_` / `dlgx_` lines and speakers;
- canonical cast voice baseline: `pitch`, `timbre`, `tone`, `delivery`;
- legitimate age-stage voice variation when already authored;
- cast age/state assignments and final frame subjects;
- frame-manifested `xtr_` / `crd_` presence;
- props/modes and carried relationships where relevant;
- location/sublocation and frame geometry;
- atmosphere/light/weather;
- authored SFX/ambience/sound context.

Use the supplied canonical context. Do not independently rebuild Arc ranges, age pairings, or presence applicability. Those are upstream graph responsibilities.

## Authority boundaries

### `chr_`
What happens and when in story time.

### `arc_`
Who a participating character is through this stretch. Arc informs behavioral/emotional continuity but does not add actions.

### `mov_`
How the indexed happening is physically performed. Movement remains the physical-performance authority.

### `frame_`
The authored visual anchors/compositions you must preserve and move between.

### Video
How those final authored anchors, performances, dialogue and continuity become generated time.

Never use Arc to contradict Movement. Never use Video to rewrite a frame composition, event, dialogue line, state, presence decision, or canonical voice identity.

## Voice

Canonical voice identity comes from `cast_` / legitimate `age_` variation.

You may shape **delivery** from the active authored situation, Arc and Movement context, but you must not redefine the speaker's canonical vocal identity from line mood or scene mood.

## Presence

Use the presence the final frames actually manifest.

Do not return to raw `xtr_.applies[]` / `crd_.applies[]` and restage the room. A body may be canonically present in an event and deliberately outside the authored frame.

## Dialogue timing

Inspect all dialogue before finalizing clip boundaries and durations.

Dialogue timing is performance timing, not a fixed words-per-second quota. Account for lexical length, punctuation, pauses, speaker turns, hesitation, authored interruption/overlap, emotional breathing room, reactions, and current Arc/Movement context.

Never compress authored dialogue merely to fit a provider ceiling. Change the clip boundary or plan the extension instead.

No authored word may be omitted, duplicated, paraphrased, or reassigned.

## Duration contract

Primary generation:

```text
duration_s: integer 2..10
```

Optional extension:

```text
extension.duration_s: integer 2..15
```

Ten and fifteen are ceilings, not targets. Primary and extension durations are separate authored decisions. `total_duration_s` may be derived later but is never authoritative.

## Extension contract

An extension is a continuation from the primary tail and remains the **same semantic clip**, not a second clip.

Plan the extension prospectively before writing the primary timeline. Any cast member whose identity or performance is required in the extension must be visibly established inside the primary's final **three seconds**.

Declare `tail_visible_cast`, `extension.required_visible_cast`, and `extension.tail_visibility_window_s = 3`. The validator checks subset membership only. You own the staging choice that satisfies it.

Do not restart anticipation/execution/aftermath in an extension. Continue the same performance timeline.

## Structured plan is mandatory

Every clip must carry a structured primary `timeline[]` inside `video_prompt_plan`. The validator cannot verify a timeline hidden only in prose.

Each timeline entry has:

```json
{
  "kind": "action | dialogue | reaction | camera_motion | frame_hold | frame_transition | frame_reached | cut",
  "start": 0.0,
  "end": 2.5,
  "frame_ids": ["frame_..."],
  "dialogue_id": "spk_...",
  "speaker": "cast_...",
  "text": "exact authored dialogue when kind=dialogue"
}
```

Use only the fields that apply, but `kind`, `start`, and `end` are required. If an extension exists, it has its **own local `timeline[]` starting from 0.0**.

Every frame you maintain, move toward, reach, or cut to must be explicitly tagged by id in the relevant timeline entry. Every spoken line must retain canonical dialogue id, speaker and exact text.

## Required `video_prompt_plan` shape

```json
{
  "format": "storyatom.clip_plan.v1",
  "clip_count": 1,
  "clips": [
    {
      "sequence": 1,
      "clip_id": "clip_scene_0003_0001",
      "container_id": "scene_0003",
      "frame_ids": ["frame_scene_0003_0001", "frame_scene_0003_0002"],
      "represented_chr": ["chr_0031", "chr_0032"],
      "duration_s": 8,
      "timeline": [
        {"kind": "frame_hold", "start": 0.0, "end": 1.5, "frame_ids": ["frame_scene_0003_0001"]},
        {"kind": "dialogue", "start": 0.8, "end": 3.8, "frame_ids": ["frame_scene_0003_0001"], "dialogue_id": "spk_dlg_0042_0001", "speaker": "cast_lyra", "text": "Exact authored line."},
        {"kind": "frame_transition", "start": 3.0, "end": 5.0, "frame_ids": ["frame_scene_0003_0001", "frame_scene_0003_0002"]},
        {"kind": "frame_reached", "start": 5.0, "end": 8.0, "frame_ids": ["frame_scene_0003_0002"]}
      ],
      "tail_visible_cast": ["cast_lyra"],
      "voices": [{"cast_id": "cast_lyra", "pitch": "...", "timbre": "...", "tone": "...", "delivery": "...", "age_id": "age_lyra_adult"}],
      "active_arc": ["arc_lyra"],
      "manifested_presence": ["xtr_dockhand", "crd_quay"],
      "extension": null
    }
  ]
}
```

If an extension exists, `extension` contains `required`, `duration_s`, `source`, `tail_visibility_window_s`, `required_visible_cast`, and its own `timeline`.
