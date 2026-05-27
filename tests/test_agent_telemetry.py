from __future__ import annotations

import asyncio

from observability.agent_telemetry import (
    current_agent_context,
    record_agent_run,
    record_agent_run_async,
    stable_prompt_hash,
)


def test_stable_prompt_hash_is_stable_and_versioned() -> None:
    first = stable_prompt_hash({"prompt": "hello"}, prompt_version="v1", agent_name="writer")
    second = stable_prompt_hash({"prompt": "hello"}, prompt_version="v1", agent_name="writer")
    third = stable_prompt_hash({"prompt": "hello"}, prompt_version="v2", agent_name="writer")

    assert first == second
    assert first != third
    assert len(first) == 32


def test_record_agent_run_writes_completed_row_and_restores_context() -> None:
    rows = []

    with record_agent_run(
        agent_name="scene_parser",
        agent_role="parser",
        provider="xai",
        model="grok-latest",
        prompt="parse this",
        writer=rows.append,
    ) as run:
        assert current_agent_context()["agent_name"] == "scene_parser"
        run.set_response('{"ok": true}')
        run.set_parse_result(success=True, success_rate=1.0, self_check_score=0.95)

    assert current_agent_context() == {}
    assert rows[0]["agent_name"] == "scene_parser"
    assert rows[0]["status"] == "succeeded"
    assert rows[0]["parse_success"] is True
    assert rows[0]["response_chars"] == len('{"ok": true}')
    assert rows[0]["latency_ms"] >= 0
    assert rows[0]["completed_at"]


def test_record_agent_run_async_marks_failures() -> None:
    rows = []

    async def exercise() -> None:
        try:
            async with record_agent_run_async(
                agent_name="manifest_self_check",
                prompt="check",
                writer=rows.append,
            ):
                raise ValueError("bad manifest")
        except ValueError:
            pass

    asyncio.run(exercise())

    assert rows[0]["status"] == "failed"
    assert rows[0]["error_type"] == "ValueError"
    assert "bad manifest" in rows[0]["error_message"]
