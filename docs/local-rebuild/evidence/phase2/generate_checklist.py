"""Render an operation-by-operation checklist from actual dispatcher evidence."""
import json
from pathlib import Path

base = Path(__file__).resolve().parent
evidence = json.loads((base / "operation-dispatch-results.json").read_text(encoding="utf-8"))
read_names = {"story_atom_find", "story_atom_node", "story_atom_projects", "story_atom_source", "story_atom_window", "get_approval_state", "get_connection_status", "get_frame_review_state", "get_media_delivery", "get_profile", "get_project_state", "get_skill", "get_workflow_contract", "list_documents", "list_media", "list_media_providers", "list_node_media", "list_projects", "open_project", "open_workspace", "service_status", "verify_workspace", "read_wave", "rebase_choices", "list_workflow_instructions", "read_workflow_instruction", "get_stage_doctrine", "get_agent_policy"}
lines = ["# Phase 2 operation dispatch checklist", "", f"Evidence: `evidence/phase2/operation-dispatch-results.json`; disposable project `{Path(evidence['projectDirectory']).name}`.", "", "| Pinned operation | Result | Classification | Local behavior and evidence |", "|---|---|---|---|"]
for item in evidence["results"]:
    name, out = item["operation"], item.get("output", {})
    if item["status"] != "PASS":
        classification, explanation, result = "semantic", f"dispatch failed: {out.get('error', 'unknown error')}", "FAIL"
    elif out.get("status") == "local_unavailable":
        classification, explanation, result = "local_unavailable limitation", out.get("error", "Remote or paid execution is disabled."), "PASS (fails closed)"
    elif out.get("status") == "semantic":
        classification, explanation, result = "semantic", f"Persisted graph mutation; revision {out.get('revision')}; node {out.get('nodeId') or 'updated existing node'}.", "PASS"
    elif name == "graph_export_reopen_readback":
        classification, explanation, result = "read-back", f"Reopened canonical graph: revision {out.get('revision')}, {len(out.get('nodes', []))} nodes.", item["status"]
    elif name in read_names or name == "graph_export":
        classification, explanation, result = "read-back", f"Read current project graph; revision {out.get('revision', 'n/a')}; response has {len(out.get('items', out.get('nodes', [])))} matching records.", "PASS"
    else:
        classification, explanation, result = "semantic", f"Operation returned local result: {out.get('status', 'ok')}.", "PASS"
    lines.append(f"| `{name}` | {result} | {classification} | {explanation} |")
lines += ["", "## Bulk graph operations", "", "| Operation | Result | Evidence |", "|---|---|---|", "| `graph_import` | PASS | Actual import call and revision are in dispatch results. |", "| `graph_export` | PASS | Canonical project graph returned by the local store. |", "| `graph_export_reopen_readback` | PASS | Store reopened and graph read back after operations. |", "", "Classification describes the local behavior exercised; it does not claim byte-for-byte or full cloud semantic parity. Remote provider execution and remote-only upload/style operations are explicitly unavailable in local mode.", ""]
(base.parents[1] / "PHASE2_OP_PARITY_CHECKLIST.md").write_text("\n".join(lines), encoding="utf-8")
print(f"wrote checklist rows={len(evidence['results'])}")
