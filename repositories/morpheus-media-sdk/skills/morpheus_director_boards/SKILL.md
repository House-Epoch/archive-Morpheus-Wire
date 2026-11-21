# Morpheus Director Boards — storyboard to video

The registered skill for storyboards is `morpheus_director_boards` (`skills/morpheus-director-boards/SKILL.md`). This
file records how the director board relates to it. The four-frame grid is the storyboard; the composed board is the
director board. Show the person both.

## What the director board is
A code-composed image (5040×2160) made from an approved storyboard, never a generation of its own:
- the four frames (1568×882, 2×2, read 1 → 2 then 3 → 4) at x 188/1788, y 32/1096, each with a 150 px text band (dialogue, the verbatim source
  text and the time point id);
- a sidebar from x 3544 to 5023: the cast area (1479×1274; tiers by how many cast appear, billing order left to right,
  top to bottom) and the location top-down (1419×798).
It is visible like any other media: show the person the four frames and the director board.

## Where the frames come from
When 3D worlds are on for the project, each time point is one `board_frame` picture at 1K, painted from a snapshot of the board's staged scene: image 1 the snapshot, then the cast, the style reference, and the location last. `morpheus-director-boards` has the full process, and `custom_scene` lets an outside agent stage the scene.

Without worlds, one `storyboard` generation per board on Nano Banana 2.1 at 16:9 (2016×1134): inputs in order the shot layout sheet, the
location sheet, the cast sheet, the prop sheet and the style reference; the prompt is the source only. Code dissects the
grid into four frames (1008×567 cells, upscale to 1088×612). One location per board; sublocations stay on their
parent's board; the cast sheet holds at most nine, lowest billing dropped first.

## How it is used
The director board leads the clip: a clip's inputs are the director board, then the location, cast and prop sheets, then
the style reference, then the optional grounding video. The board is also the picture the per-board video prompt is written from. Frames link to their time points (snap-back); the clip links to every time point of its board.

## Revisions
Review decides per frame: keep, or redo with a reason (`review_results`, `submit_review`, then `approve_storyboard`); regenerate and
edit routes are offered only when the route is ready. A story
change is made in Story Atom; what goes stale is listed there, the person answers the rebase choices, and the `rebuild` wave
remakes it in order. The newest request for a frame wins; earlier frames stay in version history.

## Not built yet in this service
The compositors (shot layout sheet, reference sheets, the director board itself), the dissect step and the style
transfer are separate Morpheus Wire jobs. Until they exist, say so plainly: never present a hand-drawn substitute, a plan
or a provider receipt as a board or a frame, and never use an unrelated image as an ingredient.


## Saved-wave approval options

The person approves a frozen saved wave by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Single-job chat confirmation is unsupported; use a properly prepared saved wave where applicable. If the person told you in chat that you may approve on their behalf, you may call action `approve` with delegated_in_chat:true yourself for that frozen wave; nothing about the delegation is stored, and every approval returns the price and items. The person can withdraw this any time in chat; then go back to present and confirm.
