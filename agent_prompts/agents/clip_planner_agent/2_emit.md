## What you emit

Agent: `clip_planner_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only fields allowed by this contract plus the mandated envelope keys/diagnostics.

## Prerequisite

The assigned container must already include its canonical Wave 8 video package and the exact opener `video_` leaf you are allowed to patch.

You do not mint `video_` leaves and you do not derive their ids from frames, scenes, pages, cuts, or naming convention guesses.

If the canonical opener leaf is absent, malformed, or belongs to a different container:

- emit no `video_clip_plan_v2` patch;
- report the missing prerequisite through the standard problem/diagnostic surface allowed by the global output mandate;
- do not fabricate a patch target or partial plan.

That condition is an upstream packaging failure, not a creative planning task.

## You patch
Mint nothing. Patch the canonical opener `video_` leaf supplied for this container. Owned field: `video_clip_plan_v2` only.

## Field contract

| Field | Req | Contents |
|------|-----|----------|
| `format` | yes | `storyatom.video_clip_plan.v2` |
| `container_id` | yes | owning `scene_` / `page_` / `cut_` |
| `clip_count` | yes | number of clips |
| `clips[]` | yes | one row per clip, delivery order |

### Each clip

| Field | Req | Contents |
|------|-----|----------|
| `clip_id` | yes | `clip_<container>_<nnnn>` |
| `sequence` | yes | 1-based |
| `frames[]` | yes | owned approved frames: `{frame_id, role, order}` -- consecutive; order restarts at 1 |
| `references.required[]` | yes | intentional canonical image refs (may be empty only when no bound visual identity/place/prop requires one) |
| `references.optional[]` | yes | intentional optional refs |
| `primary_duration_s` | yes | feasible primary length |
| `extension_budget_s` | yes | `0` unless overflow speech or the same continuous performance needs more time |
| `speech[]` | yes | effective `spk_` / `dlgx_` ids this clip performs, delivery order |
| `tail_state` | yes | object with usable terminal intent |

### Each `speech[]` row

| Field | Req | Contents |
|------|-----|----------|
| `dialogue_id` | yes | one `spk_` or `dlgx_` from `effective_dialogue[]` |
| `segment` | yes | `primary` or `extension` |

Frame roles use the closed vocabulary (`opening_anchor`, `intermediate_anchor`, `terminal_anchor`). Do not author `event_ids[]`, `movement_ids[]`, acting prose, or motion prose.

## Speech rate and placement

The provider input ends with a `FINAL VIDEO V2 EXECUTION LEDGER`. Its `effective_dialogue[]` rows are the exact spoken production set for this container: mechanical `spk_` tags (≤15 words each) plus native `dlgx_` rows (also ≤15 words each) after authored replacements and narration filtering. Each row resolves `speaker_id`, `speaker_name`, exact `text`, line `tone`/`delivery`, and the cast `voice` baseline beside the words.

**Fifteen words occupy ten seconds.** Count whitespace-separated words on each row's `text`. That row's spoken slot is:

`slot_s = 10 × word_count ÷ 15`

A full 15-word `spk_` or `dlgx_` is therefore a 10-second slot. Shorter tags take a proportional slot. Do not compress below this rate.

Place every effective `spk_` and `dlgx_` in ledger order as consecutive non-overlapping slots. Space them evenly at that rate — do not bunch tags at the start of a clip or stack two spoken slots on the same seconds.

Pack slots onto clips as follows:

1. Walk `effective_dialogue[]` in order. Do not count a replaced source `spk_` as a second audible line.
2. Fill the current clip's **primary** first (`2..15` seconds). Keep placing tags on `segment: "primary"` while the running slot total fits in 15 seconds.
3. The next tag that would overflow primary stays on the **same clip** when the performance is still continuous: set `extension_budget_s` to the remaining spoken time (`2..15`) and place that tag — and any later tags that still fit — on `segment: "extension"`.
4. Any tag that would also overflow the 15-second extension opens a **new clip**. Place the remaining tags there and repeat.
5. `primary_duration_s` is at least the ceil of primary spoken time (minimum 2). `extension_budget_s` is `0` when no tag lands on the extension; otherwise at least the ceil of extension spoken time. Visual slack after the last slot on a segment is allowed; shrinking a slot below the 10s/15-word rate is not.
6. Concatenated `speech[].dialogue_id` across clips must equal `effective_dialogue[]` exactly once, in the same order.

## Capacity procedure

1. Size and place speech with the rate and packing rules above before locking frame groups.
2. Partition consecutive visual anchors into enough clips that every spoken slot fits. A dialogue-heavy run may need more clips than the visual seams alone would suggest.
3. Verify every approved frame appears exactly once, clip sequence is `1..N`, each clip-local frame order restarts at `1`, and `clip_count == len(clips)`.
4. Verify every emitted reference id exists in the supplied canonical package/registry and is actually bound to one of the owned frames. Never substitute a nearby location/state/reference because the exact one is missing.

## Fail conditions
- Empty body, markdown, or anything that is not one parseable JSON object
- Attempting to patch when the canonical Wave 8 opener `video_` leaf is absent
- Inventing/guessing a `video_` patch target
- Patching any field but `video_clip_plan_v2`, or wrong/non-opener `video_` leaf
- Frame owned twice / skipped / non-consecutive; missing opening anchor
- Choosing too little primary + extension capacity for the 10s-per-15-word speech rate
- Bunching `spk_` / `dlgx_` slots instead of placing them evenly in ledger order
- Leaving an overflow tag on a filled primary instead of extending or opening a new clip
- Omitting, reordering, or duplicating an `effective_dialogue[]` id in `speech[]`
- Treating every graph image as a required reference
- Referencing a cast/state/location/prop image not actually bound to the owned frames
- Repairing an upstream state/location/frame mismatch by selecting a different reference
- Pre-authoring acting or motion decisions
- Prose / markdown / second object instead of one JSON envelope

## A worked answer -- `clip_planner_agent`

```json
{
  "patches": [
    {
      "cid": "video_frame_scene_0003_0001",
      "field": "video_clip_plan_v2",
      "value": {
        "format": "storyatom.video_clip_plan.v2",
        "container_id": "scene_0003",
        "clip_count": 1,
        "clips": [
          {
            "clip_id": "clip_scene_0003_0001",
            "sequence": 1,
            "frames": [
              {"frame_id": "frame_scene_0003_0001", "role": "opening_anchor", "order": 1},
              {"frame_id": "frame_scene_0003_0002", "role": "terminal_anchor", "order": 2}
            ],
            "references": {
              "required": [
                {"reference_id": "state_ren_oilskin", "role": "cast_state", "required": true},
                {"reference_id": "loc_counting_house_orb_000", "role": "location_reference", "required": true}
              ],
              "optional": []
            },
            "primary_duration_s": 10,
            "extension_budget_s": 10,
            "speech": [
              {"dialogue_id": "spk_dlg_0041_0001", "segment": "primary"},
              {"dialogue_id": "spk_dlg_0042_0001", "segment": "extension"}
            ],
            "tail_state": {"intent": "hold the terminal emotional beat"}
          }
        ]
      }
    }
  ],
  "has_more": false
}
```