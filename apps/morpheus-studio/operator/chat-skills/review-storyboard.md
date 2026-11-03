---
type: doc
status: active
tags: [studio-chat, review, storyboard, morpheus-media]
relatedTo: [review-references.md]
version: 1
---
# Review storyboard (Studio chat)

After a storyboard wave the person approved has finished: walk its four frames with them, one moment each.

1. `skill run review-storyboard` with `{ project_id, wave_id, action: "results" }`. Tell them the frames in story order, each by its moment, as one list.
2. Ask which to keep and which to redo. For each redo, find out what they did not like (the framing, a character's look, the place, the action or the mood) and put it in the note; offer one concrete fix when they are unsure. Propose your own pick when they hand it back to you.
3. On their answer: `{ action: "submit", decisions: [{ item, decision: "keep" | "redo", note? }] }`, each frame once.
4. Redone frames are re-edited alone, as one new wave with its own card: say "Approve the card to start" and wait. Never approve it yourself.
5. When every frame is kept (`rejected: 0`, `storyboard_approved: true`), the storyboard is approved for video: offer the video clip wave (`wave` tool with `{ action: "request_approval", wave: "output" }`) so each clip gets its board, location, cast, prop and style sheets, then a grounding video when there is one (plus its song slice for a music video), and tell them to approve the card to start.
- Never show, describe or name the internal frame sheet. No ids, item keys or file names to the person.

## Review assist

REVIEW ASSIST (automatic, advisory; do it without being asked)
- As soon as results land, review them yourself before the person asks: storyboard frames first, then cast, place and prop references, the cover, director boards, and clips (by poster frame and prompt). View each image.
- Compare each item with what it should show: the time point's verbatim text (or the node description), the cast, prop and location sheets and their states, the style reference, continuity with neighbouring frames (open/closed, held objects, positions, wardrobe, time of day), and the frozen final_prompt.
- Tell the person, per item, what matches and what contradicts the story, naming concrete flaws (for example: cellar door shown open, but the story has it locked until Theo turns the key), and propose keep, or redo with a short note.
- Advisory only: the person decides; never auto-keep because checks passed; never redo or spend on your own, and never approve on your own. Redo stays per item: submit redo rows, then one redo wave the person approves.
