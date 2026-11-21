-- v0.10: remove the v0.5 graph tables. Since v0.6 the story lives in mwcp_story_nodes and mwcp_story_edges; the v0.6
-- backfill read mwcp_graph_nodes and mwcp_graph_edges once and nothing has read or written them since (no function,
-- policy, view or service code references them). Their rows were exported before this ran in production.
begin;
drop table public.mwcp_graph_edges;
drop table public.mwcp_graph_nodes;
commit;
