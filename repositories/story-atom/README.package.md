---
permalink: luna-portal/repos/story-atom/readme.package
title: README.package
type: note
---

# Story Atom

One folder. Copy it and you have everything: the tool and its display options.

## The tool — `service/`
Node service. `node service/server.mjs` serves:
- `POST /mcp` — MCP (JSON-RPC). Outside hosts: open_workspace / story_atom_projects, story_atom_start (ingest only), story_atom_pregraph_start (the one-call graph build), story_atom_run (poll), the Graph Note tools, story_atom_skill. story_atom_next and story_atom_submit belong to the build engine and the Studio and are not listed for other hosts (a call is refused with WINDOW_FLOW_RETIRED).
- `GET /events` — live server-sent events (run-start, job-done, stage-finished, run-finished)
- `/api/runs` — runs, status, graph, control

`story_atom_start` (ingest only; then call `story_atom_pregraph_start {project_id}` and poll `story_atom_run {run}`) accepts an attached PDF or screenplay as `source_path` (a URL is fetched and parsed server-side; a local path only in non-isolated deployments), as the ChatGPT `openai/fileParams` file object in `file`, or as inline `text`. PDFs and UTF-8 text scripts are parsed in memory; the PDF binary is not saved. Existing run storage keeps the extracted text so interrupted runs can resume.

Config (env): `PORT` (7788), `SA_BASE_DIR` (reserved for the local API), `SA_RUNS_DIR` (default ./story-atom-data/runs), `SA_DATA_DIR` (default ./story-atom-data), `SA_SKILL_PATH`.
The service records nothing about itself; telemetry and UI mirroring belong to whoever listens to `/events`.

## The skill — `skill/SKILL.md`
The operating procedure agents receive. Any MCP client: register `http://<host>:7788/mcp`, then
"Run Story Atom on this script."

## Display — `display/`
Embeddable components, each a standalone package (`npm install && npm run build`):
- `graph-navigator/` — physics graph, time bar, in-view slider, live incremental sync
- `source-view/` — the source text with time-point divisions, linked to the navigator window