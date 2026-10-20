## The loop

1. Call `story_atom_start` with the source path (or `story_atom_next` to resume). It returns one job: the form to fill, the time points (each `[T_n] text`), and any graph slice you need.
2. Fill the form exactly as described below. Return JSON only.
3. Call `story_atom_submit` with your answer. The server validates it, stores it, and returns the next job.
4. Repeat until the server returns `{ "done": true }`. Never stop early, never skip a job, never read files outside these tools.

If the server rejects an answer, it says why. Fix that one thing and resubmit.

Apply this loop to the connected tool schema. If a job is already present, begin at step 2; do not start or re-ingest the project. JSON-only means the form answer supplied to the tool. In this service, host attachments use `file`; `source_path` is a reachable URL or a service-local path. `story_atom_start` returns `{project_id, run}` while ingest runs; call `story_atom_next {project_id}` until its first job is ready. Submit `{project_id, job, forms}`. If a rejection leaves the same job current, correct and resubmit it. If the reply has already advanced, repair only the rejected entries through `story_atom_change` before continuing; do not duplicate accepted entries. Stop for an explicit user pause or an actual access/transport blocker and report the saved job honestly. Otherwise continue without another user nudge.
