"""Descriptor proof through the official SDK's authenticated HTTP transport."""
from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace

import httpx
from jsonschema import Draft202012Validator
import pytest

from core.project_recall import ProjectRecallService
from morpheus_chatgpt.descriptors import openai_tool_descriptors
from morpheus_chatgpt.server import create_server, http_app
from mcp.shared.exceptions import MCPError
from test_metadata_commands import (
    COMMAND_ID, PROJECT, READ_SCOPE, SCOPES, WRITE_SCOPE,
    linked, surface_factory,
)
from test_project_recall import MEDIA_SHA, STORY_SHA
from test_transport import setup


VERSIONS = ("2025-11-25", "2026-07-28")


async def rpc(client, bearer, version, method="tools/list", params=None):
    params = dict(params or {})
    headers = {
        "Authorization": "Bearer " + bearer,
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": version,
    }
    if version == "2026-07-28":
        params["_meta"] = {"io.modelcontextprotocol/protocolVersion": version,
                           "io.modelcontextprotocol/clientCapabilities": {}}
        headers["Mcp-Method"] = method
        if method == "tools/call":
            headers["Mcp-Name"] = params["name"]
    response = await client.post("/mcp", headers=headers,
        json={"jsonrpc": "2.0", "id": 31, "method": method, "params": params})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert "error" not in payload, payload
    return payload["result"]


@pytest.mark.parametrize("version", VERSIONS)
@pytest.mark.parametrize("enabled", [False, True])
async def test_wire_descriptors_have_top_level_auth_and_native_output_schemas(surface_factory, enabled, version):
    async with surface_factory(enabled=enabled) as (client, provider, commands, _):
        _, tokens, _ = await linked(client)
        wire = await rpc(client, tokens["access_token"], version)
        tools = wire["tools"]
        assert len(tools) == (8 if enabled else 6)
        for tool in tools:
            scopes = [READ_SCOPE, WRITE_SCOPE] if tool["name"] == "morpheus_rename_project" else [READ_SCOPE]
            assert tool["securitySchemes"] == tool["_meta"]["securitySchemes"] == [{"type": "oauth2", "scopes": scopes}]
            schema = tool["outputSchema"]
            assert schema["type"] == "object"
            assert "properties" in schema or "anyOf" in schema
            assert schema != {"type": "object"}
            Draft202012Validator.check_schema(schema)
            assert "inputSchema" in tool and "annotations" in tool and "description" in tool
        account = next(t for t in tools if t["name"] == "morpheus_connected_account")
        assert account["_meta"]["openai/profile"] is True
        assert account["outputSchema"]["required"] == ["id"]
        result = await rpc(client, tokens["access_token"], version, "tools/call", {"name": account["name"]})
        Draft202012Validator(account["outputSchema"]).validate(result["structuredContent"])
        # A descriptor does not grant the write scope or invoke a command.
        assert (await provider.verify_token(tokens["access_token"])).scopes == [READ_SCOPE]
        assert commands.calls == []
        if version == "2026-07-28":
            assert wire["resultType"] == "complete"
            assert any("serverInfo" in key for key in wire["_meta"])


@pytest.mark.parametrize("version", VERSIONS)
async def test_success_replay_receipt_absence_conflict_and_auth_error_match_advertised_schema(surface_factory, version):
    async with surface_factory() as (client, _, commands, _):
        _, read_tokens, _ = await linked(client)
        _, write_tokens, _ = await linked(client, registered=SCOPES, requested=SCOPES)
        tools = {t["name"]: t for t in (await rpc(client, read_tokens["access_token"], version))["tools"]}
        rename = Draft202012Validator(tools["morpheus_rename_project"]["outputSchema"])
        lookup = Draft202012Validator(tools["morpheus_get_project_command"]["outputSchema"])
        args = {"project_id": PROJECT, "command_id": COMMAND_ID, "name": "After Café 🌙", "expected_metadata_revision": 0}
        params = {"name": "morpheus_rename_project", "arguments": args}
        denied = await rpc(client, read_tokens["access_token"], version, "tools/call", params)
        assert denied["isError"] is True
        assert denied["structuredContent"]["error"]["code"] == "insufficient_scope"
        assert "mcp/www_authenticate" in denied["_meta"]
        rename.validate(denied["structuredContent"])
        assert commands.calls == []
        query = {"name": "morpheus_get_project_command", "arguments": {"project_id": PROJECT, "command_id": COMMAND_ID}}
        absent = await rpc(client, read_tokens["access_token"], version, "tools/call", query)
        assert absent["structuredContent"] == {"envelope_schema_version": 1, "receipt": None}
        lookup.validate(absent["structuredContent"])
        for replayed in (False, True):
            result = await rpc(client, write_tokens["access_token"], version, "tools/call", params)
            assert not result.get("isError", False)
            assert result["structuredContent"]["replayed"] is replayed
            assert result["structuredContent"]["current"]["name"] == args["name"]
            assert "result" not in result["structuredContent"]
            rename.validate(result["structuredContent"])
        receipt = await rpc(client, read_tokens["access_token"], version, "tools/call", query)
        lookup.validate(receipt["structuredContent"])
        assert receipt["structuredContent"]["receipt"]["command_id"] == COMMAND_ID
        conflict = await rpc(client, write_tokens["access_token"], version, "tools/call", {
            **params, "arguments": {**args, "command_id": "b6086162-3fbc-4a65-8078-ae1b590ac804"}})
        assert conflict["isError"] is True
        assert conflict["structuredContent"]["error"]["code"] == "project_metadata_conflict"
        rename.validate(conflict["structuredContent"])


