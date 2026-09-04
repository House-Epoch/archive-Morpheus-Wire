"""Runtime adapter for sidecar Morpheus chat wiring."""
from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pipeline.llm.morpheus_agent import MorpheusAgent, MorpheusResult
from web import sidecar_chat_context as _chat_context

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
            + _gate_scope_hints(project_root)
        )
        system_prompt += self.stage_context_summary()
        agent = self.morpheus_agent_factory(api_key, project_root, self.app_dir, self.skills_dir)
        with _agent_lock(project_root):
            return agent.run(
                str(feedback or "").strip(),
                system_prompt=system_prompt,
                mode="execute",
                cache_key=f"{project_root.name}-gate-edit-{gate_label}",
                conversation_history=[],
                preapproved=True,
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
        with _agent_lock(project_root):
            return agent.run(
                content,
                system_prompt=system_prompt,
                mode=mode_normalized,
                cache_key=f"{project_root.name}-ui-chat-{mode_normalized}",
                max_tool_turns=16,
                conversation_history=conversation_history or [],
            )
