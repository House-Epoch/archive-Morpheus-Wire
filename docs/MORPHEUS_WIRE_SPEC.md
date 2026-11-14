---
permalink: luna-portal/repos/morpheus-media/docs/morpheus-wire-spec
title: MORPHEUS_WIRE_SPEC
type: note
---

# MORPHEUS WIRE — BUILD SPEC (toward contract v0.2)
Derived from the Master Plan board + `STORYHOUSE_CONTRACT.md`. Board wins on conflict. Status: [KEEP] [CHANGE] [BUILD] [DELETE].

## A. Role
Media engine: auth, providers, pricing estimates, approval, generation, compositing, stitch + render, delivery. Agent presents widgets and talks; code does everything mechanical. Keeps no story graph.

## B. Today (audited)
[KEEP] OAuth 2.1 server; provider OAuth client (Higgsfield, Runway; user's own accounts, sealed tokens); hosts tier 1/2/3; waves + approval; `link_node_media`, `run_link_media`, `list_node_media`, `unlink_node_media`; `set_master_audio`, `set_clip_audio`; media upload/delivery.
[DELETE] `graph_node, save_graph, run_graph_batch, read_graph, query_graph, get_chr_window_graph`, `vault_*`, background agent tasks, raw documents tools (`list_documents`, `read_document`, `write_document`). Read Story Atom via `story_atom_*`.

## C. Contract work
[CHANGE] `link_node_media` / `run_link_media`: + `workspace_id, time_point, rebase`.
[CHANGE] `estimate_wave / request_wave_approval / read_wave` → driven by `required_media(workspace)` from Story Atom.
[BUILD] call `raise_flag` on every failure; consume `stale_set`; apply `rebase_choices`; send `frame_flag`.
[BUILD] service token client. No credit ledger; estimates only (rule 12).
[BUILD] usurper handling (rule 14): newest request current, earlier results into version history.

## D. Skills
[CHANGE] 7 EXPLORE + MEDIA STYLE TRIAL · 13 GENERATE REFERENCES (rename from reference-plates) · 12 GENERATE STORYBOARDS · 18 VIDEO · 19 COMIC PAGES · 20 AUDIO. [BUILD] 10 FRAME EDIT · 24 EDITOR. Each ends: review vs graph node → savings banner → download → navigator.
[DELETE as prompts] provider execution, media style / STYLE REFERENCE, auto-tagging, sheet stitch, visual review, orchestrator, output routing, identity tagging.

## E. Code
1 provider execution engine (route config, flags) · 2 pricing from required media · 3 sheet stitch (cap 9, priority-drop; from `compose_ingredient_sheet` / `prepare_board_ingredients`) · 4 shot layout sheet 2×2 2016×1134 · 5 grid cutter (cut inside the guide lines → four 1008×567) + upscale · 6 director board compositor 5040×2160 (internal) · 7 style transfer · 8 assembly: FFmpeg stitch + render (clips, A1, VO, narration, bar cuts); no full editing · 9 re-execution of stale sets · 10 budget ceiling from estimates · 11 savings from estimates · 12 tags stamped at generation, unmarked originals + CDN WebP · 13 renames: media_style_sample.

## F. Route table
cast_turnaround nano_banana_2_1 16:9 2048×1152 (fb gpt_image_2_5 flare) · cast_identity_variant / cast_state nano 16:9 · location_topdown_draft nano 16:9 text · location_icon nano 1:1 · location_topdown_final nano 16:9 img1 icon img2 draft · sublocation_perspective nano 1:1 · location_state nano 16:9 · prop_grid nano 1:1 cells · media_style_sample soul_2 16:9 2k fb z_image · style_transfer nano · scene_shots nano 16:9 (layout sheet → location → cast → prop → style ref) · frame_regenerate / frame_edit nano, workspace aspect (no fixed ratio) · comic_page gpt_image_2_5 flare high 2:3 fb nano · clip seedance_2_5 omni_reference 480p audio (director board → location → cast → prop → style ref → grounding video, optional; ≤30 s, last time point 6 s) fb grok_video_v15 · clip_edit seedance video_edit fb kling · voiceover/narration text2speech_v2 elevenlabs fb seed_audio.
Costs: Soul 2 1 · Z Image 0.15 · GPT edit 0.5 · cover 2.75 · comic page 0.25 · Nano 1.5/2/3 · Seedance 3/s · Grok 2.5/s · VO 0.15.

## G. Widgets
[BUILD] APPROVE · FRAME REVIEW · KEEP/REDO · STYLE TRIAL grid · SAVINGS banner · DOWNLOAD (download + flag/rebase forms are Story Atom's).

## H. Build order
1 delete graph/vault tools, read via story_atom_* · 2 service token · 3 provider engine + flags · 4 APPROVE from required_media · 5 references + sheet stitch · 6 layout sheet → cut → frame review → edit · 7 director board → video · 8 comic, audio, assembly · 9 style transfer, re-execution, ceiling, savings, usurper · 10 editor · 11 renames · 12 acceptance test on Julie.

## I. Deployment (see DEPLOYMENT_PLAN.md)
[BUILD] morpheuswire-homepage = Story House wrapper at brand domain /mcp: one link for every host; OAuth discovery passed through to morpheus-cloud-mcp; merged tools/list; routed tools/call over *.railway.internal; widgets from the Story Atom SDK; host detection (core/hosts.js) picks behaviour.
[DELETE] Supabase story tables: mwcp_graph_nodes/edges, mwcp_story_nodes/edges/node_versions, mwcp_documents/document_versions, mwcp_vault_queries, mwcp_agent_tasks, mwcp_level_pass (test data).
[BUILD] shared Railway variables: SUPABASE_URL, SUPABASE_SECRET_KEY, SERVICE_TOKEN, SA_INTERNAL_URL, SA_SDK_INTERNAL_URL, MW_INTERNAL_URL.
[CHANGE] morpheus-cloud-mcp becomes private behind the wrapper; point Claude/ChatGPT connectors at brand /mcp.
[KEEP] Morpheus Wire MCP SDK repo untouched; its Railway service is handed to the Story Atom SDK.