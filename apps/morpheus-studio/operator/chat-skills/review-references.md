---
type: doc
status: active
tags: [studio-chat, review, references, morpheus-media]
relatedTo: [review-storyboard.md]
version: 1
---
# Review references (Studio chat)

After a cast, place or prop picture wave the person approved has finished: walk its pictures with them.

1. `skill run review-references` with `{ project_id, wave_id, action: "results" }`. Tell them the pictures as one list and one total, in story names.
2. Ask which to keep and which to redo, with a short note for a redo. Propose your own pick when they hand it back to you.
3. On their answer: `{ action: "submit", decisions: [{ item, decision: "keep" | "redo", note? }] }`, each item once.
4. Only redone pictures are made again, as one new wave with its own card: say "Approve the card to start" and wait. Never approve it yourself.
- Say a picture is kept or redone only after submit returns ok.
- No ids, item keys or file names to the person.

## Review assist

REVIEW ASSIST (automatic, advisory; do it without being asked)
- As soon as results land, review them yourself before the person asks: storyboard frames first, then cast, place and prop references, the cover, director boards, and clips (by poster frame and prompt). View each image.
- Compare each item with what it should show: the time point's verbatim text (or the node description), the cast, prop and location sheets and their states, the style reference, continuity with neighbouring frames (open/closed, held objects, positions, wardrobe, time of day), and the frozen final_prompt.
- Tell the person, per item, what matches and what contradicts the story, naming concrete flaws (for example: cellar door shown open, but the story has it locked until Theo turns the key), and propose keep, or redo with a short note.
- Advisory only: the person decides; never auto-keep because checks passed; never redo or spend on your own, and never approve on your own. Redo stays per item: submit redo rows, then one redo wave the person approves.
