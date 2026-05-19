# Agent Operating Rules

## Start Here

Before changing code, read:

1. `docs/Architectural_Report.md`
2. `docs/AGENT_READ_HERE_FIRST/README.md`
3. `docs/AGENT_READ_HERE_FIRST/CANONICAL_REBUILD_ARCHITECTURE.md`
4. `docs/AGENT_READ_HERE_FIRST/REP_COORDINATION_PROTOCOL.md`

For rebuild-specific architectural questions, use the configured external rebuild design reference at `$MORPHEUS_DOCS_ROOT/morpheus_redesign.md` alongside the repo-tracked architecture docs.

## No Legacy Fallbacks

Do not add compatibility branches for deleted architecture. If a graph lacks the canonical node or field needed for a prompt, fix the parser/materializer/graph writer so the node is present.

Do not reintroduce:

- packet-first prompt assembly
- storyboards as prompt sources
- scene-node wrappers where `BeatNode` is the contract
- dialogue sidecar nodes where `FrameNode.dialogue` owns the line
- directorial intent wrappers where `FrameNode.shot_description` owns the composition

## Prompt Assembly

Frame image prompts are built from `FrameNode` visual fields and reference media. They must exclude dialogue/audio fields.

Video prompts are built from `FrameNode` dialogue/audio/video fields and `VideoPromptNode` projection behavior.

Validators should compare prompt dicts against direct `FrameNode` evidence, not packet artifacts.

## Testing Expectations

For Phase 3, frame-count validation must compare:

- `len(graph.frame_order)`
- `len(graph.frames)`
- manifest frame count
- `frames/prompts/*_image.json`
- `video/prompts/*_video.json`

A count of six is not acceptable unless the source project actually has six frames.

## Documentation Maintenance

Keep this folder small and operational. Do not restore the old documentation dump. API references, model cards, generated diagrams, screenshots, audits, and stale scratch notes belong outside `AGENT_READ_HERE_FIRST` unless they are required for first-pass agent onboarding.
