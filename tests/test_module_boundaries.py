from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOTS = ("access", "alpha_gating", "core", "persistence", "pipeline", "web", "workers")
PROJECT_TOPS = set(SOURCE_ROOTS)

# Composition/legacy roots still being drained during the Phase 6 split. They
# are allowed to wire across layers until the remaining split slices remove them.
COMPOSITION_OR_LEGACY_ROOTS = {
    "pipeline.legacy_runner",
    "web.gateway",
    "web.gateway_app",
    "web.sidecar",
    "web.sidecar_app",
    "web.admin_console_api",
    "web.economy_api",
    "web.workspace_api",
}

# Explicit temporary edges that reflect unfinished plan items. Keeping them
# named here makes the remaining cleanup visible without letting new drift in.
KNOWN_TRANSITIONAL_EDGES = {
    ("core.economy", "persistence"),
    ("core.economy_settlement", "persistence"),
    ("core.economy_subscriptions", "persistence"),
    ("core.quotas", "persistence"),
    ("core.usage_tracking", "persistence"),
    # Economy subsystem reads/writes its ledger through the persistence layer,
    # like core.quotas/core.usage_tracking, until a context-dep seam exists.
    ("core.economy", "persistence"),
    ("core.economy_subscriptions", "persistence"),
    ("core.economy_settlement", "persistence"),
    ("core.economy_orders", "persistence"),
    ("pipeline.llm.project_tools", "web"),
    ("workers.supabase_pipeline_worker", "web"),
    # Admin project debug still hydrates via persistence until context deps land
    ("web.admin_console.project_debug", "persistence"),
}

# Shared flag/helpers under pipeline.phases are not "phase drivers"
_PHASE_SHARED_MODULES = frozenset(
    {
        "pipeline.phases.stage1_flags",
        "pipeline.phases.default_flip",
    }
)


@dataclass(frozen=True)
class ImportEdge:
    importer: str
    imported: str
    path: Path
    line: int

    def display(self) -> str:
        return f"{self.path.relative_to(REPO_ROOT)}:{self.line} imports {self.imported}"


def _module_name(path: Path) -> str:
    return ".".join(path.relative_to(REPO_ROOT).with_suffix("").parts)


def _resolve_relative_import(importer: str, level: int, module: str | None) -> str:
    if level == 0:
        return module or ""
    parts = importer.split(".")
    package_parts = parts[:-1]
    if level > 1:
        package_parts = package_parts[: -(level - 1)]
    if module:
        package_parts.extend(module.split("."))
    return ".".join(part for part in package_parts if part)


def _iter_python_files() -> list[Path]:
    paths: list[Path] = []
    for root in SOURCE_ROOTS:
        paths.extend(REPO_ROOT.joinpath(root).rglob("*.py"))
    return sorted(path for path in paths if "__pycache__" not in path.parts)


def _iter_import_edges() -> list[ImportEdge]:
    edges: list[ImportEdge] = []
    for path in _iter_python_files():
        importer = _module_name(path)
        if importer in COMPOSITION_OR_LEGACY_ROOTS:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".", 1)[0] in PROJECT_TOPS:
                        edges.append(ImportEdge(importer, alias.name, path, node.lineno))
            elif isinstance(node, ast.ImportFrom):
                imported = _resolve_relative_import(importer, node.level, node.module)
                if imported and imported.split(".", 1)[0] in PROJECT_TOPS:
                    edges.append(ImportEdge(importer, imported, path, node.lineno))
    return edges


def _is_admin_console_module(module: str) -> bool:
    return module.startswith("web.admin_console.")


def _is_route_module(module: str) -> bool:
    return (
        module.startswith("web.routes.")
        or module.startswith("access.routes.")
        or module.startswith("alpha_gating.routes.")
        or _is_admin_console_module(module)
        or module == "admin_console.api"
    )


def _is_persistence_module(module: str) -> bool:
    return module == "persistence" or module.startswith("persistence.")


