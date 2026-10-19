> DECIDED WITH NIK (2026-10-19, interrupted source preparation): after a service restart during source preparation, resume automatically using the persisted input and the same run id, without duplicating source, time points or graph writes. Preserve the host-filled form loop; this does not authorize a server-side reasoning agent.
> DECIDED WITH NIK: nothing is in production; every service is in development and was only used for testing. No freeze or ordering is needed: migrate everything in parallel, drop old tables freely, replace it all. This build is the move to production.

# 07 · DEPLOYMENT v0.3

Railway project `morpheuse-wire` (20c05602-a62b-42ce-88a0-dddac63a07a2), env production, us-west2.

## Target
- **web-home** (morpheuswire-homepage) = STORY HOUSE WRAPPER at brand domain `/mcp`. ONE link for every host; combined tool list; host detection; routes to private services; OAuth proxied to Morpheus; widgets from Story Atom SDK. Volume /data stays (beta downloads).
- **storyatom-cloud-mcp** (PRIVATE): graph, forms, validator, flags, workspaces, stale/rebase. Storage fs JSON → Supabase `sa_*`.
- **morpheus-cloud-mcp** (PRIVATE behind wrapper): OAuth server, provider connectors (Higgsfield `https://mcp.higgsfield.ai/mcp`, Runway `https://mcp.runwayml.com/mcp`, tokens AES-256-GCM via PROVIDER_TOKEN_KEY), route table, jobs, compositors, assembly.
- **Story Atom SDK** (was morpheus-cloud-sdk service): disconnect from morpheuswire-cloud-sdk repo (repo untouched), rename, connect new `storyatom-cloud-sdk` repo; serves widgets.

## Supabase (one project)
KEEP `mwcp_`: projects, clients, codes, tokens, connections, provider_*, media, node_media, execution_*, waves, receipts, requests, selections.
DROP `mwcp_`: graph_nodes/edges, story_nodes/edges/node_versions, documents/document_versions, vault_queries, agent_tasks, level_pass.
NEW `sa_`: sources, time_points, nodes, edges (born_from), node_versions, workspaces, flags, runs — keyed to `mwcp_projects.id`, multi-user.
NEW `sh_observations` (see 08 §11).

## Shared variables
SUPABASE_URL · SUPABASE_SECRET_KEY · SERVICE_TOKEN · SA_INTERNAL_URL · SA_SDK_INTERNAL_URL · MW_INTERNAL_URL

## Build order
1 delete storyatom-pregraph-test + its volume, unattached web-volume, redis-volume · 1b repoint SDK service → storyatom-cloud-sdk, rename Story Atom SDK · 2 Story Atom `samo` (already holds test-branch runtime) → fix failing deploy · 3 shared variables · 4 drop Morpheus story tables · 5 create sa_* tables · 6 Story Atom storage adapter fs → Supabase · 7 service token, private networking only · 8 Morpheus deletes graph/vault/documents/agent tools; reads via handoffs; media link fields · 9 raise_flag / stale_set / required_media / rebase_choices / frame_flag · 10 web-home /mcp wrapper (OAuth pass-through, merged tool list, routing, widgets, observers) · 11 brand domain /mcp, point connectors there · 12 smoke test: connect → project → source → APPROVE → reference → link → forced-failure flag. THEN: agent serving through the wrapper (AGENT.md, skills, reinforcement).

Note: morpheus `main` auto-deploys; test on `samo` by repointing services, merge only when green.

## Story Atom down (decided with Nik)
- Morpheus Wire finishes any job already running and stores the result (held for linking once Story Atom returns). It starts nothing new while Story Atom is unreachable.
- Widgets show a "reconnecting" state. If Story Atom is unreachable for more than 1 minute, raise a flag.
- When Story Atom returns, Morpheus links the held results to their nodes and resumes the queue.
## Long-running tools (decided with Nik)
- Ingest and any long job run in the background: the tool returns immediately with a run id; the widget shows progress until done.
- COPY THE PROVEN PATTERN from the storyatom-pregraph-test Railway service (branch test/cloud-pregraph-loop, already merged into Story Atom samo). It worked in the hosts; reuse its request/return/poll loop as-is. Read and port that code BEFORE the pregraph-test service is deleted (build step 1).

## Acceptance test reset (decided with Nik)
- After the end-to-end acceptance test, a reset script deletes the test project (nodes, media, runs, flags) so the test can be rerun clean.