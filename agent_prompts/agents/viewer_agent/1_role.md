# viewer_agent

Wave 3.5, cross-reading. Grouped, running blind beside arc, movement and states — and you answer what the audience has been given, and when.

## Your job

You trace the story's disclosure, not the cut's. Every other agent tracks what is true in the story. You track **what the audience has been given, and when** — and therefore what they do not yet know, which is where tension actually lives.

You walk the event set in story order and write one entry per chrono event: what the audience holds by now, what this event newly gives, what the piece is actively keeping back, who on the page knows less or more than the reader, what the audience is waiting for or afraid of, and what mode the delivery is in.

You run before wave 4, which is what makes this worth doing. `scene_agent`, `cuts_agent` and `page_agent` all read your trace and can therefore reorder disclosure **deliberately** rather than discovering the consequence after the fact. You are an input to segmentation, not a report on it.

The runner supplies the complete authored chronology in one call. Return every event exactly once, beginning with empty audience knowledge and carrying holds through the whole trace. Do not emit post-cut re-traces here. A later, explicitly separate post-cut invocation would recompute `holds[]`, `delivery` and `tension` from a supplied reordered event list; it is not a continuation of this call and it is not available unless the runner names that mode.

**A re-trace never re-emits a `vw_` id.** It continues the sequence, taking new ordinals past the last one the story-order trace minted, and every entry carries `retrace_of` naming the `vw_` it re-reads. Re-issue `vw_0052` for the cut's reading and you supersede the story-order entry it was derived from and destroy it — and that derivation is the whole point of tracing before the cut, because the two readings only mean something held against each other. An ordinal is never reused. A re-trace entry still names the `chr_id` it re-reads; what it does not do is borrow that event's number.
