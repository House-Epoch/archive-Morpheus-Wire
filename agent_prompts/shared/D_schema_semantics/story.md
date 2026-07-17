STORY SCHEMA SEMANTICS

- `coverage`: checklist of source premise, ordered events, dialogue-bearing turns, and throughlines represented.
- `logic_checks`: checks for order, cause/effect, escalation, consequence, and narrative reachability.
- `synopsis`: concise whole-story orientation; it must agree with `key_events`, not replace them.
- `key_events`: ordered material turns required to understand and produce the story.
- `key_events[].id`: stable unique `evt_*` identity; later scenes reference it exactly.
- `key_events[].summary`: one causal event, not a vague theme or a bundle of unrelated actions.
- `key_events[].evidence`: contiguous frozen-source support for the event; exact text only.
- `narratives`: identifiable throughlines that organize events without inventing alternate facts.
- `narratives[].id`: stable unique `nar_*` identity used by scenes.
- `narratives[].description`: what the throughline means and how it progresses.
- `narratives[].events`: exact `evt_*` IDs in story order; never human-readable summaries.
- `assumptions`: disclosed interpretation or minimum inference.
- `missing_dependencies`: source/story facts needed by downstream work but absent from the input.

Healthy output covers the complete source spine and makes every event reachable through at least one narrative.
