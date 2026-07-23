PAGE BATCH SCHEMA SEMANTICS

- `coverage`: checklist of every scene beat, frame, dialogue line, reading-order turn, and sound cue represented.
- `logic_checks`: checks for page pacing, beat/frame attachment, lettering placement, and visual continuity.
- `scene_id`: exact approved scene being composed.
- `pages`: 2–4 image-first pages for that scene; no video clips.
- `pages[].id`: stable page identity, normally `page_<scene_id>_<number>`.
- `pages[].number`: contiguous one-based reading order.
- `pages[].beats`: exact scene beat IDs assigned once across the batch, in story order.
- `pages[].frames`: approved image/frame IDs belonging to one of the page's beats.
- `pages[].dialogue_map`: machine-readable placement of approved dialogue into panels/balloons; preserve speaker and wording.
- `pages[].onomatopoeia_cues`: intentional visible sound words tied to an action, not filler decoration.
- `assumptions`: disclose pacing/layout choices that do not alter story facts.

Healthy output preserves film-complete story coverage while converting it into readable, continuous image pages.
