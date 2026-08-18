"""Morpheus-owned operations fed directly from canonical Story Atom graph data.

Story Atom packages the generation units whose creative planning belongs upstream
(cast hierarchy, frames, clips, comic pages). Some established Morpheus
operations do not need another Story Atom package family: extras/crowds, props,
locations and location tours already have complete authored truth in the
canonical graph.

This module bridges those operations without NarrativeGraphV5. It only selects
canonical ids and delegates to the existing Story-Atom-native reference workflow,
which deterministically gathers declared fields, applies the Morpheus media-style
and execution preset envelope, binds parent assets, calls providers, and stamps
production_state.

No story inference belongs here. Missing authored data or required parent media
must remain visible failures; this layer never invents a substitute.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Awaitable, Callable, Sequence

from pipeline.handlers.models import LocationGridInput
from pipeline.media.reference_workflow import run_reference_generation
from pipeline.media.workflow import MediaWorkflowError, WorkflowReport
from pipeline.storyatom.graph_handle import open_story_atom_graph

GenerateFn = Callable[[str, Any], Awaitable[Any]]


class _GenerateAdapter:
    """Adapt the shared package ``generate(name, payload)`` callback to a handler.

    ``run_reference_generation`` predates the package executor and accepts a
    handler object. Keep one execution surface by routing its payloads back
    through the same callback used by package adapters.
    """

    def __init__(self, generate: GenerateFn) -> None:
        self._generate = generate

    supports_location_grid = True

    async def __aenter__(self) -> "_GenerateAdapter":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        return False

    async def generate(self, payload: Any) -> Any:
        route = "location_grid" if isinstance(payload, LocationGridInput) else "cast_image"
        return await self._generate(route, payload)


def graph_reference_ids(project_dir: Path | str) -> tuple[str, ...]:
    """Canonical ids whose reference production is graph-driven in Morpheus.

    Featured ``cast_`` age/state hierarchy is package-driven. Body-roster
    ``xtr_``/``crd_`` identities, props and places are established Morpheus
    reference operations whose authored descriptions already live in the graph.
    """

    sa = open_story_atom_graph(project_dir)
    if not sa.ready:
        return ()

    rows: list[dict[str, Any]] = []
    for getter_name in ("extras", "crowds", "props", "locations", "sublocations"):
        getter = getattr(sa, getter_name, None)
        if not callable(getter):
            continue
        try:
            rows.extend(row for row in (getter() or []) if isinstance(row, dict))
        except Exception:
            continue

    ordered: list[str] = []
    seen: set[str] = set()
    for row in rows:
        cid = str(row.get("cid") or "").strip()
        if cid and cid not in seen:
            seen.add(cid)
            ordered.append(cid)
    return tuple(ordered)


async def execute_graph_reference_operations(
    project_dir: Path | str,
    *,
    generate: GenerateFn,
    only: Sequence[str] | None = None,
    force: bool = False,
) -> WorkflowReport:
    """Execute graph-driven reference operations without creating new packages.

    Spend authorization remains owned by the surrounding Morpheus job/gate. The
    package/reference integration invokes this only after that operation has been
    admitted, so this delegate must not create a second independent authorization
    plan for the same reference-build job.
    """

    canonical = graph_reference_ids(project_dir)
    if not canonical:
        return WorkflowReport(
            kind="reference_generation",
            stage="references",
            notes=["no graph-driven Story Atom reference operations"],
        )

    wanted = {str(value).strip() for value in (only or []) if str(value).strip()}
    selected = tuple(cid for cid in canonical if not wanted or cid in wanted)
    if wanted and not selected:
        return WorkflowReport(
            kind="reference_generation",
            stage="references",
            notes=["requested ids contain no graph-driven Story Atom references"],
        )

    adapter = _GenerateAdapter(generate)
    try:
        return await run_reference_generation(
            project_dir,
            handler=adapter,
            only=selected,
            force=force,
            require_spend=False,
        )
    except MediaWorkflowError:
        raise


__all__ = [
    "execute_graph_reference_operations",
    "graph_reference_ids",
]
