"""AI role inventory and invocation for Story Atom (4) AI-first pipeline.

Roles produce semantic artifacts. Runtime schedules, persists, IDs, and bounds rounds.
"""

from __future__ import annotations

import json
from copy import deepcopy
from typing import Any, Protocol

from storyatom.v12.contracts import stable_hash

# Mmap AUTHORITATIVE AI-FIRST AGENT PIPELINE order
AI_SUPPORT_ROLES: list[dict[str, str]] = [
    {"id": "project_contract_resolver", "prompt": "project_contract_resolver.md", "phase": "intent"},
    {"id": "source_evidence_agent", "prompt": "source_evidence_agent.md", "phase": "world"},
    {"id": "scope_planner", "prompt": "scope_planner.md", "phase": "story"},
    {"id": "event_state_inference_agent", "prompt": "event_state_inference_agent.md", "phase": "beats"},
    {"id": "scene_cinematography_director", "prompt": "scene_cinematography_director.md", "phase": "beats"},
    {"id": "coverage_planner", "prompt": "coverage_planner.md", "phase": "beats"},
    {"id": "rep_textual_aggregator", "prompt": "rep_textual_aggregator.md", "phase": "frames"},
    {"id": "continuity_repair_agent", "prompt": "continuity_repair_agent.md", "phase": "frames"},
    {"id": "prompt_projector", "prompt": "prompt_projector.md", "phase": "frames"},
    {"id": "scope_reconciler", "prompt": "scope_reconciler.md", "phase": "frames"},
]

ROLE_ORDER = [row["id"] for row in AI_SUPPORT_ROLES]
MAX_AI_REVIEW_ROUNDS = 4


class AgentRunner(Protocol):
    async def run_json(self, **kwargs: Any) -> dict[str, Any]: ...


def role_manifest() -> list[dict[str, str]]:
    return deepcopy(AI_SUPPORT_ROLES)


def roles_for_phase(phase: str) -> list[str]:
    return [row["id"] for row in AI_SUPPORT_ROLES if row["phase"] == phase]


