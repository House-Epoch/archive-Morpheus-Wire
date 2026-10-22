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
    (PROJECT / "fixture.png").write_bytes(b"local phase2 media fixture")
    service = LocalStoryAtom(PROJECT)
    results = []
    latest_job = None

    def call(operation: str, arguments: dict) -> dict:
        nonlocal latest_job
        if operation == "story_atom_submit":
            job_result = service.call("story_atom_next", {"expectedRevision": service.store.read()["revision"]})
            latest_job = job_result.get("job")
            arguments = {**arguments, "job": latest_job, "forms": {"response": [{"value": "local-dispatch-valid-form"}], "requiredFields": ["response"]}, "expectedRevision": service.store.read()["revision"]}
        before = service.store.read()
        try:
            output = service.call(operation, arguments)
            after = service.store.read()
            ok = False
            if operation in service.UNAVAILABLE:
                ok = False
            elif operation in service.READ_ONLY:
                ok = before["revision"] == after["revision"]
                if operation == "get_execution_updates": ok = ok and output.get("revision") == before["revision"]
                if operation == "list_provider_tools": ok = ok and isinstance(output.get("items"), list)
            elif operation == "graph_import":
                ok = output.get("revision", 0) > before["revision"]
            elif operation == "story_atom_next":
                ok = output.get("status") == "pending" and output.get("job", "").startswith("job-") and isinstance(output.get("revision"), int)
                if output.get("job"): latest_job = output["job"]
            elif operation == "story_atom_skill":
                ok = isinstance(output, dict) and bool(output.get("content")) and "Story Atom" in output.get("content", "")
            elif operation == "story_atom_change":
                ok = output.get("node", {}).get("fields", {}).get("label") == "Station arrival" and after["revision"] > before["revision"]
            elif operation == "story_atom_flags":
                ok = output.get("status") == "semantic" and output.get("nodeId", "").startswith("flag-") and isinstance(output.get("revision"), int)
            elif operation == "rebase_choices":
                ok = isinstance(output.get("choices"), list) and output.get("sourceRevision") == before["revision"]
            elif operation == "story_atom_add_source":
                ok = any(n.get("type") == "source" and n.get("fields", {}).get("text") == arguments.get("text") for n in after["nodes"])
            elif operation in {"story_atom_approve", "story_atom_approval"}:
                ok = any(n.get("type") == "approval_state" and n.get("fields", {}).get("operation") == operation for n in after["nodes"])
            elif operation == "story_atom_frame_review":
                ok = any(n.get("type") == "frame_review" and n.get("fields", {}).get("operation") == operation for n in after["nodes"])
            elif operation == "story_atom_submit":
                ok = output.get("status") == "semantic" and after["revision"] > before["revision"]
            elif operation in {"graph_export", "story_atom_find", "story_atom_node", "story_atom_window", "story_atom_source"}:
                ok = after["revision"] == before["revision"] and isinstance(output, dict)
            else:
                ok = after["revision"] > before["revision"] and any(n.get("fields", {}).get("operation") == operation for n in after["nodes"])
            record = {"operation": operation, "input": arguments, "output": output, "status": "PASS" if ok else "FAIL", "assertion": "operation-specific state/revision assertion"}
        except Exception as exc:
            unavailable = str(exc).startswith("local_unavailable:")
            record = {"operation": operation, "input": arguments, "output": {"error": str(exc), "status": "local_unavailable" if unavailable else "error"}, "status": "PASS" if unavailable and operation in service.UNAVAILABLE else "FAIL", "assertion": "explicit fail-closed contract" if unavailable else "expected behavior returned error"}
        results.append(record)
        return record

    service.store.grant_lease("lease-evidence", "run-evidence", 0)
    call("graph_import", {
        "contractVersion": "local-mcp/v1", "projectId": "phase2-disposable",
        "expectedRevision": 0, "sourceRevision": 0, "idempotencyKey": "phase2-import-0001",
        "writer": {"kind": "coordinator", "runId": "run-evidence", "attemptId": "coord-evidence", "leaseId": "lease-evidence"},
        "nodes": [
            {"id": "tp-001", "type": "source", "fields": {"text": "A courier arrives at the station."}},
            {"id": "scene-001", "type": "scene", "fields": {"label": "Station arrival"}},
        ],
        "edges": [{"from": "tp-001", "to": "scene-001", "relation": "supports"}],
    })
    inventory_path = BASE.parents[1] / "r0/PARITY_DIFF.json"
    inv = json.loads(inventory_path.read_text(encoding="utf-8"))["sources"]
    pinned = (inv["storyatom-cloud-mcp"]["registeredTools"] + inv["storyatom-sdk"]["staticAliases"] +
              inv["storyatom-sdk"]["dynamicNativeMediaNames"] + inv["morpheus-cloud-mcp"]["registeredTools"])
    pinned = list(dict.fromkeys(pinned))
    for name in pinned:
        args = {"action": "open", "query": "station", "node": "scene-001", "node_id": "scene-001",
                "from": "scene-001", "to": "tp-001", "time_points": ["tp-001"],
                "text": f"Source text for {name}", "sourceRevision": 1, "path": "fixture.png",
                "name": "SKILL.md", "expectedRevision": service.store.read()["revision"]}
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
