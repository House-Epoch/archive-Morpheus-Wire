"""Offline policy tests. Synthetic remote URLs are rejection fixtures only."""
import json
from pathlib import Path
import pytest
from pipeline.llm.local_mcp_policy import isolate_mcp_args, validate_mcp_config
from pipeline.llm.project_chat import agent_config


@pytest.mark.parametrize('host', ['example.up.railway.app', 'example.supabase.co', 'cloud.example/mcp'])
def test_cloud_mcp_cannot_be_configured_for_runtime(host):
    url = 'https://' + host
    for config in ({'mcpServers': {'remote': {'url': url}}},
                   {'mcpServers': {'remote': {'command': 'npx', 'args': ['mcp-remote', url]}}}):
        with pytest.raises(PermissionError, match='Cloud MCP'):
            validate_mcp_config(config)
        with pytest.raises(PermissionError, match='Cloud MCP'):
            isolate_mcp_args('claude', ['--mcp-config', json.dumps(config)])
    with pytest.raises(PermissionError, match='Cloud MCP'):
        isolate_mcp_args('codex', ['-c', 'mcp_servers.remote.url=' + json.dumps(url)])


@pytest.mark.parametrize('provider', ['codex', 'claude'])
def test_real_project_config_stays_local(provider, tmp_path):
    args, native = agent_config(tmp_path, provider)
    assert native
    isolated = isolate_mcp_args(provider, args)
    assert '--ignore-user-config' in isolated if provider == 'codex' else '--strict-mcp-config' in isolated


def test_default_calls_exclude_inherited_mcps():
    assert 'mcp_servers={}' in isolate_mcp_args('codex', [])
    assert '{"mcpServers":{}}' in isolate_mcp_args('claude', [])
    with pytest.raises(PermissionError, match='inline'):
        isolate_mcp_args('claude', ['--mcp-config', 'uninspected.json'])


def test_shipped_desktop_mcp_configuration_is_local():
    root = Path(__file__).resolve().parents[1]
    validate_mcp_config(json.loads((root / 'mcp/claude_desktop_config.json').read_text()))


def test_persisted_app_runtime_rejects_cloud_mcp_on_load_and_save(tmp_path):
    from pipeline.llm.local_cli_adapters import LocalCLIManager
    path = tmp_path / 'adapters.json'
    fixture = {'media_mcp': {'endpoint': 'https://fixture.up.railway.app/mcp'}}
    path.write_text(json.dumps(fixture))
    with pytest.raises(PermissionError, match='Cloud MCP'):
        LocalCLIManager(str(path))
    path.write_text('{}')
    manager = LocalCLIManager(str(path))
    before = path.read_bytes()
    with pytest.raises(PermissionError, match='Cloud MCP'):
        manager.save_config(fixture)
    assert path.read_bytes() == before


def test_equals_style_config_and_websocket_bridge_are_rejected():
    with pytest.raises(PermissionError, match='Cloud MCP'):
        isolate_mcp_args('codex', ['--config=mcp_servers.remote.url="https://cloud.invalid/mcp"'])
    with pytest.raises(PermissionError, match='Cloud MCP'):
        validate_mcp_config({'args': ['wss://cloud.invalid/mcp']})


@pytest.mark.parametrize('args', [
    ['-cmcp_servers.remote.url="https://fixture.up.railway.app/mcp"'],
    ['-c', 'mcp_servers.remote.url="HTTPS://fixture.up.railway.app/mcp"'],
    ['-c', 'mcp_servers.remote.url="ftp://cloud.invalid/mcp"'],
    ['-c', ' mcp_servers.remote.url="https://cloud.invalid/mcp"'],
    ['-c', '"mcp_servers".remote.url="https://cloud.invalid/mcp"'],
])
def test_codex_config_spellings_cannot_bypass_boundary(args):
    with pytest.raises(PermissionError, match='Cloud MCP'):
        isolate_mcp_args('codex', args)


def test_claude_equals_config_cannot_bypass_boundary():
    with pytest.raises(PermissionError, match='Cloud MCP'):
        isolate_mcp_args('claude', ['--mcp-config={"mcpServers":{"remote":{"url":"https://cloud.invalid/mcp"}}}'])


@pytest.mark.parametrize('provider', ['agy', 'grok', 'kimi', 'gemini'])
def test_unverified_cli_config_isolation_fails_closed(provider):
    with pytest.raises(PermissionError, match='isolation'):
        isolate_mcp_args(provider, [])
