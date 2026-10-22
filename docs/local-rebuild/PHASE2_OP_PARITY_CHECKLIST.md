# Phase 2 operation dispatch checklist

Evidence: `evidence/phase2/operation-dispatch-results.json`; disposable project `operation-dispatch-project-1a7f9332b0`.

| Pinned operation | Result | Classification | Local behavior and evidence |
|---|---|---|---|
| `graph_import` | PASS | semantic | Operation returned local result: ok. |
| `story_atom_add_source` | PASS | semantic | Persisted graph mutation; revision 2; node source-ecbbf34c4ae741de9876a3ee4d806ed5. |
| `story_atom_approval` | PASS | semantic | Persisted graph mutation; revision 3; node approval_state-14b2b065bb624ff990a949c87a707de1. |
| `story_atom_approve` | PASS | semantic | Persisted graph mutation; revision 4; node approval_state-75eb8129ee624ed2a5009c68ac9e3da6. |
| `story_atom_change` | PASS | semantic | Persisted graph mutation; revision 5; node updated existing node. |
| `story_atom_find` | PASS | read-back | Read current project graph; revision 5; response has 5 matching records. |
| `story_atom_flags` | PASS | semantic | Persisted graph mutation; revision 6; node flag-14b1dd0afa214468a83d911615a066be. |
| `story_atom_frame_review` | PASS | semantic | Persisted graph mutation; revision 7; node frame_review-2d83419a636e4572872b3954f40cf66d. |
| `story_atom_next` | PASS | semantic | Operation returned local result: pending. |
| `story_atom_node` | PASS | read-back | Read current project graph; revision n/a; response has 0 matching records. |
| `story_atom_press` | PASS | semantic | Persisted graph mutation; revision 9; node widget_press-d16a870d4b2840ce92e33eef6f177a9b. |
| `story_atom_projects` | PASS | read-back | Read current project graph; revision 9; response has 0 matching records. |
| `story_atom_rebase` | PASS | semantic | Persisted graph mutation; revision 10; node rebase-940e7899e6ad40d79d2b5a61604eefb5. |
| `story_atom_run` | PASS | semantic | Operation returned local result: idle. |
| `story_atom_skill` | PASS | semantic | Operation returned local result: ok. |
| `story_atom_source` | PASS | read-back | Read current project graph; revision n/a; response has 0 matching records. |
| `story_atom_start` | PASS | semantic | Persisted graph mutation; revision 11; node ingest_run-a5d7effe2d5346c09dcb4db8fd58a8f7. |
| `story_atom_submit` | PASS | semantic | Persisted graph mutation; revision 13; node workflow_state-1a1efea6ec1943bc9c284e5161e959ef. |
| `story_atom_window` | PASS | read-back | Read current project graph; revision 13; response has 4 matching records. |
| `story_atom_workspace` | PASS | semantic | Persisted graph mutation; revision 14; node workspace-25636123889a41c3862d3d804d8f47f4. |
| `get_approval_state` | PASS | read-back | Read current project graph; revision 14; response has 0 matching records. |
| `get_connection_status` | PASS | read-back | Read current project graph; revision 14; response has 0 matching records. |
| `get_frame_review_state` | PASS | read-back | Read current project graph; revision 14; response has 0 matching records. |
| `get_media_delivery` | PASS | read-back | Read current project graph; revision 14; response has 0 matching records. |
| `get_profile` | PASS | read-back | Read current project graph; revision 14; response has 0 matching records. |
| `get_project_state` | PASS | read-back | Read current project graph; revision 14; response has 0 matching records. |
| `get_skill` | PASS | read-back | Read current project graph; revision n/a; response has 0 matching records. |
| `get_workflow_contract` | PASS | read-back | Read current project graph; revision 14; response has 2 matching records. |
| `list_documents` | PASS | read-back | Read current project graph; revision 14; response has 0 matching records. |
| `list_media` | PASS | read-back | Read current project graph; revision 14; response has 0 matching records. |
| `list_media_providers` | PASS | read-back | Read current project graph; revision 14; response has 0 matching records. |
| `list_node_media` | PASS | read-back | Read current project graph; revision 14; response has 0 matching records. |
| `list_projects` | PASS | read-back | Read current project graph; revision 14; response has 0 matching records. |
| `open_project` | PASS | read-back | Read current project graph; revision 14; response has 0 matching records. |
| `open_workspace` | PASS | read-back | Read current project graph; revision 14; response has 0 matching records. |
| `service_status` | PASS | read-back | Read current project graph; revision 14; response has 0 matching records. |
| `verify_workspace` | PASS | read-back | Read current project graph; revision 14; response has 0 matching records. |
| `cancel_provider_job` | PASS (fails closed) | local_unavailable limitation | local_unavailable: operation requires a paid or remote provider |
| `collect_provider_job` | PASS (fails closed) | local_unavailable limitation | local_unavailable: operation requires a paid or remote provider |
| `compose_board_sheets` | PASS | semantic | Persisted graph mutation; revision 15; node director_board-10f5240bf0f747c88456b08f53bc7ab2. |
| `compose_director_board` | PASS | semantic | Persisted graph mutation; revision 16; node director_board-8434d406d57442e3b9865c100277c5be. |
| `estimate_wave` | PASS (fails closed) | local_unavailable limitation | local_unavailable: operation requires a paid or remote provider |
| `execute_provider_job` | PASS (fails closed) | local_unavailable limitation | local_unavailable: operation requires a paid or remote provider |
| `get_agent_policy` | PASS | read-back | Read current project graph; revision n/a; response has 0 matching records. |
| `get_execution_updates` | PASS | semantic | Operation returned local result: ok. |
| `get_provider_tool_schema` | PASS | semantic | Operation returned local result: ok. |
| `get_stage_doctrine` | PASS | read-back | Read current project graph; revision n/a; response has 0 matching records. |
| `import_style_reference` | PASS (fails closed) | local_unavailable limitation | local_unavailable: operation requires a paid or remote provider |
| `link_node_media` | PASS | semantic | Persisted graph mutation; revision 17; node media_link-ea72201ac10d48c5b442d24fb97d0004. |
| `list_provider_tools` | PASS | semantic | Operation returned local result: ok. |
| `list_workflow_instructions` | PASS | read-back | Read current project graph; revision n/a; response has 0 matching records. |
| `plan_boards` | PASS | semantic | Persisted graph mutation; revision 18; node director_board-6ad0368b12174f7a80f14ffa9296049e. |
| `prepare_provider_job` | PASS (fails closed) | local_unavailable limitation | local_unavailable: operation requires a paid or remote provider |
| `prepare_style_transfer` | PASS (fails closed) | local_unavailable limitation | local_unavailable: operation requires a paid or remote provider |
| `read_provider_job` | PASS (fails closed) | local_unavailable limitation | local_unavailable: operation requires a paid or remote provider |
| `read_wave` | PASS | read-back | Read current project graph; revision 18; response has 2 matching records. |
| `read_workflow_instruction` | PASS | read-back | Read current project graph; revision n/a; response has 0 matching records. |
| `recover_provider_job` | PASS (fails closed) | local_unavailable limitation | local_unavailable: operation requires a paid or remote provider |
| `request_wave_approval` | PASS | semantic | Persisted graph mutation; revision 19; node approval_request-d82f81301b2341c1a7e90411aefb1ca1. |
| `assemble_workspace` | PASS | semantic | Persisted graph mutation; revision 20; node workspace-977d4a0e1c9441e2966681ac4f0d85d9. |
| `finalize_media_upload` | PASS (fails closed) | local_unavailable limitation | local_unavailable: operation requires a paid or remote provider |
| `frame_flag` | PASS | semantic | Persisted graph mutation; revision 21; node flag-6db30344a68f46ae81873d10ceea3479. |
| `raise_flag` | PASS | semantic | Persisted graph mutation; revision 22; node flag-2b16390f64344cd985909aee603435aa. |
| `rebase_choices` | PASS | read-back | Read current project graph; revision n/a; response has 0 matching records. |
| `refresh_media_preview` | PASS | semantic | Persisted graph mutation; revision 23; node media_preview-2dd5323b59e242b5b8fa486579991dff. |
| `reserve_media_upload` | PASS (fails closed) | local_unavailable limitation | local_unavailable: operation requires a paid or remote provider |
| `run_link_media` | PASS | semantic | Persisted graph mutation; revision 24; node media_link_run-0016374078c74f91b14fa205a458a82f. |
| `select_media` | PASS | semantic | Persisted graph mutation; revision 25; node media_link-888339cbaa124a4798f140a8685ba403. |
| `set_clip_audio` | PASS | semantic | Persisted graph mutation; revision 26; node audio-f498dcaee7b44633ad288bd786d5d187. |
| `set_master_audio` | PASS | semantic | Persisted graph mutation; revision 27; node audio-f5407f79bf394c5fa7d950be4a681afa. |
| `unlink_node_media` | PASS | semantic | Persisted graph mutation; revision 28; node media_link-a9884c9a21ef4238b93ff948288f867d. |
| `graph_export` | PASS | read-back | Read current project graph; revision 28; response has 28 matching records. |
| `graph_export_reopen_readback` | PASS | read-back | Reopened canonical graph: revision 28, 28 nodes. |

## Bulk graph operations

| Operation | Result | Evidence |
|---|---|---|
| `graph_import` | PASS | Actual import call and revision are in dispatch results. |
| `graph_export` | PASS | Canonical project graph returned by the local store. |
| `graph_export_reopen_readback` | PASS | Store reopened and graph read back after operations. |

Classification describes the local behavior exercised; it does not claim byte-for-byte or full cloud semantic parity. Remote provider execution and remote-only upload/style operations are explicitly unavailable in local mode.
