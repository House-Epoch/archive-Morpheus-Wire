---
permalink: luna-portal/repos/morpheus-media/docs/samo/09-repo-ownership
title: 09-repo-ownership
type: note
---

> DECIDED WITH NIK (ownership seams): Story Atom owns projects and users. Morpheus Wire keys everything off Story Atom's project ids (sa_* tables are NOT keyed to mwcp_projects; invert any such reference). Widgets call Story Atom only; Story Atom hands media jobs to Morpheus Wire over the private service token. Morpheus never invents or renames ids.

# 09 · REPO OWNERSHIP

| Agent | Repos | Builds |
|---|---|---|
| Story Atom agent | storyatom-cloud-mcp, new storyatom-cloud-sdk | forms for all 39 kinds + born_from, LEVEL DAG config, validator, Supabase sa_* + storage adapter, workspaces, flag bucket + raise_flag intake, stale_set (born_from cascade), required_media, rebase_choices, ingest stages 2/3/3B/4/5 prompts, all widgets (SDK), host adapter |
| Morpheus agent | morpheus-cloud-mcp, morpheuswire-homepage | delete graph/vault/doc/agent tools, route table (Nano primary), workspace-scoped waves, link_media fields (workspace_id, time_point, rebase), frame_flag, compositors (layout sheet, reference sheets, director board, style transfer), dissect/crop, assembly, editor execution (FFmpeg/Whisper timeline), cover_edit, web-home /mcp wrapper + OAuth proxy + host detection + observers |

Both work on branch `samo`. Each commit references the spec section it implements. Contract edits: bump version and update both copies of docs/samo.
Pending backlog carried in: skill-file model route sweep; confirm `npm test` on Morpheus after Nano change; style-transfer face drift review; deterministic splicing tool.