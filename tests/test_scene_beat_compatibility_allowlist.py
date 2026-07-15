from __future__ import annotations

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

# These patterns represent direct legacy graph access. Literal serialized keys
# such as "scene_id" and "sceneId" remain allowed for compatibility payloads.
DIRECT_LEGACY_PATTERNS = (
    re.compile(r"\bgraph\.scenes\b"),
    re.compile(r"\.scene_id\b"),
    re.compile(r"\.scene_ids\b"),
    re.compile(r"\.scene_order\b"),
)

SCAN_TARGETS = (
    "pipeline/graph",
    "pipeline/llm",
    "pipeline/agent/skills",
    "pipeline/legacy_runner.py",
    "web/sidecar_app.py",
    "pipeline/video_prompt_projection.py",
    "web/workspace_api.py",
)

# Remaining direct accesses are explicit compatibility surfaces or deferred
# deletion/migration targets from the redesign plan:
# - schema aliases and serialized compatibility fields
# - scene/shot payload compatibility until 3.18, 3.27, 3.35, 3.36
# - serialized compatibility fields
ALLOWED_DIRECT_LEGACY_PATHS = {
    Path("pipeline/graph/materializer.py"),
    Path("pipeline/graph/schema.py"),
    # V5 deliberately restores Scene as a first-class canonical node rather
    # than using the v3 scene-as-beat compatibility alias guarded here.
    Path("pipeline/graph/v5/models.py"),
    Path("pipeline/graph/v5/adapters.py"),
    # V5 invalidation traverses that canonical Scene -> Beat dependency; these
    # are not accesses to the legacy scene-as-beat compatibility surface.
    Path("pipeline/graph/v5/dirty.py"),
}


def _iter_source_files() -> list[Path]:
    files: list[Path] = []
    for target in SCAN_TARGETS:
        path = ROOT / target
        if path.is_file():
            files.append(path)
            continue
        for candidate in path.rglob("*"):
            if "__pycache__" in candidate.parts or not candidate.is_file():
                continue
            if candidate.suffix in {".py", ".md"} or candidate.parent.name == "skills":
                files.append(candidate)
    return sorted(files)


def test_direct_scene_id_graph_access_is_allowlisted() -> None:
    violations: list[str] = []
    for path in _iter_source_files():
        rel = path.relative_to(ROOT)
        if rel in ALLOWED_DIRECT_LEGACY_PATHS:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for line_number, line in enumerate(text.splitlines(), start=1):
            if any(pattern.search(line) for pattern in DIRECT_LEGACY_PATTERNS):
                violations.append(f"{rel}:{line_number}: {line.strip()}")

    assert not violations, (
        "Direct scene_id/scene graph access must use beat_id internally. "
        "Keep serialized scene_id keys for compatibility, but add any direct "
        "legacy access here only with a redesign-plan reason.\n"
        + "\n".join(violations)
    )