def _is_core_module(module: str) -> bool:
    return module == "core" or module.startswith("core.")


def _is_route_import(module: str) -> bool:
    return (
        module.startswith("web.routes.")
        or module.startswith("access.routes.")
        or module.startswith("alpha_gating.routes.")
        or module == "admin_console.api"
    )


def _is_web_entry_import(module: str) -> bool:
    return module in {"web.gateway", "web.gateway_app", "web.sidecar", "web.sidecar_app"}


def test_route_modules_do_not_import_persistence_or_peer_routes() -> None:
    violations: list[str] = []
    for edge in _iter_import_edges():
        if not _is_route_module(edge.importer):
            continue
        if (edge.importer, edge.imported.split(".", 1)[0]) in KNOWN_TRANSITIONAL_EDGES:
            continue
        if _is_persistence_module(edge.imported):
            violations.append(f"{edge.display()} — route modules must go through BL/context deps, not persistence directly")
        if _is_route_import(edge.imported):
            violations.append(f"{edge.display()} — route modules must not import peer route modules")

    assert violations == []


def test_core_modules_do_not_import_higher_layers_except_named_transitions() -> None:
    violations: list[str] = []
    for edge in _iter_import_edges():
        if not _is_core_module(edge.importer):
            continue
        imported_top = edge.imported.split(".", 1)[0]
        if (edge.importer, imported_top) in KNOWN_TRANSITIONAL_EDGES:
            continue
        if imported_top != "core":
            violations.append(f"{edge.display()} — core must stay cross-cutting and layer-neutral")

    assert violations == []


def test_persistence_modules_only_import_persistence_or_core() -> None:
    violations: list[str] = []
    for edge in _iter_import_edges():
        if not _is_persistence_module(edge.importer):
            continue
        imported_top = edge.imported.split(".", 1)[0]
        if imported_top not in {"persistence", "core"}:
            violations.append(f"{edge.display()} — persistence must not import BL, routes, or web entrypoints")

    assert violations == []


def test_bl_modules_do_not_import_routes_or_web_entrypoints() -> None:
    violations: list[str] = []
    for edge in _iter_import_edges():
        if _is_route_module(edge.importer) or _is_core_module(edge.importer) or _is_persistence_module(edge.importer):
            continue
        imported_top = edge.imported.split(".", 1)[0]
        if (edge.importer, imported_top) in KNOWN_TRANSITIONAL_EDGES:
            continue
        if _is_route_import(edge.imported) or _is_web_entry_import(edge.imported):
            violations.append(f"{edge.display()} — BL modules must not import routes or web entrypoints")

    assert violations == []


def test_pipeline_handlers_do_not_import_phase_drivers() -> None:
    violations = [
        edge.display()
        for edge in _iter_import_edges()
        if edge.importer.startswith("pipeline.handlers.")
        and edge.imported.startswith("pipeline.phases.")
    ]

    assert violations == []


def test_phase_drivers_do_not_import_each_other() -> None:
    # phase_1_outline may dispatch to phase_1_claim under STAGE1_MODE=claim (S6)
    allowed_pairs = {
        ("pipeline.phases.phase_1_outline", "pipeline.phases.phase_1_claim"),
        ("pipeline.phases.phase_1_claim", "pipeline.phases.stage1_flags"),
        ("pipeline.phases.phase_1_outline", "pipeline.phases.stage1_flags"),
    }
    violations = [
        edge.display()
        for edge in _iter_import_edges()
        if edge.importer.startswith("pipeline.phases.")
        and edge.imported.startswith("pipeline.phases.")
        and edge.importer != edge.imported
        and edge.imported not in _PHASE_SHARED_MODULES
        and (edge.importer, edge.imported) not in allowed_pairs
        and not any(
            edge.imported == shared or edge.imported.startswith(shared + ".")
            for shared in _PHASE_SHARED_MODULES
        )
    ]

    assert violations == []
