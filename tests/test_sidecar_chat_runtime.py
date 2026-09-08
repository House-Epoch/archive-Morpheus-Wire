from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.llm.morpheus_agent import MorpheusResult
from web.sidecar_chat_runtime import SidecarChatRuntime


def test_gate_edits_use_the_same_attributed_settlement_as_chat(tmp_path, monkeypatch):
    from web import sidecar_chat_runtime
    calls = []
    runtime = _runtime(tmp_path, calls=calls)
    wrapped = []

    def track(**kwargs):
        wrapped.append(kwargs)
        return kwargs['run']()

    monkeypatch.setattr(sidecar_chat_runtime, 'run_agent_with_usage_job', track)
    result = runtime.run_checkpoint_change_request('script', 'Correct the panel')
    assert result.text == 'ok'
    assert wrapped[0]['project_id'] == tmp_path.name
    assert wrapped[0]['mode'] == 'execute'
    assert calls[0]['preapproved'] is True


class FakeMorpheusAgent:
    def __init__(self, calls: list[dict[str, Any]]) -> None:
        self.calls = calls

    def run(self, content: str, **kwargs: Any) -> MorpheusResult:
        self.calls.append({"content": content, **kwargs})
        return MorpheusResult(text="ok", intent="chat")


def _runtime(
    tmp_path: Path,
    *,
    api_key: str = "test-key",
    frame_context: dict[str, Any] | None = None,
    calls: list[dict[str, Any]] | None = None,
) -> SidecarChatRuntime:
    def build_frame_context(_project_dir: Path, _frame_id: str) -> dict[str, Any] | None:
        return frame_context

    def load_json(_path: Path, _default: Any) -> Any:
        return {
            "status": "generating_frames",
            "phases": {"phase_5": {"status": "running"}},
        }

    def agent_factory(_api_key: str, _project_root: Path, _repo_root: Path, _skills_dir: Path) -> FakeMorpheusAgent:
        return FakeMorpheusAgent(calls if calls is not None else [])

    return SidecarChatRuntime(
        project_dir=lambda: tmp_path,
        app_dir=tmp_path.parent,
        skills_dir=tmp_path.parent / "skills",
        build_frame_context=build_frame_context,
        frame_image_path=lambda frame_id: f"frames/composed/{frame_id}.png",
        frame_video_path=lambda frame_id: f"video/clips/{frame_id}.mp4",
        load_json=load_json,
        workspace_state=lambda: {"approvals": {"referencesApprovedAt": "2026-05-01T00:00:00Z"}},
        status_from_phase_files=lambda _project_dir, _manifest: ("timeline_review", 72),
        xai_api_key=lambda: api_key,
        morpheus_agent_factory=agent_factory,
    )


def test_chat_runtime_builds_focus_and_stage_context(tmp_path: Path) -> None:
    runtime = _runtime(
        tmp_path,
        frame_context={"frame": {"beat_id": "beat_1", "dialogue_ids": ["dlg_1"], "action_summary": "Ava waits."}},
    )

    focus = runtime.focus_summary({"type": "frame", "id": "f_001", "name": "Frame 1"})
    stage = runtime.stage_context_summary()

    assert "Focused frame asset context for f_001" in focus
    assert "beat_id=beat_1" in focus
    assert "Current project pipeline status: generating_frames." in stage
    assert "Phase 5 (Story Atom Frame Images): running." in stage


def test_chat_runtime_returns_configuration_error_without_api_key(tmp_path: Path) -> None:
    result = _runtime(tmp_path, api_key="").run_morpheus_chat("hello")

    assert result.intent == "error"
    assert result.action == "error"
    assert "XAI_API_KEY is missing" in result.text


def test_chat_runtime_runs_agent_with_focus_and_stage_prompt(tmp_path: Path) -> None:
    calls: list[dict[str, Any]] = []
    runtime = _runtime(tmp_path, calls=calls)

    result = runtime.run_morpheus_chat(
        "What changed?",
        focus_targets=[{"type": "frame", "id": "f_001", "name": "Frame 1"}],
        mode="EXECUTE",
        conversation_history=[{"role": "user", "content": "previous"}],
    )

    assert result.text == "ok"
    assert calls[0]["content"] == "What changed?"
    assert calls[0]["mode"] == "execute"
    assert calls[0]["cache_key"] == f"{tmp_path.name}-ui-chat-execute"
    assert calls[0]["conversation_history"] == [{"role": "user", "content": "previous"}]
    assert "Current focus selection: frame::f_001 (Frame 1)" in calls[0]["system_prompt"]
    assert "Current project pipeline status: generating_frames." in calls[0]["system_prompt"]
