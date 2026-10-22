# R0 parity inventory

Status: initial source-based inventory; all listed target acceptance checks are **NOT RUN**. Dispositions are planning classifications, not implementation claims. Source references are the frozen commits in `SOURCE_FREEZE.json`. `PARITY_DIFF.json` adds a normalized registration readback from the pinned Story Atom core (19 tools), SDK aliases (17), SDK native-media allowlist (28), and composed Morpheus registrations (42, including imported `styleImportTool`). It enumerates source names missing from the SDK adapter and versioned local runtime; it does not claim semantic parity.

## Existing Electron / local MCP surface

| Current stage or capability | Disposition | Planned local target | Acceptance evidence required later |
|---|---|---|---|
| Local project discovery/open/read/write (`core/local_project.py`) | preserve | Project-file authority plus versioned local MCP | Open an existing project read-only, round-trip project metadata and verify checksums. |
| Embedded Story Atom graph engine and legacy graph MCP (`pipeline/storyatom`, `mcp/morpheus_mcp_server.py`) | preserve | Compatibility adapter then versioned local-MCP graph tools | Read existing graph; import into a copied fixture; restart and verify same graph revision and edges. |
| Local pipeline stages: `story`, `world`, `scenes`, `shots`, `stitch`; paid stages `moodboard`, `references`, `cover`, `frames`, `video`, `voiceover`, `clip_edit`; MCP dispatch aliases `production_prepare`, `reference_generation`, `frame_generation`, `video_generation`, `stitch_video` | preserve | Local scheduler with explicit alias mapping; paid stages remain approval-gated | Run each accepted stage/alias against a fixture; prove outputs, persisted state, approval gate, cancellation and process cleanup. |
| Story Atom wave groups: Stage 1 waves `1, 2, 2.2, 2.5, 2.7, 3, 3.2, 3.4, 3.5`; Stage 3 `4, 5`; Stage 4 `6, 7, 8`; video `9, 10, 11` | preserve | Durable local PREGRAPH/run manifest and one coordinator graph import | For every wave, record exact source/model, status, output hash and retry; prove only coordinator writes graph. |
| Legacy Story Atom/Morpheus tools: `morpheus_propose_story_delta`, `morpheus_direct_framing`, `morpheus_dispatch_pipeline_stage`, `morpheus_stream_realization`, `morpheus_extract_story_entities`, `morpheus_generate_story_bible`, `morpheus_ingest_dropbox_reference`, `morpheus_tag_character_reference`, `morpheus_update_story_node`, `morpheus_audio_sync_timeline`, `morpheus_render_catalog_pdf`, `morpheus_render_storyboard_pdf`, `morpheus_get_shot_continuity`, `morpheus_tune_frame_anchor`, `morpheus_plan_director_boards`, `morpheus_surgical_video_edit`, `morpheus_graph_node`, `morpheus_inspect_video_for_edit`, `morpheus_review_dialogue`, `morpheus_list_voices`, `morpheus_generate_voiceover`, `morpheus_set_master_audio`, `morpheus_questionnaire`, `morpheus_get_project_context` | preserve | Local equivalents in `contracts/local-mcp/v1`; map behavior and data fields before replacement | One real local fixture call per accepted operation; exact state/readback and no unexpected network. |
| Media paths, local state and media processing | preserve | Project-relative artifacts and durable local receipts | Hash, link, reopen and reconcile one fixture asset; traversal and oversize inputs rejected. |
| Electron shell, Graph/Video UI and Remotion editor | preserve | Existing shell with later local runtime integration | Packaged fixture interaction and render only after later phase authorization. |

## Frozen Story Atom cloud tools requested for local replacement

Frozen source: `storyatom-cloud-mcp@7daa83ce17c476923e1b1dbf39bd0765e1af859b`, `service/sa/tools.mjs`. Each named tool is classified `replace` with a local, durable equivalent planned; none is ported in this R0 task. Acceptance for every mutating tool requires expected-revision behavior, idempotent retry, source-provenance receipt and readback. Read tools require project-scoped reads that survive restart.

| Tool names | Disposition | Acceptance evidence required later |
|---|---|---|
| `story_atom_start`, `story_atom_next`, `story_atom_submit`, `story_atom_run` | replace | Start/resume and persist source, run state and job/attempt receipts across process restart. |
| `story_atom_change`, `story_atom_find`, `story_atom_node`, `story_atom_window`, `story_atom_source`, `story_atom_add_source`, `story_atom_skill` | replace | Local graph read/write and source slices round-trip with project, revision and provenance. |
| `story_atom_projects`, `story_atom_workspace`, `story_atom_flags`, `story_atom_rebase` | replace | Local projects, workspace scope, flags and rebase choices persist; destructive operations are recoverable. |
| `story_atom_approval`, `story_atom_approve`, `story_atom_press`, `story_atom_frame_review` | replace | Approval and frame-review flows bind exact payload; user action required before any paid provider job. |

## Frozen Morpheus cloud surface

Frozen source: `morpheus-cloud-mcp@83d73be9a99d84e2d70b49838d70aa1565026f98`, `src/core/tools/{system,doctrine,media,execution,waves,flags,audio,compose}.js` plus `src/core/execution/host-style-import.js`. Every named local product capability is classified `replace`; cloud service and widget plumbing are `defer`.

| Capability family and exact tool names | Disposition | Planned local target / later proof |
|---|---|---|
| System and doctrine: `service_status`, `get_profile`, `get_agent_policy`, `get_skill`, `get_workflow_contract`, `get_stage_doctrine`, `list_workflow_instructions`, `read_workflow_instruction`, `list_provider_tools`, `get_provider_tool_schema` | replace | Local, versioned read-only capability contract; compare every returned item with the frozen source contract. |
| Media: `list_media_providers`, `list_media`, `reserve_media_upload`, `finalize_media_upload`, `select_media`, `refresh_media_preview`, `get_media_delivery`, `link_node_media`, `list_node_media`, `unlink_node_media`, `run_link_media`, `import_style_reference` | replace | Local file/media adapter; bounded import, stable asset ID, checksum and graph association receipts. |
| Provider execution: `prepare_provider_job`, `read_provider_job`, `execute_provider_job`, `collect_provider_job`, `cancel_provider_job`, `recover_provider_job`, `get_execution_updates` | replace | Local durable job state; only an accepted Higgsfield exception may call outbound service, and only after approval. |
| Waves and approvals: `estimate_wave`, `request_wave_approval`, `read_wave`, `rebase_choices`, `frame_flag`, `raise_flag` | replace | Local wave/flag/approval state; exact graph revision and one-time user approval. |
| Audio: `set_master_audio`, `set_clip_audio` | replace | Project-relative audio files and timeline state with media hashes and restart readback. |
| Composition: `plan_boards`, `compose_board_sheets`, `compose_director_board`, `prepare_style_transfer`, `assemble_workspace`, `import_style_reference` | replace | Local compositions from existing project artifacts; no paid operation in R0. |
| Supabase/RPC/object storage, cloud MCP auth and remote widget resources | defer | Excluded from local runtime. No cloud call in local acceptance path. |

## R0 coverage gaps

This inventory records observed surfaces, but does not claim full tool parity. Sol must compare it against exported tool registrations in the frozen source trees and require an explicit disposition and acceptance check for every missing endpoint, Electron stage, package/runtime behavior and cloud-only item before accepting R0.
