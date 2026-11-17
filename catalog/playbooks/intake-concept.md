---
skillId: storyhouse/intake-concept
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
  - story.project/1
  - story.card_patch/1
  - studio.user_connection/1
  - runtime.participation/1
next: storyhouse/adaptation
---

# intake-concept

Develop a useful creative brief, record the user's participation profile and requested mediums, verify BYO provider connection readiness, and establish an editable first scene.

## Layer 1 · Entry Orientation

Read only the project title, requested mediums (`comic_book`, `storyboard`, `film_cut`, `trailer`, `music_video`, `animated_flipbook`), current participation profile (`hands_on`, `collaborate`, or `delegate`), and masked `studio.user_connection/1` readiness DTOs. Never inspect plaintext credentials or track credit balances; Morpheus executes 100% via the user's own BYO keys and subscriptions.

## Layer 2 · Task Procedure

1. As `concierge`, capture the creative premise, target audience, visual look intent, and requested output mediums.
2. Record the explicit participation mode (`hands_on`, `collaborate`, or `delegate`) through `runtime.participation/1`; changing participation adjusts creative checkpoints only and never expands spend authorization.
3. Hand off intake choices to the `engine` through `story.project/1` and `story.card_patch/1` so one concrete opening story scene exists with cast, purpose, and next action.
4. Keep provisional suggestions clearly labeled until an explicit adoption command commits authored records.

## Layer 3 · Contract & Tool Discipline

Use only declared `D12` job-scoped tools (`story.project.upsert`, `story.card.patch`, `connections.status.read`, `participation.set`). Schema fragments and writable facets are generated dynamically from `@morpheus/contracts`. Never emit internal database IDs or banned words in compiled prompts.

## Layer 4 · Deep Context Handles

Request bounded handles only when the user supplies existing notes or reference documents (`context.brief`, `context.connections_masked`, `context.first_scene`).

## Layer 5 · Recovery, Repair & Handoff

- **Hands-on:** Present concrete scene alternatives and confirm each creative choice before saving.
- **Collaborate:** Draft the opening scene and surface major medium/tone choices for confirmation.
- **Delegate:** Infer coherent opening scene details within the brief and advance only pausing on unresolved owner constraints or authorization boundaries.
- **Repair:** If a required brief field or BYO connection readiness check is missing, surface the exact missing constraint or `whereToFix`/`howToFix` instruction without inventing authorization.
- **Handoff:** Return updated project/scene revisions and load `storyhouse/adaptation` (when source material is provided) or `storyhouse/scene-development`.
