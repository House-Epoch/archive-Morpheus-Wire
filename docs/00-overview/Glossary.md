---
aliases: [glossary, terms, vocabulary]
tags: [type/reference, project/morpheus-wire]
updated: 2026-09-10
---
# Glossary

| Term | Meaning |
|---|---|
| **Story Atom (SA)** | The vendored story engine (`vendors/story_atom`). Authors world, cast, scenes, beats, frames, pages and the media leaves. Runs as a subprocess. |
| **Wave** | One Story Atom authoring pass (1 … 11). Stages are sets of waves. |
| **Stage** | A Morpheus job that runs a wave set and/or a render: outline, preproduction, references, script, frames/pages, video, export. |
| **Gate** | A human approval between stages: outline, entity, references, script, timeline, video. |
| **cid** | Story Atom's content id for a node (`cast_…`, `loc_…`, `frame_…`, `panel_…`, `page_…`). Every Morpheus render is keyed by cid. |
| **Picture** | A drawn unit: a film `frame_` or a comic `panel_`. Comic production unit is the panel; a page is a later composition of accepted panels. |
| **PanelIntent** | Story Atom coverage for one comic panel: `chr_` or `chr_` span, dialogue, state, movement, page membership. Morpheus Panel Director consumes it; it does not invent slots. [[ADR-012 Comic panel and page direction]]. |
| **PagePlan** | Morpheus presentation plan for one page or spread: slot geometry, splash/spread, eye path, balloon/caption strategy. Not a second story graph. |
| **Media leaf** | `image_<picture>`, `sound_<picture>`, `video_<picture>` under `media_<picture>`: the prompts and inputs a handler renders from. |
| **Generation package** | `graph/generation_packages.<scope>.json`: the render manifest for a stage, with `provider_ready` flags and the authoring revision. |
| **Authoring revision** | The hash Story Atom assigns to the authored graph; paid work is fenced to one revision. |
| **Production state** | `graph/production_state.json`: Morpheus-owned record of what was rendered for which cid, status, artifact pointers. |
| **Handler** | A provider binding that renders one kind of item (`cast_image`, `location_grid`, `frame`, `video_clip`, `restyle_image`). |
| **Spend plan / authorization** | The priced, immutable statement of what a stage may render and pay for; required before any provider call. |
| **Fence** | The per-project lease in `morpheuswire_project_execution_fences`; one worker owns a project at a time. |
| **Claim** | A worker taking a queued job through the claim RPC. |
| **Terminal class** | `retry_transient`, `needs_input`, `delivered_with_warnings` — the only three ways a job ends. |
| **Sidecar** | The per-project FastAPI runtime process the gateway used to spawn (being retired), and the worker's co-located internal generation server. |
| **Bridge routes** | Gateway-native project API under `/bridge/…` (no sidecar). |
| **Runtime proxy** | `/runtime/{id}/…` and `/api/projects/{id}/…` routes proxied to a sidecar (being retired). |
| **Scaffold** | The set of project files the gateway hydrates from Storage for a read (being retired with the sidecar). |
| **Asset index** | `morpheuswire_project_assets`: the authoritative list of Storage objects per project. |
| **Signed URL** | Time-limited Supabase Storage URL the browser loads media from. |
| **CR** | Credit. 1 CR = $0.10 at pay-as-you-go. |
| **Post-paid item billing** | Charging per rendered item as it lands, against a durable artifact hash; no holds. |
| **v5 / v3 graph** | The retired Morpheus-side narrative graphs (`narrative_graph.v5.json`, `narrative_graph.json`). Removed 2026-09-03. |
| **Ensemble engine** | The retired in-process authoring engine (`pipeline/ensemble/runner.py`) that wrote the v5 graph. Removed 2026-09-03. |
| **SpatialLang / native3d** | The retired optional 3D previz lane. Removed 2026-09-03. |
| **Morpheus (agent)** | The Studio's assistant; a graph agent over Story Atom with the tool surface in `pipeline/llm/project_tools.py`. |
| **Deferred item** | A variant package with `provider_ready:false`; listed, not blocking. |
| **Operator upload** | A user-uploaded reference still that is identity truth and is never regenerated. |
| **Director agent** | A per-unit Grok call in Morpheus that turns Story Atom intent plus already-rendered media into the prompt actually sent. Film: Frame Director / Clip Director. Comic: Panel Director then Page Director ([[ADR-012 Comic panel and page direction]]). [[ADR-009 Director agents steer prompts on the Morpheus side]]. |
| **Callsheet** | Contact sheets (JPEG + legend) and a PDF of every rendered frame, labelled by frame id, under `reports/callsheet/`; an LLM input for the frame director, never a provider input. |
| **Render instruction** | The prompt a handler actually sends: the authored leaf inside the style/preset envelope, or from the second frame on the director's validated correction of it. Both are stamped in production state. |
