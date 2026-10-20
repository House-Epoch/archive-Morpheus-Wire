# Morpheus Director Boards (internal) — storyboard to video

The registered skill for storyboards is `morpheus_director_boards` (`skills/morpheus-director-boards/SKILL.md`). This
file records how the internal director board relates to it. The person says "storyboard"; never say "director board" to
them.

## What the director board is
A code-composed image (5040×2160, 21:9) made from an approved storyboard, never a generation of its own:
- the six frames (1088×612) at x 56/1200/2344, y 56/1108, each with a 420 px text band (dialogue, the verbatim source
  text and the time point id);
- a sidebar from x 3544 to 5023: the cast area (1479×1274; tiers by how many cast appear, billing order left to right,
  top to bottom) and the location top-down (1419×798).
The person only ever sees the six frames, as WebP.

## Where the frames come from
One `storyboard` generation per board on Nano Banana 2.1 at 21:9 (3024×1296): inputs in order the shot layout sheet, the
location sheet, the cast sheet, the prop sheet and the style reference; the prompt is the source only. Code dissects the
grid into six frames (trim 40 top and 41 bottom, upscale to 1088×612). One location per board; sublocations stay on their
parent's board; the cast sheet holds at most nine, lowest billing dropped first.

## How it is used
The director board leads the clip: a clip's inputs are the director board, then the location, cast and prop sheets, with
no style reference. Frames link to their time points (snap-back); the clip links to every time point of its board.

## Revisions
FRAME REVIEW decides per frame: regenerate (the press is the approval), edit (FRAME EDIT conversation) or keep. A story
change is made in Story Atom; what goes stale is listed there, the REBASE FORM asks the person, and the `rebuild` wave
remakes it in order. The newest request for a frame wins; earlier frames stay in version history.

## Not built yet in this service
The compositors (shot layout sheet, reference sheets, the director board itself), the dissect step and the style
transfer are separate Morpheus Wire jobs. Until they exist, say so plainly: never present a hand-drawn substitute, a plan
or a provider receipt as a board or a frame, and never use an unrelated image as an ingredient.
