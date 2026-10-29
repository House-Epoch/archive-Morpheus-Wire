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
