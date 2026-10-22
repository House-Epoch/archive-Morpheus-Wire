"""Execute real local dispatcher calls and retain sanitized fixture evidence."""
from __future__ import annotations

import json
from pathlib import Path
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from contracts.local_story_atom import LocalStoryAtom


BASE = Path(__file__).resolve().parent
PROJECT = BASE / f"operation-dispatch-project-{uuid4().hex[:10]}"
EVIDENCE = BASE / "operation-dispatch-results.json"


def main() -> None:
    PROJECT.mkdir(parents=True, exist_ok=True)
    (PROJECT / "fixture.bin").write_bytes(b"local phase2 media fixture")
    service = LocalStoryAtom(PROJECT)
    results = []
    latest_job = None

    def call(operation: str, arguments: dict) -> dict:
        nonlocal latest_job
        nonlocal start_id, start_status, next_job
        if operation == "story_atom_submit":
            if not latest_job:
                prior = next((item for item in results if item.get("operation") == "story_atom_next"), None)
                raise AssertionError(f"story_atom_submit requires earlier story_atom_next success; observed {prior}")
            pending = service.call("story_atom_next", {})
            arguments = {**arguments, "job": latest_job, "leaseId": pending["leaseId"], "forms": {"characters": [{"name": "Courier", "time_points": ["tp-001"]}]}, "expectedRevision": service.store.read()["revision"]}
        before = service.store.read()
        try:
            output = service.call(operation, arguments)
            after = service.store.read()
            assertion = ""
            if operation in service.UNAVAILABLE:
                raise AssertionError("unavailable operation unexpectedly returned a value")
            elif operation in service.READ_ONLY:
                assert before["revision"] == after["revision"], f"{operation} changed revision"
                if operation == "story_atom_node":
                    assert output.get("node", {}).get("id") == "scene-001"
                    assert output["node"].get("fields", {}).get("label") == "Station arrival Revised"
                    assertion = "returned imported scene-001 and its label at unchanged revision"
                elif operation == "story_atom_source":
                    assert output.get("sources", [{}])[0].get("id") == "tp-001"
                    assert output["sources"][0].get("fields", {}).get("text") == "A courier arrives at the station."
                    assertion = "returned imported source tp-001 at unchanged revision"
                elif operation == "story_atom_projects":
                    assert any(p.get("project_id") == "phase2-disposable" and p.get("revision") == before["revision"] for p in output.get("projects", []))
                    assertion = "listed disposable project at unchanged revision"
                elif operation == "story_atom_run":
                    assert output.get("status") == start_status
                    assert any(n.get("id") == start_id for n in output.get("runs", []))
                    assertion = "returned earlier ingest run and its persisted status"
                elif operation == "story_atom_find":
                    assert any(n.get("id") == "scene-001" and n.get("fields", {}).get("label") == "Station arrival Revised" for n in output.get("nodes", []))
                    assert output.get("revision") == before["revision"]
                    assertion = "returned the earlier changed scene and current revision"
                elif operation == "story_atom_window":
                    assert any(n.get("id") == "scene-001" for n in output.get("nodes", []))
                    assert output.get("revision") == before["revision"]
                    assertion = "returned the earlier imported scene and current revision"
                elif operation in {"get_project_state", "open_project", "open_workspace", "service_status", "get_connection_status", "verify_workspace", "list_projects"}:
                    assert output.get("projectId") == "phase2-disposable" or operation in {"service_status", "get_profile"}
                    assert output.get("local") is True or operation in {"get_profile", "service_status"}
                    assertion = "returned selected local project status without changing revision"
                elif operation == "get_profile":
                    assert any(item.get("id") == "profile-fixture" for item in output.get("items", []))
                    assertion = "returned earlier profile fixture without changing revision"
                elif operation in {"story_atom_skill", "get_skill", "get_agent_policy", "get_stage_doctrine", "list_workflow_instructions", "read_workflow_instruction"}:
                    assert output.get("content") or output.get("items")
                    assertion = f"returned nonempty local instruction content for {operation}"
                elif operation == "get_provider_tool_schema":
                    match = next(n for n in output.get("items", []) if n.get("id") == "provider-schema-fixture")
                    assert match["fields"].get("schema") == {"type": "object", "properties": {"fixture": {"type": "string"}}, "required": ["fixture"]}
                    assertion = "returned exact earlier provider schema record"
                elif operation in {"collect_provider_job", "cancel_provider_job"}:
                    expected_status = "collected" if operation == "collect_provider_job" else "cancelled"
                    persisted = next(n for n in after["nodes"] if n.get("id") == "provider-job-fixture")
                    assert persisted["fields"].get("status") == expected_status
                    assertion = f"persisted provider-job status {expected_status} and read it back"
                elif operation == "estimate_wave":
                    assert output.get("jobCount", 0) >= 1 and output.get("revision") == before["revision"]
                    assertion = "estimated from persisted local workflow jobs without changing revision"
                elif operation in {"read_provider_job", "recover_provider_job"}:
                    assert output.get("job", {}).get("id") == "provider-job-fixture"
                    if operation == "recover_provider_job": assert output.get("recovered") is True
                    assertion = f"read persisted provider-job fixture for {operation} without remote execution"
                elif operation == "get_execution_updates":
                    assert any(n.get("id") == next_job for n in output.get("items", []))
                    assertion = "returned earlier issued workflow job"
                elif operation == "list_provider_tools":
                    assert any(n.get("id") == "provider-tool-fixture" for n in output.get("items", []))
                    assertion = "returned earlier provider tool record"
                elif operation in {"get_approval_state", "get_frame_review_state", "get_media_delivery", "get_workflow_contract", "read_wave", "list_documents", "list_media", "list_media_providers", "list_node_media"}:
                    expected = {
                        "get_approval_state": "approval-fixture", "get_frame_review_state": "frame-review-fixture",
                        "get_media_delivery": "media-link-fixture", "get_workflow_contract": "workflow-state-fixture",
                        "read_wave": "workflow-state-fixture", "list_documents": "document-fixture",
                        "list_media": "media-link-fixture", "list_media_providers": "media-provider-fixture",
                        "list_node_media": "media-link-fixture",
                    }[operation]
                    assert any(item.get("id") == expected for item in output.get("items", [])), f"{operation} omitted seeded record {expected}"
                    assertion = f"returned earlier {expected} record without changing revision"
                elif operation == "rebase_choices":
                    assert any(item["nodeId"] == "scene-001" for item in output["choices"])
                    assert output["sourceRevision"] == before["revision"]
                    assertion = "returned existing graph nodes as rebase choices at the current revision"
                else:
                    raise AssertionError(f"no prior-state semantic assertion is defined for read operation {operation}")
            elif operation == "graph_import":
                assert output.get("revision") == before["revision"] + 1
                assert {n["id"] for n in after["nodes"]} >= {"tp-001", "scene-001", "provider-schema-fixture", "provider-tool-fixture"}
                assertion = "imported all seeded node IDs atomically at next revision"
            elif operation == "graph_export":
                assert output == after and output.get("revision") == before["revision"]
                assertion = "export matched canonical persisted graph without revision change"
            elif operation == "story_atom_next":
                assert output.get("status") == "pending" and output.get("job", "").startswith("job-")
                assert any(n.get("id") == output["job"] and n.get("type") == "workflow_job" for n in after["nodes"])
                latest_job = output["job"]
                next_job = latest_job
                assertion = "issued and persisted a pending workflow job"
            elif operation == "story_atom_start":
                node = next(n for n in after["nodes"] if n.get("fields", {}).get("operation") == operation)
                start_id, start_status = node["id"], node["fields"].get("status")
                assert output.get("nodeId") == start_id and start_status == "local_ingest_pending"
                assertion = "persisted ingest status later checked by story_atom_run"
            elif operation == "story_atom_skill":
                assert bool(output.get("content")) and "Story Atom" in output.get("content", "")
                assertion = "returned nonempty local Story Atom skill markdown"
            elif operation == "story_atom_change":
                assert output.get("node", {}).get("fields", {}).get("label") == "Station arrival Revised"
                assert after["revision"] == before["revision"] + 1
                assertion = "changed imported scene label and advanced exactly one revision"
            elif operation == "story_atom_flags":
                assert output.get("status") == "semantic" and output.get("nodeId", "").startswith("flag-")
                assert any(n["id"] == output["nodeId"] and n["fields"].get("operation") == operation for n in after["nodes"])
                assertion = "persisted the returned flag operation record"
            elif operation == "rebase_choices":
                assert any(choice.get("nodeId") == "scene-001" for choice in output.get("choices", []))
                assert output.get("sourceRevision") == before["revision"]
                assertion = "returned earlier scene as a rebase choice at current source revision"
            elif operation == "story_atom_add_source":
                node = next(n for n in after["nodes"] if n.get("type") == "source" and n.get("fields", {}).get("operation") == operation)
                assert node["fields"].get("text") == arguments.get("text") and output.get("nodeId") == node["id"]
                assertion = "persisted and returned the requested source text"
            elif operation in {"story_atom_approve", "story_atom_approval"}:
                node = next(n for n in after["nodes"] if n.get("type") == "approval_state" and n.get("fields", {}).get("operation") == operation)
                assert output.get("nodeId") == node["id"] and node["fields"].get("status") in {"pending", "approved"}
                assertion = "returned the persisted approval state created in this run"
            elif operation == "story_atom_frame_review":
                node = next(n for n in after["nodes"] if n.get("type") == "frame_review" and n.get("fields", {}).get("operation") == operation)
                assert output.get("nodeId") == node["id"]
                assertion = "returned the persisted frame review created in this run"
            elif operation == "story_atom_submit":
                node = next(n for n in after["nodes"] if n.get("id") == latest_job)
                assert node["fields"].get("status") == "submitted" and node["fields"].get("submittedForms") == arguments["forms"]
                assert any(n["type"] == "characters" and n["fields"].get("name") == "Courier" for n in after["nodes"])
                assert after["revision"] == before["revision"] + 1
                assert output.get("revision") == after["revision"]
                assertion = "atomically persisted a nonempty character form and job completion in one revision"
            elif operation in {"collect_provider_job", "cancel_provider_job"}:
                expected_status = "collected" if operation == "collect_provider_job" else "cancelled"
                persisted = next(n for n in after["nodes"] if n.get("id") == "provider-job-fixture")
                assert persisted["fields"].get("status") == expected_status
                assertion = f"persisted provider-job status {expected_status} and read it back"
            elif operation == "unlink_node_media":
                node = next((n for n in after["nodes"] if n.get("id") == arguments["link_id"]), None)
                assert node is not None and node["fields"].get("unlinked") is True
                assert node["fields"].get("relativePath") == "fixture.bin"
                assert output.get("revision") == after["revision"] == before["revision"] + 1
                replay = service.call(operation, arguments)
                assert replay.get("replayed") is True and replay.get("revision") == after["revision"]
                assertion = "retired existing media-link record in place, retained its path/history, and replayed idempotently"
            elif operation == "story_atom_find":
                assert any(n.get("id") == "scene-001" for n in output.get("nodes", []))
                assert output.get("revision") == before["revision"]
                assertion = "query returned imported scene at unchanged revision"
            elif operation == "story_atom_window":
                assert any(n.get("id") == "scene-001" for n in output.get("nodes", []))
                assert output.get("revision") == before["revision"]
                assertion = "window returned imported scene at unchanged revision"
            else:
                node_id = output.get("nodeId")
                node = next((n for n in after["nodes"] if n.get("id") == node_id), None)
                assert node is not None, f"{operation} did not return a persisted node"
                assert node.get("fields", {}).get("operation") == operation
                assert output.get("revision") == after["revision"] == before["revision"] + 1
                assertion = f"returned {node['type']} node {node_id} with operation-specific persisted fields"
            record = {"operation": operation, "input": arguments, "output": output, "status": "PASS", "assertion": assertion}
        except Exception as exc:
            unavailable = str(exc).startswith("local_unavailable:")
            passed = unavailable and operation in service.UNAVAILABLE
            record = {"operation": operation, "input": arguments, "output": {"error": str(exc), "status": "local_unavailable" if unavailable else "error"}, "status": "PASS" if passed else "FAIL", "assertion": "confirmed explicit fail-closed local limitation" if passed else f"semantic assertion failed: {exc}"}
        results.append(record)
        return record

    service.store.grant_lease("lease-evidence", "run-evidence", 0)
    import_result = call("graph_import", {
        "contractVersion": "local-mcp/v1", "projectId": "phase2-disposable",
        "expectedRevision": 0, "sourceRevision": 0, "idempotencyKey": "phase2-import-0001",
        "writer": {"kind": "coordinator", "runId": "run-evidence", "attemptId": "coord-evidence", "leaseId": "lease-evidence"},
        "nodes": [
            {"id": "tp-001", "type": "time_point", "fields": {"text": "A courier arrives at the station."}},
            {"id": "scene-001", "type": "scene", "fields": {"label": "Station arrival"}},
            {"id": "provider-schema-fixture", "type": "provider_tool_schema", "fields": {"schema": {"type": "object", "properties": {"fixture": {"type": "string"}}, "required": ["fixture"]}}},
            {"id": "provider-tool-fixture", "type": "provider_tool", "fields": {"name": "fixture_tool"}},
            {"id": "document-fixture", "type": "document", "fields": {"name": "fixture source"}},
            {"id": "profile-fixture", "type": "profile", "fields": {"name": "fixture profile"}},
            {"id": "media-provider-fixture", "type": "media_provider", "fields": {"name": "fixture provider"}},
            {"id": "approval-fixture", "type": "approval_state", "fields": {"operation": "fixture", "status": "approved"}},
            {"id": "frame-review-fixture", "type": "frame_review", "fields": {"operation": "fixture", "status": "kept"}},
            {"id": "media-link-fixture", "type": "media_link", "fields": {"operation": "fixture", "nodeId": "scene-001", "relativePath": "fixture.bin"}},
            {"id": "workflow-state-fixture", "type": "workflow_state", "fields": {"stage": "extract", "status": "fixture"}},
            {"id": "provider-job-fixture", "type": "provider_job", "fields": {"status": "pending"}},
            {"id": "workflow-job-fixture", "type": "workflow_job", "fields": {"status": "completed", "stage": "extract", "forms": ["characters"]}},
        ],
        "edges": [{"from": "tp-001", "to": "scene-001", "relation": "supports"}],
    })
    start_id = None
    start_status = None
    next_job = None
    inventory_path = BASE.parents[1] / "r0/PARITY_DIFF.json"
    inv = json.loads(inventory_path.read_text(encoding="utf-8"))["sources"]
    pinned = (inv["storyatom-cloud-mcp"]["registeredTools"] + inv["storyatom-sdk"]["staticAliases"] +
              inv["storyatom-sdk"]["dynamicNativeMediaNames"] + inv["morpheus-cloud-mcp"]["registeredTools"])
    pinned = list(dict.fromkeys(pinned))
    # Satisfy real state dependencies while still calling each pinned name once.
    pinned.sort(key=lambda name: (0 if name == "story_atom_start" else 1 if name == "story_atom_next" else 2 if name == "story_atom_submit" else 3, name))
    for name in pinned:
        args = {"action": "open", "query": "station", "node": "scene-001", "node_id": "scene-001",
                "from": "scene-001", "to": "tp-001", "time_points": ["tp-001"],
                "text": f"Source text for {name}", "sourceRevision": 1, "path": "fixture.bin",
                "name": "SKILL.md", "expectedRevision": service.store.read()["revision"]}
        if name == "story_atom_projects": args["action"] = "list"
        if name == "story_atom_change": args.update({"node": "scene-001", "fields": {"label": "Station arrival Revised"}})
        if name == "story_atom_node": args["node"] = "scene-001"
        if name == "story_atom_source": args["time_points"] = ["tp-001"]
        if name == "story_atom_next": args.pop("expectedRevision", None)
        if name == "story_atom_start": args = {"text": "Ingest fixture text", "expectedRevision": service.store.read()["revision"]}
        if name == "story_atom_run": args = {"run": start_id or "run-fixture"}
        if name in {"read_provider_job", "recover_provider_job", "collect_provider_job", "cancel_provider_job"}:
            args.update({"job": "provider-job-fixture", "expectedRevision": service.store.read()["revision"]})
        if name in {"story_atom_approval", "story_atom_approve"}: args["action"] = "confirm"
        if name in {"link_node_media", "select_media", "unlink_node_media"}: args["path"] = "fixture.bin"
        if name == "unlink_node_media":
            prior_link = next((n for n in reversed(service.store.read()["nodes"]) if n.get("type") == "media_link" and n.get("fields", {}).get("relativePath") and not n.get("fields", {}).get("unlinked")), None)
            if prior_link is None:
                raise AssertionError("unlink_node_media requires a previously persisted link fixture")
            args = {"link_id": prior_link["id"], "idempotency_key": "dispatch-unlink-0001", "expectedRevision": service.store.read()["revision"]}
        if name in {"story_atom_rebase", "rebase_choices"}: args["sourceRevision"] = service.store.read()["revision"]
        if name == "get_skill": args = {"skill": "story_atom_cloud/skill/SKILL.md"}
        if name == "story_atom_find": args["query"] = "Station arrival"
        if name == "story_atom_window": args.update({"from": "scene-001", "to": "scene-001"})
        if name == "get_agent_policy": args["name"] = "AGENTS.md"
        if name == "get_stage_doctrine": args["stage"] = "extract"
        if name == "list_workflow_instructions": args.pop("name", None); args["prefix"] = "story_atom_cloud"
        if name == "read_workflow_instruction": args["path"] = "story_atom_cloud/skill/SKILL.md"
        if name not in {"story_atom_change", "story_atom_node", "story_atom_source", "story_atom_frame_review", "link_node_media", "select_media", "unlink_node_media"}:
            args.pop("node", None)
            args.pop("node_id", None)
        # Use the documented per-operation local contract; unknown arguments
        # are rejected by the dispatcher, independently tested in pytest.
        allowed = service._schema_for(name)["properties"]
        args = {key: value for key, value in args.items() if key in allowed}
        outcome = call(name, args)
        outcome["disposition"] = (outcome.get("output") or {}).get("status", "local_read")
    call("graph_export", {})

    reopened = LocalStoryAtom(PROJECT)
    readback = reopened.call("graph_export", {})
    results.append({"operation": "graph_export_reopen_readback", "input": {"projectDirectory": str(PROJECT)}, "output": readback, "status": "PASS" if readback["revision"] >= 1 and len(readback["nodes"]) >= 2 else "FAIL"})
    EVIDENCE.write_text(json.dumps({"projectDirectory": str(PROJECT), "results": results}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if any(item["status"] != "PASS" for item in results):
        raise SystemExit(1)
    print(json.dumps({"evidence": str(EVIDENCE), "projectDirectory": str(PROJECT), "calls": len(results), "passed": sum(r["status"] == "PASS" for r in results)}))


if __name__ == "__main__":
    main()
