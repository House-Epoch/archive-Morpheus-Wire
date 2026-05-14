"""Runtime adapter for sidecar Morpheus chat wiring."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pipeline.llm.morpheus_agent import MorpheusAgent, MorpheusResult
from web import sidecar_chat_context as _chat_context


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
            "Mode: single permission-gated Morpheus chat. Read and inspect freely. "
            "If the user asks for a project change, ask for confirmation before any manifest, graph, text, "
            "or media mutation. After confirmation, use creative_output/manifest.md as the canonical write "
            "contact point for frame changes and use image/video tools only to launch targeted media edits."
        )
        system_prompt = mode_hint
        system_prompt += self.focus_summary(focus_target, focus_targets)
        system_prompt += self.stage_context_summary()

        project_root = self.project_dir()
        agent = self.morpheus_agent_factory(api_key, project_root, self.app_dir, self.skills_dir)
        return agent.run(
            content,
            system_prompt=system_prompt,
            mode=mode_normalized,
            cache_key=f"{project_root.name}-ui-chat-{mode_normalized}",
            max_tool_turns=16,
            conversation_history=conversation_history or [],
        )
