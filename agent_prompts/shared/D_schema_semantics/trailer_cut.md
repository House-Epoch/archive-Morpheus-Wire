TRAILER CUT SCHEMA SEMANTICS

- `coverage`: checklist of premise, stakes, escalation, button, key dialogue, and withheld resolution represented selectively.
- `logic_checks`: checks for hook-to-escalation-to-button rhythm, beat/frame ownership, dialogue validity, and spoiler control.
- `source_project`: exact project ID proving the cut belongs to the supplied graph.
- `slots`: exactly three editorial selections, not a new story outline.
- `slots[].order`: 1, 2, 3 in playback order.
- `slots[].role`: exactly one `hook`, `escalation`, and `button`.
- `slots[].beat`: exact approved beat that supplies the moment.
- `slots[].narration`: concise narration for the selected moment; do not contradict approved dialogue or reveal the ending.
- `slots[].reuse_frames`: only approved frames belonging to the selected beat.
- `slots[].dialogue_ids`: exact approved dialogue IDs from the selected beat whenever dialogue exists.
- `withheld`: ending events or reveals intentionally kept out of the trailer.
- `assumptions`: disclose selection tradeoffs, not hidden chain-of-thought.

Healthy output is deliberately incomplete compared with film: it sells the whole through a few strongest points and key dialogue.
