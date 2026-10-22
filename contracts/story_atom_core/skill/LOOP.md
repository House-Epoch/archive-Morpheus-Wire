## The loop

While the graph workflow is NOT SATISFIED, execute the returned next_action in this turn. Each accepted submit also returns the next job. Continue that job directly; a progress report, successful write, or finished ingest run is not graph completion.

1. Call `story_atom_start` only for a new source, or `story_atom_next` once to resume the saved project. Keep its project_id.
2. Read the returned instructions, verbatim source, forms and known references. Fill only the permitted form fields.
3. Call `story_atom_submit {project_id, job, forms}`. JSON-only means the tool's form answer, not the entire client conversation.
4. Inspect the reply and immediately perform its next_action. Use the nested next job directly; do not add a redundant next call after an accepted submit.
5. Finish only when the current graph workflow returns `done:true` and next_action.kind is `complete`. Then read back the same project's state and report validation, open review flags and counts separately. Graph completion is not approval or proof of media readiness.

next_action.arguments contains only known values. Its requires list identifies the source or filled forms you must supply; never submit placeholders or invent IDs. On ingestion `poll`, wait after_ms and call the indicated tool. A failed ingest requires the returned recovery, not another graph submission. A background run's done flag is scoped to ingestion.

If entries are rejected and the job advanced, repair only the rejected entries using `story_atom_change`; preserve accepted writes, then call `story_atom_next`. If the same job remains current, correct that job and resubmit it. For validator repair, use the listed problems, forms, node IDs and versions, then re-read. An accepted repair write is not completion.

Stop for an explicit user pause/cancellation, a missing user decision or approval, or an actual access, transport or host execution limit. Report the exact blocker and saved project/job without claiming a background continuation. If the skill is missing, read `story_atom_skill` and resume this same project. Otherwise continue without asking the user to say "continue".

For attached source, use `file` with the host upload mechanism; `source_path` is a reachable URL or service-local path. Ingest returns `{project_id, run}`; do not restart successful ingestion or create a replacement project.
