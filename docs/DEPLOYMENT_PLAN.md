---
permalink: luna-portal/repos/morpheus-media/docs/deployment-plan
title: DEPLOYMENT_PLAN
type: note
---

# STORY HOUSE — DEPLOYMENT PLAN (v0.2, up to the wrapper)
Mirrors the DEPLOYMENT section on the Master Plan board. Board wins. Copy in morpheus-cloud-mcp/docs.

## 1. Today (surveyed 2026-10-18), Railway `morpheuse-wire` production
| Service | Repo@branch | State | Storage |
|---|---|---|---|
| morpheus-cloud-mcp | morpheus-cloud-mcp@main | live | Supabase `mwcp_*`, OAuth server, provider connectors |
| morpheus-cloud-sdk | morpheuswire-cloud-sdk@main | live | same Supabase; tier-1 lane (Claude, ChatGPT) |
| web-home | morpheuswire-homepage@main | live | Express, Supabase beta tables, volume /data |
| storyatom-cloud-mcp | storyatom-cloud-mcp@main | FAILED | none |
| storyatom-pregraph-test | storyatom-cloud-mcp@test/cloud-pregraph-loop | temporary proof | JSON on volume |
Unattached volumes: web-volume, redis-volume. No shared variables. Story Atom has no Supabase code.

## 2. Target
- **One link for every host:** brand domain `/mcp` on **web-home** = Story House wrapper. Combined tool list; host detection picks behaviour; widgets for hosts that show them; calls routed privately; OAuth passed through to Morpheus.
- **storyatom-cloud-mcp** (private): graph, forms, flags, workspaces; storage on the shared Supabase.
- **Story Atom SDK** (private): the existing morpheus-cloud-sdk Railway service, disconnected from the Morpheus Wire MCP SDK repo (repo left untouched), renamed, connected to a new `storyatom-cloud-sdk` repo; serves the widgets.
- **morpheus-cloud-mcp** (private behind wrapper): OAuth, providers, jobs, compositors, assembly.
- **Supabase** (one, Morpheus Wire's): keep `mwcp_` auth/media/jobs tables; drop `mwcp_` story tables (test data); add `sa_*`.
- Services talk over `*.railway.internal` with `SERVICE_TOKEN` + user id.

## 3. Build steps
1. Delete `storyatom-pregraph-test` + its volume; delete web-volume, redis-volume.
1b. SDK service: disconnect repo, rename Story Atom SDK, connect `storyatom-cloud-sdk`.
2. Merge Story Atom test branch → main; fix the failing deploy.
3. Shared variables: `SUPABASE_URL, SUPABASE_SECRET_KEY, SERVICE_TOKEN, SA_INTERNAL_URL, SA_SDK_INTERNAL_URL, MW_INTERNAL_URL`.
4. Drop Morpheus story tables: `mwcp_graph_nodes/edges, mwcp_story_nodes/edges/node_versions, mwcp_documents/document_versions, mwcp_vault_queries, mwcp_agent_tasks, mwcp_level_pass`.
5. Create `sa_sources, sa_time_points, sa_nodes, sa_edges, sa_node_versions, sa_workspaces, sa_flags, sa_runs`, keyed to `mwcp_projects.id`.
6. Story Atom storage adapter fs → Supabase.
7. Service token; Story Atom and SDK private only.
8. Morpheus deletes graph/vault/documents/agent tools; reads via handoffs; media-link fields.
9. Handoffs: raise_flag, stale_set, required_media, rebase_choices, frame_flag.
10. web-home wrapper: OAuth pass-through, merged tools, routing, widgets from Story Atom SDK.
11. Brand domain `/mcp` on web-home; point all connectors (Claude, ChatGPT listing) there.
12. Smoke test: connect → project → source → APPROVE → reference → link → forced-failure flag.
Then: how agents are served through the wrapper.

## 4. Repo owners
- Story Atom agent: storyatom-cloud-mcp, storyatom-cloud-sdk (new).
- Morpheus agent: morpheus-cloud-mcp, morpheuswire-homepage (wrapper + domain).
- Morpheus Wire MCP SDK repo: untouched.