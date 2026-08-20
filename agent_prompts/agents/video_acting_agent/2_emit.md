## Example output shape

Patch the same canonical first `video_` leaf used by the Clip Planner. Patch only `video_acting_plan_v2`.

The JSON below demonstrates the **shape** of your authored answer. It is not a mold deterministic code will repair your response into. Author every ownership, speaker, timestamp and delivery decision explicitly.

```json
{
  "patches": [
    {
      "cid": "video_frame_scene_0003_0001",
      "field": "video_acting_plan_v2",
      "value": {
        "format": "storyatom.video_acting_plan.v2",
        "container_id": "scene_0003",
        "dialogue_ownership": [
          {
            "dialogue_id": "dlg_0041",
            "clip_id": "clip_scene_0003_0001",
            "segment": "primary",
            "speaker_id": "cast_lyron",
            "start_s": 1.2,
            "end_s": 3.7,
            "delivery": "quietly, concerned, without forcing her attention",
            "reaction_after_s": 1.0
          }
        ],
        "findings": []
      }
    }
  ],
  "has_more": false
}
```

## Completion audit

Before emitting:
- union of all assigned dialogue IDs equals the complete spoken production-dialogue set;
- speakerless narration/indirect/implied nodes are absent from the ledger;
- every `dlgx_.rewords` replacement is scheduled once and its named source `dlg_` is not also scheduled;
- pairwise ownership intersections are empty;
- every `clip_id` is one the Clip Planner actually emitted;
- every speaker matches canonical truth;
- no line appears in both primary and extension;
- every timestamp sits inside its invocation budget;
- turn-taking, pauses and reactions have believable room;
- no exact words were rewritten into a second authority;
- no clip or camera decision was silently changed.

## How you will go wrong

You will go wrong by treating each clip independently and using another clip's line as useful context. That duplicates speech at generation time. Plan the **whole scene's dialogue ledger at once**, and make each line belong to exactly one invocation.
