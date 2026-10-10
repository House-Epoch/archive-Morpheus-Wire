"""Runtime adapter for sidecar Morpheus chat wiring."""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.usage_tracking import activate_usage_context, get_usage_tracker, run_on_tracker_loop
from pipeline.llm.morpheus_agent import MorpheusAgent, MorpheusResult
from web import sidecar_chat_context as _chat_context

LOGGER = logging.getLogger("web.sidecar_chat_runtime")

# Chat modes whose LLM usage is charged to the wallet. The agreement form
# quotes "Rewrites (LLM usage)" and says it will be charged, but until
# 2026-09-04 nothing debited it: the rows landed with a null usage job and no
# settlement path ever selected them (Production Audit, M-4). Suggest-mode
# turns (questions, planning, quotes) stay platform-absorbed.
CHARGED_CHAT_MODES = frozenset({"execute"})


def run_agent_with_usage_job(
    *,
    project_id: str,
    owner_user_id: str | None,
    mode: str,
    run: Callable[[], MorpheusResult],
) -> MorpheusResult:
    """Run one agent turn under a persisted usage job and settle it if charged.

    The usage job is created through the tracker before the run so every
    provider call the agent makes attaches to it (``token_usage.usage_job_id``
    is a foreign key into ``usage_jobs``). For charged modes the queued rows
    are drained and settled through ``settle_postpaid_usage_job``, which
    charges only the not-yet-charged delta, so a retry cannot double-bill.
    A settlement failure is logged at ERROR and reported on the result; it
    never fails the chat turn.
    """
    tracker = get_usage_tracker()
    charged = mode in CHARGED_CHAT_MODES
    if tracker is None:
        return run()
    job = None
    try:
        job = run_on_tracker_loop(
            lambda: tracker.start_job(
                project_id=project_id,
                job_type="morpheus_execute" if charged else "morpheus_chat",
                user_id=owner_user_id,
                handler="morpheus_chat",
                metadata={
                    "mode": mode,
                    "billing_mode": "postpaid_usage" if charged else "platform_absorbed",
                },
            )
        )
    except Exception as exc:  # noqa: BLE001 - attribution must never block the chat
        LOGGER.warning("morpheus_chat_usage_job_start_failed project=%s error_type=%s", project_id, type(exc).__name__)
        job = None

    status = "succeeded"
    try:
        with activate_usage_context(
            usage_job_id=job.id if job is not None else None,
            project_id=project_id,
            user_id=owner_user_id,
            handler="morpheus_chat",
        ):
            result = run()
    except Exception:
        status = "failed"
        raise
    finally:
        if job is not None:
            try:
                run_on_tracker_loop(lambda: tracker.complete_job(job, status=status))
            except Exception as exc:  # noqa: BLE001
                LOGGER.warning("morpheus_chat_usage_job_close_failed job=%s error_type=%s", job.id, type(exc).__name__)

    if not (charged and job is not None):
        return result
    if not owner_user_id:
        LOGGER.error("morpheus_execute_settlement_skipped project=%s reason=no_owner_user_id job=%s", project_id, job.id)
        if result.settlement is not None:
            result.settlement["llm_usage"] = {"usage_job_id": job.id, "error": "no_owner_user_id"}
        return result
    try:
        from core.economy_settlement import settle_postpaid_usage_job

        run_on_tracker_loop(tracker.drain_pending)
        charge = run_on_tracker_loop(
            lambda: settle_postpaid_usage_job(
                owner_user_id,
                f"{project_id}:morpheus_execute",
                usage_job_id=job.id,
            ),
            timeout=60.0,
        )
        LOGGER.info("morpheus_execute_settled project=%s job=%s charge=%s", project_id, job.id, charge)
        if result.settlement is not None:
            result.settlement["llm_usage"] = {"usage_job_id": job.id, "charge": charge}
            credits = charge.get("total_credits", charge.get("charged_credits"))
            if credits is not None:
                previous = str(result.settlement.get("display") or "")
                display = f"Agent usage: {int(credits)} credits charged"
                # The agent's pre-settlement footer contains a quote, not a
                # wallet result. Replace only that exact generated footer.
                if previous and result.text.rstrip().endswith(previous + "."):
                    result.text = result.text.rstrip()[:-(len(previous) + 1)].rstrip()
                result.text = f"{result.text}\n\n{display}.".strip()
                result.settlement.update(
                    display=display, llm_credits=int(credits), source="wallet_ledger",
                    phase="actual", kind="morpheus_agent_usage",
                )
                # Media receipts are separately settled; a quoted combined
                # total must not survive as an authoritative total.
                result.settlement.pop("job_total", None)
    except Exception as exc:  # noqa: BLE001 - never fail the turn after the work is done
        LOGGER.error(
            "morpheus_execute_settlement_failed project=%s job=%s error_type=%s",
            project_id,
            job.id,
            type(exc).__name__,
            exc_info=True,
        )
        if result.settlement is not None:
            result.settlement["llm_usage"] = {"usage_job_id": job.id, "error": type(exc).__name__}
    return result