@pytest.mark.parametrize("version", VERSIONS)
async def test_all_recall_results_match_their_actual_transport_schemas(setup, version):
    config, verifier, repository, token, _ = setup
    app = http_app(create_server(config, ProjectRecallService(repository), verifier), config)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://mcp.example") as client:
            bearer = token()
            descriptors = {t["name"]: t for t in (await rpc(client, bearer, version))["tools"]}
            cases = [
                ("morpheus_list_projects", {}),
                ("morpheus_get_project", {"project_id": "project-one"}),
                ("morpheus_list_assets", {"project_id": "project-one"}),
                ("morpheus_read_story_snapshot", {"project_id": "project-one", "asset_id": "story-one", "expected_sha256": STORY_SHA}),
                ("morpheus_deliver_media", {"project_id": "project-one", "asset_id": "media-one", "expected_sha256": MEDIA_SHA}),
            ]
            for name, args in cases:
                result = await rpc(client, bearer, version, "tools/call", {"name": name, "arguments": args})
                assert not result.get("isError", False), result
                Draft202012Validator(descriptors[name]["outputSchema"]).validate(result["structuredContent"])
                assert "result" not in result["structuredContent"]
            assert not any("dispatch" in str(call) or "purchase" in str(call) for call in repository.calls)


async def test_compatibility_middleware_preserves_sdk_envelope_and_does_not_mutate_registered_metadata():
    result = {"tools": [{"name": "fixture", "inputSchema": {"type": "object"},
        "outputSchema": {"type": "object", "properties": {"id": {"type": "string"}}},
        "_meta": {"securitySchemes": [{"type": "oauth2", "scopes": [READ_SCOPE]}], "openai/profile": True}}],
        "resultType": "complete", "nextCursor": "cursor", "ttlMs": 20,
        "_meta": {"fixture/serverInfo": {"name": "morpheus-wire"}}}
    untouched = deepcopy(result)
    async def next_result(ctx):
        return result
    output = await openai_tool_descriptors(SimpleNamespace(method="tools/list"), next_result)
    assert {k: v for k, v in output.items() if k != "tools"} == {k: v for k, v in result.items() if k != "tools"}
    output["tools"][0]["securitySchemes"][0]["scopes"].append("changed")
    assert result == untouched
    assert output["tools"][0]["_meta"] == untouched["tools"][0]["_meta"]
    assert await openai_tool_descriptors(SimpleNamespace(method="tools/call"), next_result) is result


@pytest.mark.parametrize("change", ["missing_auth", "auth_conflict", "missing_schema"])
async def test_missing_or_inconsistent_descriptor_policy_is_not_silently_published(change):
    tool = {"name": "fixture", "outputSchema": {"type": "object"},
            "_meta": {"securitySchemes": [{"type": "oauth2", "scopes": [READ_SCOPE]}]}}
    if change == "missing_auth":
        tool.pop("_meta")
    elif change == "auth_conflict":
        tool["securitySchemes"] = [{"type": "noauth"}]
    else:
        tool.pop("outputSchema")
    async def next_result(ctx):
        return {"tools": [tool]}
    with pytest.raises(MCPError):
        await openai_tool_descriptors(SimpleNamespace(method="tools/list"), next_result)
