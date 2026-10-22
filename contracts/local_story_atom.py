"""Local, file-first subset of the frozen Story Atom MCP graph surface.

Provider jobs and cloud-only workflows are deliberately not simulated here.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import uuid4
from jsonschema import Draft202012Validator

from contracts.local_mcp_runtime import ContractError, ProjectStore, confined
from contracts.local_story_forms import apply_forms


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
    READ_ONLY = {"get_execution_updates", "list_provider_tools", "get_provider_tool_schema", "get_connection_status", "get_profile", "get_project_state", "service_status", "verify_workspace", "open_project", "list_projects", "open_workspace", "get_skill", "get_stage_doctrine", "get_agent_policy", "list_workflow_instructions", "read_workflow_instruction", "get_approval_state", "get_frame_review_state", "get_workflow_contract", "read_wave", "list_documents", "list_media", "list_media_providers", "list_node_media", "get_media_delivery", "story_atom_run", "story_atom_find", "story_atom_node", "story_atom_window", "story_atom_source", "story_atom_projects", "estimate_wave", "read_provider_job", "recover_provider_job"}
    UNAVAILABLE = {"execute_provider_job", "prepare_provider_job"}
    READ_ONLY |= {"story_atom_skill", "rebase_choices"}
    # Stage form kinds mirror STAGE_FORMS in the frozen Story Atom pass module.
    STAGE_FORMS = json.loads((Path(__file__).parent / "local-mcp/v1/story_atom_tool_schemas.json").read_text(encoding="utf-8"))["stageForms"]

    def __init__(self, project_root: Path):
        self.root = project_root.resolve(strict=True)
        self.store = ProjectStore(self.root)

    def list_tools(self) -> list[dict[str, Any]]:
        snapshot = self._schema_snapshot()
        # Every pinned operation is advertised with its enforceable local schema.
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
        local = {"graph_import": {"type": "object", "properties": {k: {"type": t} for k, t in {"contractVersion":"string","projectId":"string","expectedRevision":"integer","sourceRevision":"integer","idempotencyKey":"string","writer":"object","nodes":"array","edges":"array"}.items()}, "required": ["contractVersion","projectId","expectedRevision","sourceRevision","idempotencyKey","writer","nodes","edges"], "additionalProperties": False},
                 "graph_export": {"type": "object", "properties": {}, "required": [], "additionalProperties": False}}
        if name in local:
            return local[name]
        data = LocalStoryAtom._schema_snapshot()
        try:
            return data["tools"][name]["inputSchema"]
        except KeyError as exc:
            raise ContractError(f"pinned input schema missing for {name}") from exc

    @classmethod
    def _validate_arguments(cls, name: str, arguments: dict[str, Any]) -> None:
        schema = cls._schema_for(name)
        props = schema.get("properties", {})
        missing = set(schema.get("required", [])) - arguments.keys()
        extra = arguments.keys() - props.keys()
        if missing:
            raise ContractError("missing required arguments: " + ", ".join(sorted(missing)))
        if extra and schema.get("additionalProperties") is False:
            raise ContractError("unknown arguments: " + ", ".join(sorted(extra)))
        for key, value in arguments.items():
            expected = props.get(key, {}).get("type")
            valid = {"string": lambda v: isinstance(v, str), "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
                     "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool), "boolean": lambda v: isinstance(v, bool),
                     "array": lambda v: isinstance(v, list), "object": lambda v: isinstance(v, dict)}.get(expected)
            if valid and not valid(value):
                raise ContractError(f"argument {key} must be {expected}")
        errors = list(Draft202012Validator(schema).iter_errors(arguments))
        if errors:
            raise ContractError("invalid arguments: " + errors[0].message)

    @classmethod
    def _is_revision_mutation(cls, name: str) -> bool:
        return name not in cls.READ_ONLY and name not in cls.UNAVAILABLE and name not in {"graph_import", "graph_export", "story_atom_next"}

    def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name not in self.OPERATIONS and name not in self._pinned_names():
            raise ContractError(f"operation is not implemented locally: {name}")
        if not isinstance(arguments, dict):
            raise ContractError("arguments must be an object")
        self._validate_arguments(name, arguments)
        doc = self.store.read()
        if self._is_revision_mutation(name) and "expectedRevision" not in arguments:
            raise ContractError("expectedRevision is required for mutation")
        if name == "unlink_node_media":
            link_id = arguments["link_id"]
            idem = arguments["idempotency_key"]
            prior = next((n for n in doc["nodes"] if n.get("type") == "media_link" and n.get("fields", {}).get("unlinkIdempotencyKey") == idem), None)
            if prior:
                if prior["id"] != link_id:
                    raise ContractError("idempotency key reused for a different media link")
                return {"operation": name, "status": "semantic", "revision": doc["revision"], "node": prior, "replayed": True}
            target_link = next((n for n in doc["nodes"] if n.get("type") == "media_link" and n["id"] == link_id), None)
            if target_link is None:
                raise ContractError("unknown media link_id")
            if target_link.get("fields", {}).get("unlinked"):
                raise ContractError("media link is already retired")
            new_fields = {**target_link.get("fields", {}), "unlinked": True, "unlinkIdempotencyKey": idem}
            return self._replace_node(name, arguments, doc, target_link, new_fields)
        if self._is_revision_mutation(name) and "expectedRevision" not in arguments:
            raise ContractError("expectedRevision is required for mutation")
        self._check_revision(arguments, doc)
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
            return {"sources": [by_id[item] for item in ids], "revision": doc["revision"]}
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
            return {"node": found, "edges": [e for e in doc["edges"] if e["from"] == node_id or e["to"] == node_id], "revision": doc["revision"]}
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
            raise ContractError("local_unavailable: provider execution is outside the local spend boundary")
        nodes = doc["nodes"]
        if name == "estimate_wave":
            wave = arguments.get("wave") or arguments.get("wave_id")
            jobs = [n for n in doc["nodes"] if n.get("type") in {"workflow_job", "media_job"}]
            return {"wave": wave, "jobCount": len(jobs), "nodeCount": len(nodes), "edgeCount": len(doc["edges"]), "revision": doc["revision"], "local": True}
        if name == "reserve_media_upload":
            media_id = str(arguments.get("id") or "media-reservation-" + uuid4().hex)
            result = self._append_node(name, {**arguments, "id": media_id}, doc, "media_upload_reservation", {"status": "reserved", "reservationId": media_id, **arguments})
            return {**result, "reservationId": media_id}
        if name == "finalize_media_upload":
            reservation = arguments.get("reservationId") or arguments.get("reservation_id")
            rel = arguments.get("path") or arguments.get("sourcePath") or arguments.get("source_path")
            if not rel: raise ContractError("media source path is required")
            source = confined(self.root, rel)
            if not source.is_file(): raise ContractError("media source file does not exist")
            media_dir = self.root / "media"
            media_dir.mkdir(exist_ok=True)
            target = confined(self.root, "media/" + source.name)
            import shutil
            shutil.copy2(source, target)
            return self._append_node(name, arguments, doc, "media", {"status": "finalized", "reservationId": reservation, "relativePath": target.relative_to(self.root).as_posix(), "size": target.stat().st_size})
        if name == "import_style_reference":
            return self._append_node(name, arguments, doc, "style_reference", {**arguments, "status": "stored"})
        if name == "prepare_style_transfer":
            return self._append_node(name, arguments, doc, "style_transfer", {**arguments, "status": "prepared_local"})
        if name in {"read_provider_job", "recover_provider_job", "collect_provider_job", "cancel_provider_job"}:
            job_id = arguments.get("job") or arguments.get("jobId") or arguments.get("job_id")
            job = next((n for n in nodes if n.get("type") == "provider_job" and n["id"] == job_id), None)
            if name == "read_provider_job": return {"job": job, "revision": doc["revision"], "local": True}
            if name == "recover_provider_job": return {"job": job, "recovered": bool(job), "revision": doc["revision"], "local": True}
            if not job: raise ContractError("local provider job record not found")
            state = "collected" if name == "collect_provider_job" else "cancelled"
            return self._replace_node(name, arguments, doc, job, {**job.get("fields", {}), "status": state})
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
                return self._job_response(existing, doc["revision"])
            stage = next((n.get("fields", {}).get("stage", "extract") for n in reversed(nodes) if n.get("type") == "workflow_state"), "extract")
            job_id = "job-" + uuid4().hex
            if stage == "submitted":
                raise ContractError("local_unavailable: automatic stage progression belongs to Phase 3")
            stage_forms = self.STAGE_FORMS.get(stage)
            if stage_forms is None:
                raise ContractError("unknown workflow stage")
            job_fields = {"stage": stage, "status": "pending", "forms": stage_forms, "createdBy": name, "leaseId": "job-lease-" + uuid4().hex}
            req = {"contractVersion": "local-mcp/v1", "projectId": doc["projectId"] or "local-project", "expectedRevision": doc["revision"], "sourceRevision": doc["revision"], "idempotencyKey": "next-" + uuid4().hex, "writer": {"kind": "coordinator", "runId": "local-next", "attemptId": job_id, "leaseId": ""}, "nodes": [{"id": job_id, "type": "workflow_job", "fields": job_fields}], "edges": []}
            lease = "local-next-" + uuid4().hex
            self.store.grant_lease(lease, "local-next", doc["revision"])
            req["writer"]["leaseId"] = lease
            try:
                written = self.store.import_graph(req)
            except Exception:
                from contextlib import suppress
                with suppress(ContractError):
                    self.store.release_lease(lease)
                raise
            return self._job_response({"id": job_id, "fields": job_fields}, written["revision"])
        elif name == "story_atom_submit":
            job_id = arguments.get("job")
            job = next((n for n in nodes if n["id"] == job_id and n.get("type") == "workflow_job"), None)
            if not job: raise ContractError("unknown workflow job")
            if job["fields"].get("status") != "pending":
                raise ContractError("workflow job is not pending")
            if not arguments.get("leaseId") or arguments["leaseId"] != job["fields"].get("leaseId"):
                raise ContractError("missing or invalid workflow job lease")
            forms = arguments.get("forms")
            if not isinstance(forms, dict): raise ContractError("forms must be an object")
            stage = job.get("fields", {}).get("stage")
            allowed_forms = set(job.get("fields", {}).get("forms", self.STAGE_FORMS.get(stage, [])))
            unknown_forms = set(forms) - allowed_forms
            if unknown_forms: raise ContractError("forms are not allowed for stage: " + ", ".join(sorted(unknown_forms)))
            if not forms or any(not isinstance(value, list) for value in forms.values()):
                raise ContractError("forms must contain stage form arrays")
            if "expectedRevision" not in arguments:
                raise ContractError("expectedRevision is required for submit")
            self._check_revision(arguments, doc)
            written_nodes, replacements, edges = apply_forms(doc, forms, self._schema_snapshot()["formDefinitions"])
            completed = {**job, "fields": {**job["fields"], "status": "submitted", "submittedForms": forms}}
            state = {"id": "workflow-state-" + uuid4().hex, "type": "workflow_state", "fields": {"stage": "submitted", "job": job_id, "forms": forms}}
            lease, run = "submit-" + uuid4().hex, "local-submit"
            self.store.grant_lease(lease, run, doc["revision"])
            request = {"contractVersion": "local-mcp/v1", "projectId": doc["projectId"], "expectedRevision": doc["revision"], "sourceRevision": doc["revision"], "idempotencyKey": "submit-" + job_id,
                       "writer": {"kind": "coordinator", "runId": run, "attemptId": job_id, "leaseId": lease}, "nodes": [*written_nodes, completed, state], "edges": edges}
            try:
                written = self.store.commit_batch(request, [*replacements, job_id])
            except Exception:
                self.store.release_lease(lease)
                raise
            return {"operation": name, "status": "semantic", "accepted": True, "job": job_id, "nodeId": state["id"], "written": [n["id"] for n in written_nodes], "revision": written["revision"]}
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
        elif name in {"link_node_media", "select_media"}:
            kind = "media_link"
            if name == "select_media": fields["selected"] = True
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

    def _job_response(self, job: dict, revision: int) -> dict:
        snapshot = self._schema_snapshot()
        stage = job["fields"]["stage"]
        return {"job": job["id"], "status": "pending", "stage": stage, "revision": revision,
                "leaseId": job["fields"]["leaseId"], "forms": {kind: snapshot["formDefinitions"][kind] for kind in job["fields"]["forms"]},
                "requiredFields": snapshot["stageRequiredFields"][stage]}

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
        try:
            if replacement:
                written = self.store.replace_node(req, replacement["id"], replacement)
                return {"operation": name, "status": "semantic", "revision": written["revision"], "node": replacement}
            written = self.store.import_graph(req)
            return {"operation": name, "status": "semantic", "revision": written["revision"], "nodeId": node_id, "graph": self.store.read()}
        except Exception:
            # A rejected command must not strand the single-writer slot.
            from contextlib import suppress
            with suppress(ContractError):
                self.store.release_lease(lease_id)
            raise


def serve_jsonl(project_root: Path) -> None:
    """Small stdio endpoint accepting one JSON-RPC-like request per input line."""
    import sys
    service = LocalStoryAtom(project_root)
    for line in sys.stdin:
        request = None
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
