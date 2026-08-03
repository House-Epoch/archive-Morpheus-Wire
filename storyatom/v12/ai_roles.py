"""AI role inventory and invocation order for the v1.2 AI-first runtime.

The program schedules these agents, supplies dependency-closed context, assigns
IDs, checks reference closure, and bounds review rounds. Agents own meaning.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Awaitable, Callable, Protocol

# Ordered after frozen story/world and before package. Core phase agents
# (world/story/enrich/scenes/beats/frames) remain in pipeline.PHASE_ORDER.
AI_SUPPORT_ROLES: list[dict[str, str]] = [
    {"id": "scope_planner", "prompt": "scope_planner.md", "phase": "story"},
    {"id": "scope_reconciler", "prompt": "scope_reconciler.md", "phase": "frames"},
    {"id": "event_state_inference_agent", "prompt": "event_state_inference_agent.md", "phase": "beats"},
    {"id": "scene_cinematography_director", "prompt": "scene_cinematography_director.md", "phase": "beats"},
    {"id": "coverage_planner", "prompt": "coverage_planner.md", "phase": "beats"},
    {"id": "rep_textual_aggregator", "prompt": "rep_textual_aggregator.md", "phase": "frames"},
    {"id": "continuity_repair_agent", "prompt": "continuity_repair_agent.md", "phase": "frames"},
    {"id": "prompt_projector", "prompt": "prompt_projector.md", "phase": "frames"},
]

ROLE_ORDER = [row["id"] for row in AI_SUPPORT_ROLES]
MAX_AI_REVIEW_ROUNDS = 4


class AgentRunner(Protocol):
    async def run_json(self, **kwargs: Any) -> dict[str, Any]: ...


def role_manifest() -> list[dict[str, str]]:
    return deepcopy(AI_SUPPORT_ROLES)


def record_role_invocation(
    project: Any,
    role_id: str,
    *,
    status: str,
    context_hash: str | None = None,
    output_path: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Append to graph/ai_role_trace.json for observability and tests."""
    path = "graph/ai_role_trace.json"
    if project.exists(path):
        doc = project.read_json(path)
    else:
        doc = {"schema_version": "1.2", "roles": [], "order": ROLE_ORDER}
    entry = {
        "role_id": role_id,
        "status": status,
        "context_hash": context_hash,
        "output_path": output_path,
        "notes": notes,
        "sequence": len(doc["roles"]) + 1,
    }
    doc["roles"].append(entry)
    project.write_json(path, doc)
    return entry


async def invoke_support_role(
    agents: AgentRunner,
    project: Any,
    *,
    role_id: str,
    context_block: str,
    freedom: str,
    scope: str,
    source_grid: str = "(no additional source grid)",
    payload_schema: str = "story.schema.json",
    provider: str = "xai",
    max_tokens: int = 8000,
) -> dict[str, Any]:
    """Invoke one mmap support agent and persist its result losslessly."""
    meta = next((row for row in AI_SUPPORT_ROLES if row["id"] == role_id), None)
    if not meta:
        raise ValueError(f"Unknown AI support role {role_id!r}")
    from storyatom.v12.contracts import stable_hash

    context_hash = stable_hash({"role": role_id, "context": context_block[:20000]})
    out_path = f"graph/ai_roles/{role_id}.json"
    try:
        data = await agents.run_json(
            role=f"AI_ROLE:{role_id}",
            provider=provider,
            role_prompt_file=meta["prompt"],
            source_grid=source_grid,
            context_block=context_block,
            freedom=freedom,
            scope=scope,
            max_tokens=max_tokens,
            payload_schema=payload_schema,
            phase_dir_rel=f"agents/ai_roles/{role_id}",
        )
        project.write_json(out_path, data)
        record_role_invocation(project, role_id, status="ok", context_hash=context_hash, output_path=out_path)
        return data
    except Exception as exc:  # noqa: BLE001 — persist failure for review; pipeline decides hard fail
        record_role_invocation(
            project,
            role_id,
            status="failed",
            context_hash=context_hash,
            output_path=out_path,
            notes=str(exc)[:500],
        )
        # Provider failures are technical when the role was required for a scheduled job.
        project.write_json(
            out_path,
            {
                "schema_version": "1.2",
                "role_id": role_id,
                "status": "failed",
                "error": str(exc)[:2000],
                "ai_review_required": True,
            },
        )
        raise


def offline_role_stub(role_id: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
    """Deterministic stub for unit tests that assert invocation order without LLM."""
    return {
        "schema_version": "1.2",
        "role_id": role_id,
        "status": "stub",
        "authority": "ai",
        "context_keys": sorted((context or {}).keys()),
        "decisions": [],
        "findings": [],
        "notes": "offline stub — live pipeline replaces with agent run_json",
    }
