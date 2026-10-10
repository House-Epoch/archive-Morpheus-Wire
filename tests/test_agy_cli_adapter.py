"""Tests for Google Antigravity CLI (agy) Adapter and Story Atom integration."""

import json
import os
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from pipeline.llm.local_cli_adapters import (
    AgyCLIAdapter,
    LocalCLIManager,
    StoryAtomCLIError,
    StoryAtomCLIResult,
    run_storyatom_agy,
    storyatom_cli_catalog,
)
from pipeline.llm.storyatom_cli_gateway import StoryAtomCLIGateway, _emit_schema_for_call
from pipeline.llm.storyatom_graph_cache import StoryAtomGraphCacheManager


def test_storyatom_cli_catalog_includes_agy():
    catalog = storyatom_cli_catalog()
    assert "providers" in catalog
    providers = {p["providerId"]: p for p in catalog["providers"]}
    assert "agy" in providers
    assert providers["agy"]["displayName"] == "Google Antigravity CLI (agy)"
    model_ids = {m["modelId"] for m in providers["agy"]["models"]}
    assert "gemini-3.8-flash" in model_ids
    assert "flash" in model_ids
    assert "pro" in model_ids


def test_agy_cli_adapter_locate_binary():
    adapter = AgyCLIAdapter()
    binary = adapter.locate_binary()
    assert binary is not None
    assert Path(binary).exists()


def test_agy_cli_adapter_test_connection():
    adapter = AgyCLIAdapter()
    ok, msg, latency = adapter.test_connection()
    assert ok is True
    assert "Connected" in msg
    assert latency is not None and latency > 0


def test_local_cli_manager_resolves_agy():
    mgr = LocalCLIManager()
    try:
        mgr.set_preferred_engine("agy")
        assert mgr.get_preferred_engine() == "agy"
        adapter = mgr.resolve_adapter()
        assert isinstance(adapter, AgyCLIAdapter)
    finally:
        mgr.set_preferred_engine("auto")


def test_run_storyatom_agy_success():
    mock_payload = {
        "event": "result",
        "result": {
            "status": "SUCCESS",
            "response": json.dumps({"title": "Test Universe", "status": "ok"}),
            "usage": {"input_tokens": 120, "output_tokens": 45},
        },
    }
    with patch("subprocess.run") as mock_run:
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = json.dumps(mock_payload)
        mock_proc.stderr = ""
        mock_run.return_value = mock_proc

        result = run_storyatom_agy(
            model_id="gemini-3.8-flash",
            reasoning_effort="high",
            system="You are an outline architect.",
            user="Draft world nodes.",
            timeout_seconds=30.0,
            cancelled=threading.Event(),
        )

        assert isinstance(result, StoryAtomCLIResult)
        assert result.provider_id == "agy"
        assert result.actual_model_id == "gemini-3.8-flash-high"
        assert result.reasoning_effort == "high"
        parsed = json.loads(result.content)
        assert parsed["title"] == "Test Universe"
        assert result.input_tokens == 120
        assert result.output_tokens == 45


def test_run_storyatom_agy_flash_alias_omits_unsupported_effort_flag():
    mock_payload = {
        "event": "result",
        "result": {
            "status": "SUCCESS",
            "response": json.dumps({"title": "Flash Universe", "status": "ok"}),
            "usage": {"input_tokens": 10, "output_tokens": 5},
        },
    }
    with patch("subprocess.run") as mock_run:
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = json.dumps(mock_payload)
        mock_proc.stderr = ""
        mock_run.return_value = mock_proc

        run_storyatom_agy(
            model_id="flash",
            reasoning_effort="high",
            system="system",
            user="user",
            timeout_seconds=10.0,
            cancelled=threading.Event(),
        )

        command = mock_run.call_args_list[0].args[0]
        assert command[command.index("--model") + 1] == "gemini-3.8-flash-high"
        assert "--effort" not in command


def test_storyatom_location_schema_requires_sublocation_parent_edge():
    schema = _emit_schema_for_call(
        "LOCATION AGENT emits `loc_` and `subloc_` nodes with `belongs_to` edges."
    )
    node = schema["properties"]["nodes"]["items"]
    assert node["properties"]["edges"]["minItems"] == 1
    assert node["allOf"][0]["then"]["required"] == ["edges"]


def test_run_storyatom_agy_requires_auth():
    with patch("subprocess.run") as mock_run:
        mock_proc = MagicMock()
        mock_proc.returncode = 1
        mock_proc.stdout = ""
        mock_proc.stderr = "Error: authentication required. Run agy login."
        mock_run.return_value = mock_proc

        with pytest.raises(StoryAtomCLIError) as exc_info:
            run_storyatom_agy(
                model_id="gemini-3.8-flash",
                reasoning_effort="high",
                system="system",
                user="user",
                timeout_seconds=10.0,
                cancelled=threading.Event(),
            )
        assert exc_info.value.state == "auth_required"


def test_storyatom_cli_gateway_routes_to_agy():
    mock_result = StoryAtomCLIResult(
        provider_id="agy",
        requested_model_id="gemini-3.8-flash",
        actual_model_id="gemini-3.8-flash",
        model_identity_source="agy_cli_bridge",
        reasoning_effort="high",
        invocation_id="test-inv-123",
        content=json.dumps({"world": "Cyber Neo Tokyo"}),
        input_tokens=150,
        output_tokens=60,
        cli_version="agy 1.0.0",
        elapsed_ms=850,
        completion_status="completed",
        sandbox_policy="native-cli-bridge",
        approval_policy="never",
    )

    with patch("pipeline.llm.storyatom_cli_gateway.run_storyatom_agy", return_value=mock_result) as mock_agy:
        gateway = StoryAtomCLIGateway(
            provider_id="agy",
            model_id="gemini-3.8-flash",
            reasoning_effort="high",
            run_id="run-456",
        ).start()
        try:
            import urllib.request
            req_data = json.dumps({
                "model": "gemini-3.8-flash",
                "messages": [
                    {"role": "system", "content": "You are Story Atom."},
                    {"role": "user", "content": "Create world."},
                ],
            }).encode("utf-8")

            req = urllib.request.Request(
                f"{gateway.base_url}/chat/completions",
                data=req_data,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {gateway.token}",
                },
            )

            with urllib.request.urlopen(req, timeout=10) as resp:
                assert resp.status == 200
                data = json.loads(resp.read().decode("utf-8"))
                assert data["model"] == "gemini-3.8-flash"
                assert len(data["choices"]) == 1
                content = json.loads(data["choices"][0]["message"]["content"])
                assert content["world"] == "Cyber Neo Tokyo"
                assert mock_agy.called
        finally:
            gateway.close()


def test_agy_graph_cache_inquiry():
    sandbox_path = Path("tests/fixtures/storyatom_sandbox/orchid_florist_v15")
    assert sandbox_path.is_dir()

    adapter = AgyCLIAdapter(default_model="gemini-3.8-flash")
    cast = adapter.inquire_graph(sandbox_path, "cast")
    assert isinstance(cast, list)
    assert len(cast) > 0
    assert any(c.get("name") for c in cast)

    locs = adapter.inquire_graph(sandbox_path, "locations")
    assert isinstance(locs, list)
    assert len(locs) > 0