# One agent run per project at a time. Chat turns now execute on worker
# threads (asyncio.to_thread in web/routes/chat.py) alongside gate edits
# (asyncio.to_thread in web/routes/skeleton.py); without this lock two runs
# could mutate the same project's manifest/graph/conversation files
# concurrently — the old synchronous chat handler serialized them only by
# accident of blocking the event loop.
_AGENT_LOCKS: dict[str, threading.Lock] = {}
_AGENT_LOCKS_GUARD = threading.Lock()


def _agent_lock(project_root: Path) -> threading.Lock:
    key = str(project_root)
    with _AGENT_LOCKS_GUARD:
        lock = _AGENT_LOCKS.get(key)
        if lock is None:
            lock = _AGENT_LOCKS[key] = threading.Lock()
        return lock


# Story Atom is the only story model: there is no outline_skeleton.md and no
# manifest.md to edit.
# Pointing the agent at those tools is why a world-gate rename resolved
# `loc_anvil_nine` and `cast_ines_varo` and then reported "no graph nodes,
# manifest blocks, or frames were updated" — it had been told to reach for
# artifacts this project does not have, so it found the targets and stopped.
_DIRECT_GRAPH_GATE_SCOPE_HINTS = (
    "This project is Story Atom native: the Story Atom graph IS the source of truth. There "
    "is no outline_skeleton.md and no creative_output/manifest.md, so "
    "edit_skeleton_section and update_manifest_frame_blocks do not apply here "
    "— do not reach for them, and never report a change as blocked on them. "
    "Scope hints by gate: skeleton/world → the world, story, cast, prop and "
    "location nodes (update_graph_node for one, update_graph_nodes for "
    "several); entity_review/references → the same node updates, followed by a "
    "separately approved spend-gated references run when media must change; "
    "script/cut and timeline → frame nodes and prompts (update_graph_node on "
    "the frame, edit_frame or regenerate_frame for an explicitly approved "
    "image edit). Resolve a name to its node id first "
    "(resolve_reference / get_graph_node), then write with the graph tools."
)


def _gate_scope_hints(project_root: Path) -> str:
    """Which tool family this project's gate edits actually go through.

    Every project that can open is Story Atom native, so there is one answer.
    """
    return _DIRECT_GRAPH_GATE_SCOPE_HINTS


def _default_agent_factory(api_key: str, project_root: Path, repo_root: Path, skills_dir: Path) -> MorpheusAgent:
    return MorpheusAgent(
        api_key=api_key,
        project_root=project_root,
        repo_root=repo_root,
        skills_dir=skills_dir,
    )


