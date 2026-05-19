from __future__ import annotations

from pathlib import Path
from typing import Any


def detect_schema_staleness(project_dir: Path) -> dict[str, Any]:
    """Legacy schema-lift endpoint compatibility.

    The simplified manifest schema writes world fields only on WorldContext.
    Graph construction inherits those fields into location/prop graph nodes
    and all PromptNodes, so no compatibility backfill endpoint is needed.
    """
    return {"stale": False}


def refresh_schema(project_dir: Path) -> dict[str, Any]:
    """Compatibility endpoint retained for older clients.

    There is no client-triggered schema lift in the simplified manifest flow.
    Stage 1 writes canonical fields, and graph construction copies WorldContext
    into location/prop nodes plus PromptNodes when graphing completes.
    """
    return {"applied": False, "reason": "simplified_manifest_schema"}
