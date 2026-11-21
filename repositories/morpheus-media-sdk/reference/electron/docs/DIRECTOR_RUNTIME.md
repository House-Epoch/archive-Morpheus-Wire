# Local director execution and media revisions

The story graph and the agreed cut own events, dialogue and applicable states. The
board scheduler owns coverage, identifiers and timestamps. The selected local CLI
owns cinematic decisions. The image and video adapters only execute validated
decisions through the creator-approved stage.

This is a compatible extension to board JSON (`Shot.direction` and
`Board.plan_revision`), with a migrating change to reuse: existing unreceipted
media is preserved but needs an explicit approved redo before it is considered
current. There is no automatic paid migration or deletion of old assets.

## Full doctrine reaches execution

`pipeline/directing/director_runtime.py` reads each skill's complete role,
thinking and emit documents. Frame calls also receive the full renderer-prompt
amendment and Director Board specification; clip calls receive the full
Chat-Write doctrine. Stdin transports receive the complete request. Argv-only
transports read the same complete request from a project-local file, avoiding
Windows command-length truncation.

The runtime compiles the emit tables into strict JSON schemas. It additionally
checks pinned identity, revision, action, duration, dialogue and reference
ownership. Non-ready, incomplete, stale or invalid results stop before paid
submission. Original prompt files and the upstream Story Atom repository are
unchanged.

Each of six board cells receives an individual FrameDirection. This is an
explicit local binding: the six directions are composition proposals within one
composite board, not six independently accepted images. No predecessor
observation is fabricated. The authored cell renderer prompts are included
verbatim in the composite board request. All required clip ingredients are
attached in the documented provider order. A whole-board image is rendered once;
its cells are cropped locally. The board leads its clip's ordered inputs, and the
validated VideoDirection controls start/end conditions, camera and performance.

For creator feedback, edit `story/director_notes.json`, then request an approved
redo. Its shape is:

```json
{"frames": {"board_01": "Use a lower viewpoint."},
 "video": {"board_01": "Let the camera hold while the actor crosses."}}
```

## Ingredients and complete coverage

Every moment contributes its applicable wardrobe plate; every used prop mode,
location and sublocation is retained. Location tours and a rendered style grid
also accompany the board. Missing required references block submission. A set
over the 13-reference budget requires a coverage replan instead of silent
omission. The composite board is the fourteenth input when video is rendered.

`story/coverage.json` is a derived plan, not a second story authority. Validation
requires every selected cut moment once and in order, exactly six assigned cells
per board, contiguous timestamps and all spoken lines in source order. An
invalid saved cut cannot silently fall back to the entire story. Final assembly
uses only current clips for the current ordered boards and refuses missing or
stale clips. Unrelated older clips stay on disk and are excluded from the export.

Contained clip durations must be whole seconds from 4 to 30. An oversized moment
requires additional authored moments; an incompatible short/fractional duration
requires a revised cut. The engine does not truncate a board or pad its video.

## Currency, retry and recovery

Media receipts bind the full plan, look, director doctrine, creator notes,
ordered reference paths and image content digests to the resulting artifact.
Board receipts also bind the exact saved specification. Reuse requires a match;
otherwise the existing media and specification are retained pending explicit
redo. A newly rendered board invalidates a clip made from its previous pixels.

Validated local director decisions are cached by doctrine and pinned task.
Provider outputs remain in `work/media_attempts/` with their sealed specification
and receipt. Promotion into canonical media paths preserves those recoverable
attempts. If local cropping/promotion fails after a successful render, retry can
recover the same sealed output without another provider request. Inputs are
checked again before submission and before promotion. Changed inputs cannot
silently become an accepted render. This does not claim recovery of an unknown
remote provider outcome before the provider adapter records its result.

Uploaded style images are visually described by the local CLI before Soul
samples are generated. This keeps Soul's text generation route while carrying
the actual uploaded style into every sample. Per-sample receipts allow a failed
moodboard run to resume successful samples without re-spending. The completed
grid retains the STYLE REFERENCE stamp.

Offline tests use model and media doubles. They establish contracts, persistence,
input invalidation and retry behavior; they do not establish model adherence,
generated-pixel quality or native browser acceptance.
