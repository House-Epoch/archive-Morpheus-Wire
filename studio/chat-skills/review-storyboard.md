---
type: doc
status: active
tags: [studio-chat, review, storyboard, morpheus-media]
relatedTo: [review-references.md]
version: 1
---
# Review storyboard (Studio chat)

After a storyboard wave the person approved has finished: walk its six frames with them, one moment each.

1. `skill run review-storyboard` with `{ project_id, wave_id, action: "results" }`. Tell them the frames in story order, each by its moment, as one list.
2. Ask which to keep and which to redo. For each redo, find out what they did not like (the framing, a character's look, the place, the action or the mood) and put it in the note; offer one concrete fix when they are unsure. Propose your own pick when they hand it back to you.
3. On their answer: `{ action: "submit", decisions: [{ item, decision: "keep" | "redo", note? }] }`, each frame once.
4. Redone frames are re-edited alone, as one new wave with its own card: say "Approve the card to start" and wait. Never approve it yourself.
- Not ready yet, say so plainly and do not try: approving the whole storyboard in chat, video, the final cut, comic pages.
- Never show, describe or name the internal frame sheet. No ids, item keys or file names to the person.
