# Story Atom Video v2 execution — implementation status

This branch now contains the Morpheus execution boundary described in PR #458.

## Implemented

- `storyatom.video_generation.v2` detection and closed-contract runtime path.
- Legacy-only graph enrichment; v2 never reopens Story Atom to recover dropped semantic fields.
- Structured Acting dialogue as the only dialogue authority for provider execution.
- Hidden provider conditioning preset separating chronological anchors from identity/state plates.
- Typed reference resolution for opening/intermediate/terminal anchors, cast state, props, and locations.
- Chronological authored anchors packed ahead of optional plates; impossible anchor sets fail rather than silently truncate.
- Logical extension transport segmentation (for example 14 seconds as 10 + 4) with extension dialogue assigned to one transport window instead of duplicated.
- Rendered frame manifest handoff back into Story Atom Video v2.
- Stage-5 orchestration now runs Story Atom waves 9 -> 10 -> 11 and packages once before paid execution.
- Direct media CLI clip execution has the same idempotent authoring guard, preventing first-run/retry lane drift.
- Video plan migration upgraded to the `layered-video-v2` contract and clears both legacy and partial layered fields before re-authoring.
- Multi-frame clip aliases remain usable for UI lookup while final export de-duplicates logical clip artifacts.
- Provider execution audit records preset, Story Atom Motion/Acting, reference order, expected optional drops, and submitted motion prompt.
- Explicit native xAI capability profile for current duration/reference/continuation support.
- Regression tests for dialogue isolation, extension segmentation, reference roles, anchor priority/capacity, rendered-frame context, capability facts, and unique logical clip export.

## Validation note

GitHub Actions is currently unable to start this branch's jobs because the repository/account has a billing or Actions spending-limit problem. GitHub's check annotation reports that the job did not run for that reason, so the red Actions checks are infrastructure-blocked rather than test failures. CodeRabbit also skips draft PRs by default; a one-off review can be triggered from the PR conversation.