@dataclass(frozen=True)
class SidecarChatRuntime:
    project_dir: Callable[[], Path]
    app_dir: Path
    skills_dir: Path
    build_frame_context: Callable[[Path, str], dict[str, Any] | None]
    frame_image_path: Callable[[str], str]
    frame_video_path: Callable[[str], str]
    load_json: Callable[[Path, Any], Any]
    workspace_state: Callable[[], dict[str, Any]]
    status_from_phase_files: Callable[[Path, dict[str, Any]], tuple[str, Any]]
    xai_api_key: Callable[[], str]
    morpheus_agent_factory: Callable[[str, Path, Path, Path], Any] = _default_agent_factory
    # The wallet an execute turn is charged to (the project's owner as the
    # sidecar was spawned for). None means attribute but never charge.
    owner_user_id: Callable[[], str | None] = lambda: None

    def chat_context_deps(self) -> _chat_context.ChatContextDependencies:
        return _chat_context.ChatContextDependencies(
            project_dir=self.project_dir(),
            build_frame_context=self.build_frame_context,
            frame_image_path=self.frame_image_path,
            frame_video_path=self.frame_video_path,
            load_json=self.load_json,
            workspace_state=self.workspace_state,
            status_from_phase_files=self.status_from_phase_files,
        )

    def focus_target_context_summary(self, target: dict[str, Any]) -> str:
        return _chat_context.focus_target_context_summary(target, self.chat_context_deps())

    def focus_summary(
        self,
        focus_target: dict[str, Any] | None,
        focus_targets: list[dict[str, Any]] | None = None,
    ) -> str:
        return _chat_context.focus_summary(focus_target, focus_targets, self.chat_context_deps())

    def stage_context_summary(self) -> str:
        return _chat_context.stage_context_summary(self.chat_context_deps())

    def run_checkpoint_change_request(self, gate: str, feedback: str) -> MorpheusResult:
        """Execute a review-gate change request through the agent's execute tier.

        Gate change requests are pre-approved by construction — the user wrote
        the edit at an explicit review gate — so this skips the chat tier's
        classify/approve round-trip. Before this existed, the feedback was
        appended to workspace state (or logs/ui_skeleton_feedback.json) and
        nothing ever consumed it: the UI acknowledged an edit that never fired.
        """
        api_key = self.xai_api_key()
        if not api_key:
            return MorpheusResult(
                text=(
                    "The change request was recorded, but the runtime backend has no XAI_API_KEY, "
                    "so it could not be applied automatically."
                ),
                intent="error",
                action="error",
            )
        gate_label = str(gate or "").strip().lower() or "review"
        project_root = self.project_dir()
        system_prompt = (
            "Mode: review-gate change request (pre-approved). The user wrote this change request at the "
            f"'{gate_label}' review gate; the pipeline is parked there until they re-accept the gate. "
            "Apply the requested change to the project NOW using the mutating tools, then report what "
            "changed in 2-4 plain sentences. "
            "First read get_project_index. Discover story/page/panel ids with query_graph_database "
            "and inspect exact ids with get_graph_node. locate_change only matches literal names, "
            "aliases or ids; an empty match for a sentence does not mean the graph is missing. "
            "Verify each changed node from its write receipt before reporting success. "
            + _gate_scope_hints(project_root)
        )
        system_prompt += self.stage_context_summary()
        agent = self.morpheus_agent_factory(api_key, project_root, self.app_dir, self.skills_dir)
        def _run() -> MorpheusResult:
            with _agent_lock(project_root):
                return agent.run(
                    str(feedback or "").strip(),
                    system_prompt=system_prompt,
                    mode="execute",
                    cache_key=f"{project_root.name}-gate-edit-{gate_label}",
                    conversation_history=[],
                    preapproved=True,
                )

        return run_agent_with_usage_job(
            project_id=project_root.name,
            owner_user_id=self.owner_user_id(),
            mode="execute",
            run=_run,
        )

    def run_morpheus_chat(
        self,
        content: str,
        focus_target: dict[str, Any] | None = None,
        focus_targets: list[dict[str, Any]] | None = None,
        mode: str = "suggest",
        conversation_history: list[dict[str, Any]] | None = None,
    ) -> MorpheusResult:
        api_key = self.xai_api_key()
        if not api_key:
            return MorpheusResult(
                text=(
                    "Morpheus is not configured yet because XAI_API_KEY is missing on the runtime backend. "
                    "The workspace is loaded, but chat reasoning is unavailable."
                ),
                intent="error",
                action="error",
            )

        mode_normalized = str(mode or "suggest").strip().lower()
        # Keep this per-request prefix tight: scope rules live in
        # MorpheusAgent.PERSONALITY_PROMPT, so duplicating them here can drift.
        mode_hint = (
            "Mode: product-delivery Morpheus chat. Anything the user expresses: ANSWER questions, "
            "HELP them, ENACT desired changes. "
            "LEARN first, freely: get_project_index, resolve_reference, locate_change, get_frame_context "
            "(read its `context` slice), preview_contact_tree, inventory_media, list_missing_media. "
            "LOOK when a picture is in question: review_picture(frame_id) sees the frame with its plates "
            "and the slice, and reports who is actually there and what does not match. "
            "Clothes live on state_ — locate_change before any wardrobe write. "
            "Text edits are free and go through update_graph_node (they reach Story Atom's store). "
            "Anything that redraws costs credits: price it with estimate_edit_cost, plan_media_edit or "
            "preview_entity_swap, put the task, the items and the ~credits on the agreement form, and "
            "run nothing paid until the user says yes. Then run exactly what was quoted "
            "(edit_frame, regenerate_frame, swap_entity, or a gate approval) and verify against the graph."
        )
        system_prompt = mode_hint
        system_prompt += self.focus_summary(focus_target, focus_targets)
        system_prompt += self.stage_context_summary()

        project_root = self.project_dir()
        agent = self.morpheus_agent_factory(api_key, project_root, self.app_dir, self.skills_dir)

        def _run() -> MorpheusResult:
            with _agent_lock(project_root):
                result = agent.run(
                    content,
                    system_prompt=system_prompt,
                    mode=mode_normalized,
                    cache_key=f"{project_root.name}-ui-chat-{mode_normalized}",
                    max_tool_turns=16,
                    conversation_history=conversation_history or [],
                )
                result.project_context_updates = agent.extract_project_context(content, conversation_history)
                return result

        return run_agent_with_usage_job(
            project_id=project_root.name,
            owner_user_id=self.owner_user_id(),
            mode=mode_normalized,
            run=_run,
        )
