# Frame Director — exact output contract

Return one JSON object, with no Markdown fence, prose, additional keys, or placeholders. The envelope is always `{"agent_role":"image_director","status":"ready","result":...}`.

For a new frame, `result` has exactly five fields:

```json
{"status":"render_frame","chronology_context":{},"prompt":"...","reference_ids":[],"model":"..."}
```

- `chronology_context` is one complete object copied exactly from `STORY_SLICE.chronology_context`. Do not summarize it, merge objects, or emit a slot ID.
- `prompt` is a nonempty, complete image-generation instruction for that one instant. If `reference_ids` includes a prior generated frame, place that ID first and start `prompt` exactly with `Edit image, get new.` The result is a new image artifact.
- `reference_ids` is an ordered array of distinct artifact IDs attached in this turn. It may be empty. Do not name a catalog item, PDF, thumbnail, or prior frame that is not attached as an eligible image.
- `model` is exactly one configured image model ID from `EXECUTION.operation_options`.

To end the sequence early or at its ceiling, return exactly:

```json
{"agent_role":"image_director","status":"ready","result":{"status":"sequence_complete"}}
```

`sequence_complete` is the sole completion branch. Do not return `finished`, `omit`, a frame direction with no render, a future shot list, a review verdict, or an approval status. Mechanical failures are reported by the worker; do not fabricate a successful render in this response.