def record_role_invocation(
    project: Any,
    role_id: str,
    *,
    status: str,
    context_hash: str | None = None,
    output_path: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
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


def build_complete_context(project: Any, *, role_id: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Dependency-closed context packet for a support role (mmap complete context)."""
    ctx: dict[str, Any] = {
        "role_id": role_id,
        "project_id": getattr(project, "project_id", None),
    }
    for path, key in (
        ("graph/project_contract.json", "project_contract"),
        ("graph/scope_plan.json", "scope_plan"),
        ("graph/budget_ledger.json", "budget_ledger"),
        ("graph/canon.json", "canon"),
        ("graph/world.json", "world"),
        ("graph/story.json", "story"),
        ("graph/entities.json", "entities"),
        ("graph/scenes.json", "scenes"),
        ("graph/beats.json", "beats"),
        ("graph/coverage.json", "coverage"),
        ("graph/state_checkpoints.json", "state_checkpoints"),
        ("graph/frames.json", "frames"),
        ("graph/ai_review.json", "ai_review"),
        ("status.json", "status"),
    ):
        if project.exists(path):
            try:
                ctx[key] = project.read_json(path)
            except Exception:  # noqa: BLE001
                ctx[key] = {"_error": "unreadable"}
    # Personality / atmosphere excerpts for frames-phase roles
    world = ctx.get("world") or {}
    if isinstance(world, dict):
        ctx["cast_personality"] = [
            {
                "id": c.get("id"),
                "name": c.get("name"),
                "personality": c.get("personality") or c.get("traits") or c.get("voice"),
            }
            for c in (world.get("cast") or [])
            if isinstance(c, dict)
        ]
    story = ctx.get("story") or {}
    if isinstance(story, dict):
        ctx["dialogue_turns"] = story.get("dialogue_turns") or []
    if extra:
        ctx.update(extra)
    return ctx


def offline_role_stub(role_id: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
    """Structural stub that pipeline can *consume* without LLM.

    Stubs mark authority=ai and supply empty containers; soft scaffolds in
    ai_orchestration fill from event fields when containers are empty.
    """
    context = context or {}
    base = {
        "schema_version": "1.2",
        "role_id": role_id,
        "status": "stub",
        "authority": "ai",
        "context_keys": sorted(context.keys()),
        "findings": [],
        "unresolved_questions": [],
        "confidence": None,
        "notes": "offline AI-role stub — live run_json replaces when provider available",
    }
    if role_id == "project_contract_resolver":
        base["project_intent"] = context.get("project_contract") or {}
        base["open_questions"] = []
    elif role_id == "source_evidence_agent":
        base["evidence_nodes"] = []
        base["assumptions"] = []
    elif role_id == "scope_planner":
        base["scope_plan"] = context.get("scope_plan") or {}
        base["selected_moment_ids"] = (context.get("scope_plan") or {}).get("selected_moment_ids") or []
    elif role_id == "event_state_inference_agent":
        base["checkpoints"] = []  # soft scaffold fills
        base["mutations_reviewed"] = []
    elif role_id == "scene_cinematography_director":
        base["scene_shot_plans"] = []
    elif role_id == "coverage_planner":
        base["coverage_slots"] = []
        base["waivers"] = []
        base["obligations"] = []
    elif role_id == "rep_textual_aggregator":
        base["patches"] = []  # no creative majority vote
        base["exit_reason"] = "converged"
        base["rounds"] = 0
        base["messages"] = []
    elif role_id == "continuity_repair_agent":
        base["revisions"] = []
        base["findings"] = []
    elif role_id == "prompt_projector":
        base["prompt_projections"] = []  # runtime may still scaffold prompts from frames
    elif role_id == "scope_reconciler":
        base["actions"] = []
        base["applied"] = False
        base["findings"] = []
    return base


async def invoke_support_role(
    agents: AgentRunner,
    project: Any,
    *,
    role_id: str,
    freedom: str,
    scope: str,
    source_grid: str = "(no additional source grid)",
    extra_context: dict[str, Any] | None = None,
    provider: str = "xai",
    max_tokens: int = 8000,
    use_live: bool = False,
) -> dict[str, Any]:
    """Invoke one role; always persists graph/ai_roles/{role}.json."""
    meta = next((row for row in AI_SUPPORT_ROLES if row["id"] == role_id), None)
    if not meta:
        raise ValueError(f"Unknown AI support role {role_id!r}")
    ctx = build_complete_context(project, role_id=role_id, extra=extra_context)
    context_hash = stable_hash({"role": role_id, "keys": sorted(ctx.keys())})
    out_path = f"graph/ai_roles/{role_id}.json"
    context_block = (
        f"## ROLE {role_id}\n"
        "You own semantic interpretation for this stage. Schemas are guidance. "
        "Record uncertainty; do not invent false precision. "
        "Preserve technical IDs and references.\n\n"
        f"## COMPLETE CONTEXT\n{json.dumps(ctx, ensure_ascii=False, default=str)[:100_000]}\n"
    )

    if use_live:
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
                payload_schema="story.schema.json",
                phase_dir_rel=f"agents/ai_roles/{role_id}",
            )
            if not isinstance(data, dict):
                raise TypeError("role output not object")
            data.setdefault("role_id", role_id)
            data.setdefault("authority", "ai")
            project.write_json(out_path, data)
            record_role_invocation(project, role_id, status="ok", context_hash=context_hash, output_path=out_path)
            return data
        except Exception as exc:  # noqa: BLE001
            record_role_invocation(
                project,
                role_id,
                status="failed",
                context_hash=context_hash,
                output_path=out_path,
                notes=str(exc)[:500],
            )
            stub = offline_role_stub(role_id, ctx)
            stub["live_error"] = str(exc)[:2000]
            project.write_json(out_path, stub)
            return stub

    stub = offline_role_stub(role_id, ctx)
    project.write_json(out_path, stub)
    record_role_invocation(
        project,
        role_id,
        status="materialized_stub",
        context_hash=context_hash,
        output_path=out_path,
    )
    return stub


async def materialize_phase_roles(
    agents: AgentRunner,
    project: Any,
    *,
    phase: str,
    freedom: str,
    scope: str,
    source_grid: str = "",
    use_live: bool = False,
    extra_context: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Materialize all roles for a pipeline phase; return role_id → payload."""
    out: dict[str, dict[str, Any]] = {}
    for role_id in roles_for_phase(phase):
        out[role_id] = await invoke_support_role(
            agents,
            project,
            role_id=role_id,
            freedom=freedom,
            scope=scope,
            source_grid=source_grid or "(empty)",
            extra_context=extra_context,
            use_live=use_live,
        )
    return out


def load_role(project: Any, role_id: str) -> dict[str, Any]:
    path = f"graph/ai_roles/{role_id}.json"
    if project.exists(path):
        return project.read_json(path)
    return {}
