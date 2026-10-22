"""Run a real disposable-project bulk graph import/export round trip."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from contracts.local_mcp_runtime import ContractError, confined
from contracts.local_story_atom import LocalStoryAtom


ROOT = Path(__file__).parent / "phase2" / f"bulk-roundtrip-project-{uuid4().hex[:10]}"
ROOT.mkdir(parents=True, exist_ok=True)
service = LocalStoryAtom(ROOT)
service.store.grant_lease("phase2-roundtrip-lease", "phase2-roundtrip", 0)
request = {
    "contractVersion": "local-mcp/v1",
    "projectId": "phase2-disposable-roundtrip",
    "expectedRevision": 0,
    "sourceRevision": 0,
    "idempotencyKey": "phase2-roundtrip-001",
    "writer": {
        "kind": "coordinator",
        "runId": "phase2-roundtrip",
        "attemptId": "roundtrip-001",
        "leaseId": "phase2-roundtrip-lease",
    },
    "nodes": [
        {"id": "source-001", "type": "source", "fields": {"text": "Disposable roundtrip source."}},
        {"id": "scene-001", "type": "scene", "fields": {"label": "Disposable roundtrip scene"}},
    ],
    "edges": [{"from": "source-001", "to": "scene-001", "relation": "supports"}],
}
(ROOT / "import-request.json").write_text(json.dumps(request, indent=2) + "\n", encoding="utf-8")
imported = service.call("graph_import", request)
exported = service.call("graph_export", {})
roundtrip = imported["revision"] == 1 and exported["projectId"] == request["projectId"] and exported["nodes"] == request["nodes"] and exported["edges"] == request["edges"]
assert roundtrip

bad_lease = {**request, "idempotencyKey": "phase2-roundtrip-bad-lease", "expectedRevision": 1,
             "sourceRevision": 1, "writer": {**request["writer"], "leaseId": "missing-lease"}}
try:
    service.call("graph_import", bad_lease)
except ContractError as exc:
    lease_rejected = "lease" in str(exc).casefold()
else:
    lease_rejected = False
assert lease_rejected

stale = {**request, "idempotencyKey": "phase2-roundtrip-stale", "expectedRevision": 0,
         "sourceRevision": 0, "writer": {**request["writer"], "leaseId": "phase2-roundtrip-lease"}}
try:
    service.call("graph_import", stale)
except ContractError as exc:
    revision_rejected = "revision" in str(exc).casefold()
else:
    revision_rejected = False
assert revision_rejected

try:
    confined(ROOT, "../outside-project")
except ContractError as exc:
    root_escape_rejected = "project" in str(exc).casefold() or "root" in str(exc).casefold()
else:
    root_escape_rejected = False
assert root_escape_rejected

(ROOT / "exported-graph.json").write_text(json.dumps(exported, indent=2) + "\n", encoding="utf-8")
(ROOT / "roundtrip-result.json").write_text(json.dumps({
    "projectDirectory": str(ROOT.resolve()),
    "import_revision": imported["revision"],
    "roundtrip_equal": roundtrip,
    "bad_lease_rejected": lease_rejected,
    "stale_revision_rejected": revision_rejected,
    "root_escape_rejected": root_escape_rejected,
    "canonical_graph": "graph/project_graph.json",
}, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"roundtrip_equal": roundtrip, "bad_lease_rejected": lease_rejected,
                  "stale_revision_rejected": revision_rejected, "root_escape_rejected": root_escape_rejected,
                  "revision": imported["revision"]}))
