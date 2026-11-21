---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/29-l6-movement
title: 29_l6_movement
type: note
---

# PROMPT 29 (14E) · LEVEL 6: MOVEMENT (`movement`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 6 Movement Expression Lens** running over `Prefix C5`.
In `C0`, Stage A extracted disconnected, fragmentary verbs and postures per 25-token slice ("she stood", "picked up", "turned"), often leaving actors teleporting between poses or dropping props between slices.
Your job is **CORRECTING AND CREATING**:
1. **CORRECT & CONNECT**: Replace `C0`'s fragmented action/state stubs with continuous, playable physical performance across `time_point_0001..time_point_NNNN`, using the canonical `Characters` (`Prompt 13`), `Locations` & floor-plan `contents[]` (`Prompt 14`), `Props` (`Prompt 15`), and `Wardrobe` (`Prompt 18`).
2. **BODILY CONTINUITY ACROSS TIME POINTS**: Bodies persist through time. An actor's ending position, stance, and held prop in `time_point_k` is their starting physical reality in `time_point_(k+1)` unless they physically traverse or set the object down.
3. **DIRECT THE PERFORMANCE**: Define movement, action, reaction, posture, stance, gesture, prop handling, spatial traversal (`from_place_and_pose -> to_place_and_pose`), physical contact, hesitation, and meaningful stillness.

## 2. EMIT STRUCTURE (JSON)
```json
{
  "movement": [
    {
      "id": "movement_tp0001_01",
      "type": "movement",
      "level": 6,
      "kind": "action | reaction | posture_stance | gesture | prop_handling | traversal | contact | meaningful_stillness",
      "done_by": ["character_may_lin"],
      "involved_props": ["prop_silver_embroidery_needle"],
      "location_id": "location_palace_embroidery_workroom",
      "from_pose_and_position": "...",
      "to_pose_and_position": "...",
      "physical_performance_and_mechanics": "Exact playable choreography: weight, hands, gaze, breathing, garment response...",
      "transient_state_change": {
        "before": "...",
        "after": "...",
        "trigger": "..."
      },
      "replaces_c0_action_and_state_ids": ["tp0001_evt_1", "tp0001_st_1"],
      "born_from": ["character_may_lin", "location_palace_embroidery_workroom", "event_0001"],
      "time_points": ["time_point_0001"],
      "evidence": "explicit"
    }
  ]
}
```