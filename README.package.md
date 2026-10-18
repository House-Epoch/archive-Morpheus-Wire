# Story Atom

One folder. Copy it and you have everything: the tool and its display options.

## The tool — `service/`
Node service. `node service/server.mjs` serves:
- `POST /mcp` — MCP (JSON-RPC): story_atom_start, story_atom_submit, story_atom_next, story_atom_runs, story_atom_skill
- `GET /events` — live server-sent events (run-start, job-done, stage-finished, run-finished)
- `/api/runs` — runs, status, graph, control

`story_atom_start` accepts either a directly attached PDF or screenplay text. For ChatGPT file attachments, the tool uses the `openai/fileParams` file object and downloads the temporary URL on the server. It does not require or accept a user filesystem path. PDFs and UTF-8 text scripts are parsed in memory; the PDF binary is not saved. Existing run storage keeps the extracted text so interrupted runs can resume.

Config (env): `PORT` (7788), `SA_BASE_DIR` (reserved for the local API), `SA_RUNS_DIR` (default ./story-atom-data/runs), `SA_DATA_DIR` (default ./story-atom-data), `SA_SKILL_PATH`.
The service records nothing about itself; telemetry and UI mirroring belong to whoever listens to `/events`.

## The skill — `skill/SKILL.md`
The operating procedure agents receive. Any MCP client: register `http://<host>:7788/mcp`, then
"Run Story Atom on this script."

## Display — `display/`
Embeddable components, each a standalone package (`npm install && npm run build`):
- `graph-navigator/` — physics graph, time bar, in-view slider, live incremental sync
- `source-view/` — the source text with time-point divisions, linked to the navigator window
