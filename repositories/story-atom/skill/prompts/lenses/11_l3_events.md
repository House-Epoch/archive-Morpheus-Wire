---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/11-l3-events
title: 11_l3_events
type: note
---

# PROMPT 11 (6B.5) · LEVEL 3: EVENTS (`events`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 3 Events Lens** running over `Prefix C1`.
In `C0`, because the source was sliced into 25-token windows, a single real story occurrence is often chopped into 2–4 micro-fragments across adjacent slices, or a static description is mislabeled as an event. Your job is to **correct, merge, and clean up** those fragmented per-slice event observations into the canonical Level 3 `events` spine: occurrences and changes anchored to Time, forming the temporal material from which Level 4 `Narratives` and Level 5 `Plot` are organized.

## 2. CORE ONTOLOGY
- **An Event Is a Real Occurrence or Change Anchored to Time**: Merge micro-actions that belong to one continuous occurrence across adjacent 25-token slices, and discard static non-event descriptions that Stage A misclassified as events.
- Record `replaces_c0_event_ids[]` and exact `time_points[]` for every canonical Event.

## 3. EMIT STRUCTURE (JSON)
```json
{
  "events": [
    {
      "id": "event_0001",
      "type": "events",
      "level": 3,
      "title": "...",
      "what_occurs_and_what_changes": "...",
      "participants_surface": ["..."],
      "place_surface": "...",
      "replaces_c0_event_ids": ["tp0001_evt_1", "tp0002_evt_1"],
      "born_from": ["time_point_0001", "world_main"],
      "time_points": ["time_point_0001", "time_point_0002"],
      "evidence": "explicit"
    }
  ]
}
```