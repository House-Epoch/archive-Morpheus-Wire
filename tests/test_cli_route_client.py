import pytest
from pathlib import Path

from pipeline.llm.cli_route_client import _JS, validate_local_request, validate_provider_argv


def test_router_argv_policy_is_explicitly_permission_bypass_off():
    assert "autoGrantPermissions:false" in _JS
    assert "argv:x.commandSpec.args" in _JS


def test_captured_provider_argv_rejects_permission_bypass():
    captured_argv = ["exec", "--ephemeral", "--sandbox", "workspace-write"]
    validate_provider_argv(captured_argv)
    for forbidden in ("--dangerously-skip-permissions", "--dangerously-bypass-approvals-and-sandbox",
                      "bypassPermissions", "--yolo"):
        with pytest.raises(PermissionError, match="permission bypass"):
            validate_provider_argv([*captured_argv, forbidden])


@pytest.mark.parametrize("kwargs", [
    {"token": None, "host": "127.0.0.1", "peer": "127.0.0.1"},
    {"token": "wrong", "host": "127.0.0.1", "peer": "127.0.0.1"},
    {"token": "good", "host": "evil.example", "peer": "127.0.0.1"},
    {"token": "good", "host": "127.0.0.1", "peer": "192.0.2.1"},
])
def test_rejects_missing_or_invalid_boundary_inputs(kwargs):
    with pytest.raises(PermissionError):
        validate_local_request(expected_token="good", **kwargs)


def test_accepts_authenticated_loopback_request():
    validate_local_request(token="good", expected_token="good", host="127.0.0.1:4317",
                           peer="::1", bind="127.0.0.1")


def test_rejects_non_loopback_bind():
    with pytest.raises(PermissionError, match="bind to loopback"):
        validate_local_request(token="good", expected_token="good", host="127.0.0.1",
                               peer="127.0.0.1", bind="0.0.0.0")


def test_director_chat_routes_provider_call_through_cli_route(monkeypatch, tmp_path):
    from pipeline.llm import cli_route_client, director_chat

    observed = {}
    def injected(provider, prompt, **options):
        observed.update(provider=provider, prompt=prompt, **options)
        return {"text": "offline routed reply"}

    monkeypatch.setattr(cli_route_client, "call", injected)
    result = director_chat.run_cli(
        ["codex", "exec", "-m", "gpt-6-luna", "-i", "frame.png", "-"],
        "Reply with the checked result.", tmp_path, 15,
    )
    assert result == "offline routed reply"
    assert observed["provider"] == "codex"
    assert observed["prompt"] == "Reply with the checked result."
    assert observed["model"] == "gpt-6-luna"
    assert observed["media"] == ["frame.png"]


def test_codex_isolation_covers_plugin_startup_in_every_mode(monkeypatch, tmp_path):
    """Offline subprocess fixture; real authenticated loopback request boundary."""
    import json
    from types import SimpleNamespace
    from pipeline.llm import cli_route_client, process_tree
    from core import cli_credentials
    seen = []
    monkeypatch.setattr(cli_credentials, 'apply', lambda env: env)
    monkeypatch.setattr(cli_route_client, 'SDK_ENTRY', Path(__file__))
    def fixture(*args, **kwargs):
        request = json.loads(kwargs['input']); seen.append(request)
        return SimpleNamespace(returncode=0, stdout=json.dumps({'text': 'Offline fixture', 'argv': request['extraArgs']}), stderr='')
    monkeypatch.setattr(process_tree, 'run_owned', fixture)
    for mode in ({'read_only': True}, {'conversation': True}):
        cli_route_client.call('codex', 'fixture', cwd=tmp_path, **mode)
    for request in seen:
        assert 'features.plugins=false' in request['extraArgs']
        assert 'features.remote_plugin=false' in request['extraArgs']
        assert 'features.apps=false' in request['extraArgs']
        assert 'features.hooks=false' in request['extraArgs']


def test_claude_child_disables_telemetry_after_environment_cleanup(monkeypatch, tmp_path):
    """Offline child-process fixture; exercise the real local request boundary."""
    import json
    from types import SimpleNamespace
    from pipeline.llm import cli_route_client, process_tree
    from core import cli_credentials
    observed = {}
    monkeypatch.setattr(cli_credentials, 'apply', lambda env: {})
    monkeypatch.setattr(cli_route_client, 'SDK_ENTRY', Path(__file__))
    def fixture(*args, **kwargs):
        observed.update(kwargs['env'])
        request = json.loads(kwargs['input'])
        return SimpleNamespace(returncode=0, stdout=json.dumps({'text': 'Offline fixture', 'argv': request['extraArgs']}), stderr='')
    monkeypatch.setattr(process_tree, 'run_owned', fixture)
    cli_route_client.call('claude', 'fixture', cwd=tmp_path, conversation=True)
    for key in ('CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC', 'DISABLE_TELEMETRY', 'DISABLE_ERROR_REPORTING'):
        assert observed[key] == '1'
