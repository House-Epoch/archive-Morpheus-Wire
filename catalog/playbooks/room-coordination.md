---
skillId: storyhouse/room-coordination
version: 1.0.0
role: concierge
lifecycleState: external-seat-qualified
mediums:
  - comic_book
  - storyboard
  - film_cut
  - trailer
  - music_video
  - animated_flipbook
compatibleContracts:
  - runtime.room_work_packet/1
  - runtime.agent_session/1
  - runtime.agent_checkpoint/1
  - runtime.agent_handoff/1
  - runtime.participation/1
next: storyhouse/scene-development
---

# room-coordination

Coordinate Studio user conversation, CallMesh `AgentSessionPort` room sessions, secret-free `runtime.room_work_packet/1` delegation, and crash-safe checkpoint handoffs across `concierge`, `orchestrator`, `worker`, and `engine` layers.

## Layer 1 · Entry Orientation

Read active `runtime.agent_session/1` generation, `runtime.participation/1` mode (`hands_on | collaborate | delegate`), current run/checkpoint cursor, and CallMesh room availability.

## Layer 2 · Task Procedure

1. As `concierge`, present clear progress, open decisions, and `Correction` cards to the user while delegating execution through `orchestrator` -> bounded `worker` packets (`runtime.room_work_packet/1`).
2. Enforce **zero secrets in RoomWorkPackets**: BYO API keys and DB credentials never enter CallMesh rooms, prompts, or room transcripts.
3. Keep Story Atom (`story_private`) as the single story writer; room conversation produces candidate edits only and never directly commits cards or provider spend.
4. Persist `runtime.agent_checkpoint/1` and execute 5-step `runtime.agent_handoff/1` (`fromGeneration -> toGeneration`) whenever an external seat detaches or is replaced.

## Layer 3 · Contract & Tool Discipline

Use `D12` job-scoped tools (`room.packet.dispatch`, `session.checkpoint.save`, `session.handoff.commit`, `participation.set`). Changing participation profile mid-run updates policy revision at the next safe boundary without resetting attempts or widening spend.

## Layer 4 · Deep Context Handles

Fetch `context.room_events`, `context.checkpoint_state`, and `context.active_workers` via bounded handles.

## Layer 5 · Recovery, Repair & Handoff

- **Repair:** When CallMesh is offline or a room start is uncertain, reconcile by operation key (`requestId`) and keep local authoring operational; reject stale attachment generations cleanly.
- **Handoff:** Return reconciled `runtime.agent_checkpoint/1` + candidate worker edits and load the relevant domain playbook (`scene-development`, `continuity-revision`, or `review-correction`).
