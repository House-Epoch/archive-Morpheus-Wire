"""Local, file-first subset of the frozen Story Atom MCP graph surface.

Provider jobs and cloud-only workflows are deliberately not simulated here.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from contracts.local_mcp_runtime import ContractError, ProjectStore, confined


class LocalStoryAtom:
    """MCP-style dispatcher for project navigation and canonical graph reads/imports."""

    OPERATIONS = {
        "story_atom_projects": "List local projects or read the selected project graph.",
        "story_atom_find": "Search canonical graph nodes by id, label, type, or fields.",
        "story_atom_node": "Read one canonical graph node and its incident edges.",
        "story_atom_window": "Read graph nodes associated with an inclusive ID range.",
        "story_atom_source": "Read graph source records by ID.",
        "graph_import": "Atomically import a revision-bound graph through the R0 contract.",
        "graph_export": "Export the canonical project graph document.",
    }
    # Frozen names are loaded from the R0 source inventory. Operations which
       # require a remote provider are handled explicitly below, never dispatched.
    PINNED = set()
    READ_ONLY = {"get_execution_updates", "list_provider_tools", "get_provider_tool_schema", "get_connection_status", "get_profile", "get_project_state", "service_status", "verify_workspace", "open_project", "list_projects", "open_workspace", "get_skill", "get_stage_doctrine", "get_agent_policy", "list_workflow_instructions", "read_workflow_instruction", "get_approval_state", "get_frame_review_state", "get_workflow_contract", "read_wave", "list_documents", "list_media", "list_media_providers", "list_node_media", "get_media_delivery", "story_atom_run", "story_atom_find", "story_atom_node", "story_atom_window", "story_atom_source", "story_atom_projects"}
    UNAVAILABLE = {"execute_provider_job", "prepare_provider_job", "read_provider_job", "collect_provider_job", "cancel_provider_job", "recover_provider_job", "estimate_wave", "reserve_media_upload", "finalize_media_upload", "import_style_reference", "prepare_style_transfer"}

    def __init__(self, project_root: Path):
        self.root = project_root.resolve(strict=True)
        self.store = ProjectStore(self.root)

    def list_tools(self) -> list[dict[str, Any]]:
        snapshot = self._schema_snapshot()
        # Names whose schema could not be established statically are recorded in
        # the snapshot's unresolved list and are not advertised as callable tools.
        return [{"name": name, "description": self.OPERATIONS.get(name, f"Pinned local Story Atom operation: {name}."), "inputSchema": entry["inputSchema"]}
                for name, entry in sorted(snapshot.get("tools", {}).items())]

    @staticmethod
    def _schema_snapshot() -> dict[str, Any]:
        snapshot = Path(__file__).parent / "local-mcp" / "v1" / "story_atom_tool_schemas.json"
        if not snapshot.exists():
            raise ContractError("pinned Story Atom input schema snapshot is unavailable")
        return json.loads(snapshot.read_text(encoding="utf-8"))

    @staticmethod
    def _schema_for(name: str) -> dict[str, Any]:
        data = LocalStoryAtom._schema_snapshot()
        try:
            return data["tools"][name]["inputSchema"]
        except KeyError as exc:
            raise ContractError(f"pinned input schema missing for {name}") from exc

    def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name not in self.OPERATIONS and name not in self._pinned_names():
            raise ContractError(f"operation is not implemented locally: {name}")
        if not isinstance(arguments, dict):
            raise ContractError("arguments must be an object")
        doc = self.store.read()
        if name == "story_atom_projects":
            action = arguments.get("action", "open")
            if action == "list":
                return {"projects": [{"project_id": doc["projectId"], "revision": doc["revision"]}] if doc["projectId"] else []}
            if action == "open":
                return {"projectId": doc["projectId"], "revision": doc["revision"], "nodeCount": len(doc["nodes"]), "edgeCount": len(doc["edges"])}
            raise ContractError("only local list/open project actions are supported")
        if name == "graph_import":
            return self.store.import_graph(arguments)
        if name == "graph_export":
            return doc
        if name == "story_atom_source":
            ids = arguments.get("time_points", [])
            if not isinstance(ids, list) or any(not isinstance(item, str) for item in ids):
                raise ContractError("time_points must be an array of strings")
            by_id = {node["id"]: node for node in doc["nodes"]}
            missing = [item for item in ids if item not in by_id]
            if missing:
                raise ContractError("unknown source IDs: " + ", ".join(missing))
            return {"sources": [by_id[item] for item in ids]}
        if name == "story_atom_window":
            start, end = arguments.get("from"), arguments.get("to")
            if not isinstance(start, str) or not isinstance(end, str):
                raise ContractError("from and to are required strings")
            lo, hi = sorted((start, end))
            nodes = [n for n in doc["nodes"] if lo <= n["id"] <= hi]
            return {"nodes": nodes, "edges": [e for e in doc["edges"] if e["from"] in {n["id"] for n in nodes} or e["to"] in {n["id"] for n in nodes}], "revision": doc["revision"]}
        if name == "story_atom_node":
            node_id = arguments.get("node")
            found = next((n for n in doc["nodes"] if n["id"] == node_id), None)
            if found is None:
                raise ContractError("node not found")
            return {"node": found, "edges": [e for e in doc["edges"] if e["from"] == node_id or e["to"] == node_id]}
        if name in self._pinned_names() and name not in self.OPERATIONS:
            return self._dispatch_pinned(name, arguments, doc)
        query = arguments.get("query", "")
        if not isinstance(query, str):
            raise ContractError("query must be a string")
        needle = query.casefold()
        kind = arguments.get("kind")
        matches = [n for n in doc["nodes"] if (not kind or n.get("type") == kind) and (not needle or needle in json.dumps(n, ensure_ascii=False).casefold())]
        return {"nodes": matches, "revision": doc["revision"]}

    @classmethod
    def _pinned_names(cls) -> set[str]:
        if cls.PINNED:
            return cls.PINNED
        inventory = Path(__file__).parents[1] / "docs/local-rebuild/r0/PARITY_DIFF.json"
        data = json.loads(inventory.read_text(encoding="utf-8"))
        src = data["sources"]
        names = set(src["storyatom-cloud-mcp"]["registeredTools"])
        names.update(src["storyatom-sdk"]["staticAliases"])
        names.update(src["storyatom-sdk"]["dynamicNativeMediaNames"])
        names.update(src["morpheus-cloud-mcp"]["registeredTools"])
        cls.PINNED = names
        return names

    def _dispatch_pinned(self, name: str, arguments: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        """Execute project-local graph semantics; remote provider operations fail closed."""
        if name in self.UNAVAILABLE:
            raise ContractError("local_unavailable: operation requires a paid or remote provider")
        nodes = doc["nodes"]
        target_id = arguments.get("node") or arguments.get("node_id") or arguments.get("target")
        target = next((n for n in nodes if n["id"] == target_id), None)
        if name in {"list_projects", "open_project", "verify_workspace", "get_project_state", "get_connection_status", "service_status"}:
            return {"projectId": doc["projectId"], "revision": doc["revision"], "nodeCount": len(nodes), "edgeCount": len(doc["edges"]), "local": True}
        if name in {"story_atom_skill", "get_skill", "list_workflow_instructions", "read_workflow_instruction", "get_stage_doctrine", "get_agent_policy"}:
            skills_root = Path(__file__).parents[1] / "skills"
            roots = [skills_root / "story_atom_cloud", skills_root / "storyatom_cloud", skills_root / "morpheus_cloud", skills_root]
            files = [p for root in roots if root.exists() for p in root.rglob("*.md")]
            requested = str(arguments.get("name") or arguments.get("skill") or arguments.get("path") or "").casefold()
            candidates = [p for p in files if requested and (p.stem.casefold() == requested or p.name.casefold() == requested or requested in p.as_posix().casefold())]
            if name == "get_stage_doctrine":
                stage = str(arguments.get("stage") or requested).casefold()
                candidates = [p for p in files if stage and stage in p.as_posix().casefold()]
            if name == "list_workflow_instructions":
                prefix = str(arguments.get("prefix") or requested).casefold()
                candidates = [p for p in files if not prefix or prefix in p.as_posix().casefold()]
            if not requested and name in {"story_atom_skill", "get_skill"}:
                candidates = [p for p in files if p.name.casefold() == "skill.md" and "story_atom_cloud/skill/" in p.as_posix().replace("\\", "/")][:1]
            if not candidates:
                raise ContractError(f"unknown {name} name: {requested}")
            return {"name": candidates[0].stem, "path": candidates[0].relative_to(Path(__file__).parents[1]).as_posix(), "content": candidates[0].read_text(encoding="utf-8"), "local": True}
        if name in {"get_execution_updates", "list_provider_tools", "get_provider_tool_schema"}:
            # Discovery reads return graph-backed records, without synthesizing
            # provider catalog entries or changing the graph revision.
            types = {"get_execution_updates": {"execution_update", "workflow_job", "media_job"},
                     "list_provider_tools": {"provider_tool"},
                     "get_provider_tool_schema": {"provider_tool_schema"}}
            found = [n for n in nodes if n.get("type") in types[name]]
            return {"items": found, "revision": doc["revision"], "local": True}
        if name in {"get_approval_state", "get_frame_review_state", "get_workflow_contract", "read_wave", "get_profile", "list_documents", "list_media", "list_media_providers", "list_node_media", "get_media_delivery"}:
            types = {"get_approval_state": {"approval_state"}, "get_frame_review_state": {"frame_review"}, "get_workflow_contract": {"workflow_stage"}, "read_wave": {"workflow_stage"}, "get_profile": {"profile"}, "list_documents": {"document"}, "list_media": {"media_link"}, "list_node_media": {"media_link"}, "get_media_delivery": {"media_link"}, "list_media_providers": {"media_provider"}}
            found = [n for n in nodes if n.get("type") in types[name] and (not target_id or n["id"] == target_id or n.get("fields", {}).get("nodeId") == target_id or n.get("fields", {}).get("sceneId") == target_id)]
            if name == "list_node_media" and target_id:
                found = [n for n in nodes if n.get("type") == "media_link" and (n.get("fields", {}).get("node") == target_id or n.get("fields", {}).get("nodeId") == target_id or n.get("fields", {}).get("sceneId") == target_id)]
            if name in {"get_workflow_contract", "read_wave"}:
                found = [n for n in nodes if n.get("type") in {"workflow_state", "workflow_stage", "workflow_job"}]
            return {"items": found, "state": found[-1]["fields"] if found else None, "revision": doc["revision"], "local": True}
        if name == "open_workspace":
            return {"projectId": doc["projectId"], "revision": doc["revision"], "local": True}
        if name == "rebase_choices":
            return {"sourceRevision": doc["revision"], "choices": [{"nodeId": n["id"], "fields": n.get("fields", {})} for n in nodes], "local": True}

        # Source and board operations create deterministic, queryable graph records.
        kind = ""
        fields: dict[str, Any] = {k: v for k, v in arguments.items() if k not in {"expectedRevision", "sourceRevision", "leaseId"}}
        if name in {"story_atom_add_source"}:
            kind = "source"
            text_value = arguments.get("text") or arguments.get("source") or arguments.get("source_text")
            if not text_value:
                raise ContractError("source text is required")
            fields.update({"text": text_value, "name": arguments.get("name", "Source")})
            source_id = str(arguments.get("id") or f"source-{uuid4().hex}")
            words = str(text_value).split()
            slices = [" ".join(words[i:i + 25]) for i in range(0, len(words), 25)] or [""]
            source_node = {"id": source_id, "type": "source", "fields": {**fields, "operation": name}}
            time_nodes = [{"id": f"{source_id}-tp-{i + 1:04d}", "type": "time_point", "fields": {"text": part, "ordinal": i + 1, "sourceId": source_id}} for i, part in enumerate(slices)]
            edges = [{"from": source_id, "to": item["id"], "relation": "contains"} for item in time_nodes]
            return self._commit_mutation(name, arguments, doc, [source_node, *time_nodes], edges)
        elif name == "story_atom_approval":
            action = arguments.get("action", "present")
            if action == "status":
                approvals = [n for n in nodes if n.get("type") == "approval_state"]
                return {"items": approvals, "state": approvals[-1].get("fields") if approvals else None, "revision": doc["revision"]}
            kind, fields = "approval_state", {**fields, "approved": action == "confirm", "status": "approved" if action == "confirm" else "pending"}
        elif name == "story_atom_approve":
            kind, fields = "approval_state", {**fields, "approved": True, "status": "approved"}
        elif name == "story_atom_change":
            if target is None: raise ContractError("change requires an existing node")
            self._check_revision(arguments, doc)
            edits = arguments.get("fields") or arguments.get("changes") or {}
            if not isinstance(edits, dict): raise ContractError("change fields must be an object")
            fields = {**target.get("fields", {}), **edits}
            return self._replace_node(name, arguments, doc, target, fields)
        elif name == "story_atom_flags":
            flags = [n for n in nodes if n.get("type") == "flag"]
            if arguments.get("action", "list") == "list":
                return {"items": flags, "revision": doc["revision"]}
            kind = "flag"
        elif name in {"raise_flag", "frame_flag"}:
            kind = "flag"
        elif name == "story_atom_frame_review": kind = "frame_review"
        elif name == "story_atom_next":
            existing = next((n for n in reversed(nodes) if n.get("type") == "workflow_job" and n.get("fields", {}).get("status") == "pending"), None)
            if existing:
                return {"job": existing["id"], "status": "pending", "stage": existing["fields"].get("stage"), "revision": doc["revision"]}
            stage = next((n.get("fields", {}).get("stage", "initial") for n in reversed(nodes) if n.get("type") == "workflow_state"), "initial")
            job_id = "job-" + uuid4().hex
            job_fields = {"stage": stage, "status": "pending", "requiredFields": ["response"], "createdBy": name}
            req = {"contractVersion": "local-mcp/v1", "projectId": doc["projectId"] or "local-project", "expectedRevision": doc["revision"], "sourceRevision": doc["revision"], "idempotencyKey": "next-" + uuid4().hex, "writer": {"kind": "coordinator", "runId": "local-next", "attemptId": job_id, "leaseId": ""}, "nodes": [{"id": job_id, "type": "workflow_job", "fields": job_fields}], "edges": []}
            lease = "local-next-" + uuid4().hex
            self.store.grant_lease(lease, "local-next", doc["revision"])
            req["writer"]["leaseId"] = lease
            written = self.store.import_graph(req)
            return {"job": job_id, "status": "pending", "stage": stage, "revision": written["revision"]}
        elif name == "story_atom_submit":
            job_id = arguments.get("job")
            job = next((n for n in nodes if n["id"] == job_id and n.get("type") == "workflow_job"), None)
            if not job: raise ContractError("unknown workflow job")
            forms = arguments.get("forms")
            if not isinstance(forms, dict): raise ContractError("forms must be an object")
            required = job.get("fields", {}).get("requiredFields", [])
            missing = [field for field in required if not forms.get(field)]
            if missing: raise ContractError("missing required form fields: " + ", ".join(missing))
            if "expectedRevision" not in arguments:
                raise ContractError("expectedRevision is required for submit")
            self._check_revision(arguments, doc)
            fields = {**job["fields"], "status": "submitted", "forms": forms}
            self._replace_node(name, arguments, doc, job, fields)
            stage = {"id": "workflow-state-" + uuid4().hex, "type": "workflow_state", "fields": {"stage": "submitted", "job": job_id, "forms": forms}}
            return self._append_node(name, {**arguments, "expectedRevision": doc["revision"] + 1}, self.store.read(), "workflow_state", stage["fields"])
        elif name == "story_atom_run":
            runs = [n for n in nodes if n.get("type") == "ingest_run"]
            return {"runs": runs, "status": runs[-1].get("fields", {}).get("status", "idle") if runs else "idle", "revision": doc["revision"]}
        elif name == "story_atom_start":
            fields.update({"stage": "started", "status": "local_ingest_pending", "source": arguments.get("text") or arguments.get("source_path")})
            kind = "ingest_run"
        elif name == "story_atom_press":
            fields.update({"ticket": arguments.get("ticket"), "payload": arguments.get("payload"), "status": "recorded_local_press"})
            kind = "widget_press"
        elif name in {"story_atom_rebase", "rebase_choices"}:
            source_revision = arguments.get("sourceRevision")
            if source_revision is None: raise ContractError("sourceRevision is required")
            if source_revision > doc["revision"]: raise ContractError("sourceRevision is ahead of local graph")
            kind, fields = "rebase", {**fields, "sourceRevision": source_revision, "targetRevision": doc["revision"], "choices": arguments.get("choices", [])}
        elif name in {"story_atom_workspace", "assemble_workspace"}:
            kind = "workspace"
        elif name in {"link_node_media", "select_media", "unlink_node_media"}:
            kind = "media_link"
            if name == "unlink_node_media": fields["linked"] = False
            elif name == "select_media": fields["selected"] = True
            else:
                rel = arguments.get("path") or arguments.get("relativePath")
                if not rel: raise ContractError("media path is required")
                media_path = confined(self.root, rel)
                if not media_path.is_file(): raise ContractError("media file does not exist")
                fields.update({"relativePath": media_path.relative_to(self.root).as_posix(), "linked": True, "node": target_id, "nodeId": target_id})
        elif name in {"set_clip_audio", "set_master_audio"}:
            kind = "audio"
        elif name in {"plan_boards", "compose_director_board", "compose_board_sheets"}:
            kind = "director_board"
            fields["boardHash"] = __import__("hashlib").sha256(json.dumps(arguments, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        elif name == "story_atom_find":
            query = str(arguments.get("query", "")).casefold()
            return {"nodes": [n for n in nodes if query in json.dumps(n, ensure_ascii=False).casefold()], "revision": doc["revision"]}
        elif name == "refresh_media_preview":
            kind = "media_preview"
        elif name == "request_wave_approval":
            kind, fields = "approval_request", {**fields, "status": "pending", "waveId": arguments.get("wave_id")}
        elif name == "run_link_media":
            kind = "media_link_run"
        elif name == "morpheus_set_master_audio":
            kind = "audio"
        else:
            raise ContractError(f"pinned operation has no explicit local handler: {name}")
        return self._append_node(name, arguments, doc, kind, fields, target_id)

    @staticmethod
    def _check_revision(arguments: dict[str, Any], doc: dict[str, Any]) -> None:
        if "expectedRevision" in arguments and arguments["expectedRevision"] != doc["revision"]:
            raise ContractError("stale graph revision")

    def _append_node(self, name: str, arguments: dict[str, Any], doc: dict[str, Any], kind: str, fields: dict[str, Any], target_id: str | None = None) -> dict[str, Any]:
        self._check_revision(arguments, doc)
        node_id = str(arguments.get("id") or arguments.get("nodeId") or f"{kind}-{uuid4().hex}")
        nodes = [{"id": node_id, "type": kind, "fields": {**fields, "operation": name}}]
        edges = [{"from": target_id, "to": node_id, "relation": "references"}] if target_id and any(n["id"] == target_id for n in doc["nodes"]) else []
        return self._commit_mutation(name, arguments, doc, nodes, edges)

    def _replace_node(self, name: str, arguments: dict[str, Any], doc: dict[str, Any], target: dict[str, Any], fields: dict[str, Any]) -> dict[str, Any]:
        updated = {"id": target["id"], "type": target["type"], "fields": {**fields, "version": int(target.get("fields", {}).get("version", 0)) + 1}}
        return self._commit_mutation(name, arguments, doc, [], [], replacement=updated)

    def _commit_mutation(self, name: str, arguments: dict[str, Any], doc: dict[str, Any], nodes: list[dict[str, Any]], edges: list[dict[str, Any]], replacement: dict[str, Any] | None = None) -> dict[str, Any]:
        self._check_revision(arguments, doc)
        lease_id, run_id = "phase2-" + uuid4().hex, "phase2-local"
        self.store.grant_lease(lease_id, run_id, doc["revision"])
        if replacement:
            nodes = [replacement]
        node_id = nodes[0]["id"] if nodes else None
        req = {"contractVersion": "local-mcp/v1", "projectId": doc["projectId"] or "local-project", "expectedRevision": doc["revision"], "sourceRevision": doc["revision"], "idempotencyKey": "dispatch-" + uuid4().hex, "writer": {"kind": "coordinator", "runId": run_id, "attemptId": node_id or name, "leaseId": lease_id}, "nodes": nodes, "edges": edges}
        if replacement:
            # Replacement retains identity: use an explicit atomic store operation
            # with the same revision, source, writer, lease, and idempotency gates.
            written = self.store.replace_node(req, replacement["id"], replacement)
            return {"operation": name, "status": "semantic", "revision": written["revision"], "node": replacement}
        written = self.store.import_graph(req)
        return {"operation": name, "status": "semantic", "revision": written["revision"], "nodeId": node_id, "graph": self.store.read()}


def serve_jsonl(project_root: Path) -> None:
    """Small stdio endpoint accepting one JSON-RPC-like request per input line."""
    import sys
    service = LocalStoryAtom(project_root)
    for line in sys.stdin:
        try:
            request = json.loads(line)
            if request.get("method") == "tools/list":
                result = {"tools": service.list_tools()}
            elif request.get("method") == "tools/call":
                params = request.get("params", {})
                result = service.call(params.get("name", ""), params.get("arguments", {}))
            else:
                raise ContractError("unknown method")
            response = {"id": request.get("id"), "result": result}
        except Exception as exc:
            response = {"id": request.get("id") if isinstance(request, dict) else None, "error": {"message": str(exc)}}
        sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
        sys.stdout.flush()
