from __future__ import annotations

from typing import Any

from llm.morpheus_agent import MorpheusAgent, extract_visual_references
from usage_tracking import get_current_context


class FakeMorpheusClient:
    def __init__(self, *, intent: str = "chat", fail_json: bool = False) -> None:
        self.intent = intent
        self.fail_json = fail_json
        self.calls: list[tuple[str, str | None, str | None, str | None]] = []

    def _record(self, name: str, model: str | None = None) -> None:
        context = get_current_context()
        self.calls.append((name, model, context.tier, context.handler))

    def generate_json(self, **kwargs: Any) -> dict[str, Any]:
        self._record("generate_json", kwargs.get("model"))
        if self.fail_json:
            raise RuntimeError("classifier unavailable")
        return {
            "intent": self.intent,
            "reasoning": "test",
            "execute_task": "test execution" if self.intent == "execute" else None,
        }

    def generate_text(self, **kwargs: Any) -> str:
        self._record("generate_text", kwargs.get("model"))
        if "execute-tier result" in str(kwargs.get("prompt", "")).lower():
            return "stitched {{frame:f_001}}"
        return "chat {{cast:cast_mara}}"

    def generate_text_with_tools(self, **kwargs: Any) -> str:
        self._record("generate_text_with_tools", kwargs.get("model"))
        return "executed {{frame:f_001}}"


def test_extract_visual_references_strips_markers_and_dedupes() -> None:
    text = "Look at {{frame:f_001}} and {{frame:f_001}} with {{cast:cast_mara}}."

    display, refs = extract_visual_references(text)

    assert display == "Look at and with."
    assert refs == [
        {"type": "frame", "id": "f_001"},
        {"type": "cast", "id": "cast_mara"},
    ]


def test_extract_visual_references_handles_empty_and_plain_text() -> None:
    assert extract_visual_references("") == ("", [])
    assert extract_visual_references("No markers here.") == ("No markers here.", [])
    assert extract_visual_references("{{frame:f_001}}") == ("", [{"type": "frame", "id": "f_001"}])


def test_morpheus_chat_route_uses_conversate_tier(tmp_path) -> None:
    client = FakeMorpheusClient(intent="chat")
    agent = MorpheusAgent(project_root=tmp_path, repo_root=tmp_path, skills_dir=tmp_path, client=client)

    response = agent.run("What is happening?", system_prompt="System context", mode="suggest", cache_key="test")

    assert response == "chat {{cast:cast_mara}}"
    assert client.calls == [
        ("generate_json", MorpheusAgent.CONVERSATE_MODEL, "conversate", "morpheus_intent"),
        ("generate_text", MorpheusAgent.CONVERSATE_MODEL, "conversate", "morpheus_chat"),
    ]


def test_morpheus_suggest_execute_classification_uses_execute_then_stitch(monkeypatch, tmp_path) -> None:
    client = FakeMorpheusClient(intent="execute")
    agent = MorpheusAgent(project_root=tmp_path, repo_root=tmp_path, skills_dir=tmp_path, client=client)

    monkeypatch.setattr("llm.morpheus_agent.build_project_tools", lambda: [])
    monkeypatch.setattr("llm.morpheus_agent.make_project_tool_executor", lambda **_: lambda _name, _args: "{}")

    response = agent.run("Regenerate frame f_001.", system_prompt="System context", mode="suggest", cache_key="test")

    assert response == "stitched {{frame:f_001}}"
    assert client.calls == [
        ("generate_json", MorpheusAgent.CONVERSATE_MODEL, "conversate", "morpheus_intent"),
        ("generate_text_with_tools", MorpheusAgent.EXECUTE_MODEL, "execute", "morpheus_execute"),
        ("generate_text", MorpheusAgent.CONVERSATE_MODEL, "conversate", "morpheus_stitch"),
    ]


def test_morpheus_apply_route_uses_execute_then_stitch(monkeypatch, tmp_path) -> None:
    client = FakeMorpheusClient(intent="chat")
    agent = MorpheusAgent(project_root=tmp_path, repo_root=tmp_path, skills_dir=tmp_path, client=client)

    monkeypatch.setattr("llm.morpheus_agent.build_project_tools", lambda: [])
    monkeypatch.setattr("llm.morpheus_agent.make_project_tool_executor", lambda **_: lambda _name, _args: "{}")

    response = agent.run("Regenerate frame f_001.", system_prompt="System context", mode="apply", cache_key="test")

    assert response == "stitched {{frame:f_001}}"
    assert client.calls == [
        ("generate_text_with_tools", MorpheusAgent.EXECUTE_MODEL, "execute", "morpheus_execute"),
        ("generate_text", MorpheusAgent.CONVERSATE_MODEL, "conversate", "morpheus_stitch"),
    ]


def test_morpheus_classifier_failure_falls_back_to_chat(tmp_path) -> None:
    client = FakeMorpheusClient(intent="execute", fail_json=True)
    agent = MorpheusAgent(project_root=tmp_path, repo_root=tmp_path, skills_dir=tmp_path, client=client)

    response = agent.run("Could this lighting work?", system_prompt="System context", mode="suggest", cache_key="test")

    assert response == "chat {{cast:cast_mara}}"
    assert client.calls == [
        ("generate_json", MorpheusAgent.CONVERSATE_MODEL, "conversate", "morpheus_intent"),
        ("generate_text", MorpheusAgent.CONVERSATE_MODEL, "conversate", "morpheus_chat"),
    ]
